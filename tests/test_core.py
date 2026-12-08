import json

import numpy as np
import pandas as pd
import pytest

from nba_stats import config
from nba_stats.features import tables
from nba_stats.predict import forecast, import_availability
from nba_stats.schema import minutes, players
from nba_stats.store import Store


@pytest.mark.parametrize(
    "value,expected",
    [("21:30", 21.5), ("0:00", 0), ("21", 21), ("", None), ("bad", None), ("1:90", None)],
)
def test_minutes(value, expected):
    assert minutes(value) == expected


def test_dnp_is_not_a_zero_performance():
    g = {
        "id": "1",
        "status": "FINISHED",
        "home": "a",
        "away": "b",
        "date": "2023-01-01T00:00:00Z",
        "season": 2023,
    }
    data = [
        {
            "player": {"id": 8, "firstname": "Test", "lastname": "A"},
            "game": {"id": 1},
            "team": {"id": "a"},
            "min": None,
            "points": 0,
            "comment": "DNP",
        }
    ]
    p = players(data, {"1": g})[0]
    assert p["played"] is False
    assert p["points"] is None


def test_same_day_and_future_results_cannot_change_current_features(trained, tmp_path):
    source, _ = trained
    store = Store(tmp_path / "features.sqlite")
    for kind in ["games", "players", "boxes"]:
        store.upsert(kind, source.frame(kind).to_dict("records"))
    old_team, old_player, _ = tables(store)
    selected = old_team.date.sort_values().unique()[40]
    records = store.frame("games")
    changed = records.loc[pd.to_datetime(records.date, utc=True) >= pd.Timestamp(selected)]
    changed = changed.copy()
    changed["home_points"] = 300
    store.upsert("games", changed.to_dict("records"))
    team, player, _ = tables(store)
    columns = [c for c in team if c.startswith("f_")]
    pd.testing.assert_frame_equal(
        old_team.loc[old_team.date.eq(selected), columns], team.loc[team.date.eq(selected), columns]
    )
    cols = [c for c in player if c.startswith("f_")]
    pd.testing.assert_frame_equal(
        old_player.loc[old_player.date.eq(selected), cols],
        player.loc[player.date.eq(selected), cols],
    )


def test_real_evaluation_counts_match_backtest_and_future_prediction(trained):
    store, bundle = trained
    assert "players:points" in bundle.models
    for key, entry in bundle.report["targets"].items():
        assert entry["active"]
        back = store.frame("backtest:" + key)
        assert len(back) == entry["test"]["n"]
        assert np.abs(back.actual - back.predicted).mean() == pytest.approx(entry["test"]["mae"])
        assert pd.to_datetime(back.date, utc=True).min() >= pd.Timestamp(
            bundle.report["test_start"]
        )
    game = {"id": "future", "date": "2024-01-01T20:00:00Z", "home": "0", "away": "1"}
    # El historial termina en julio; no se inventa pertenencia reciente a un equipo.
    game["date"] = (pd.Timestamp(bundle.report["last_result"]) + pd.Timedelta(days=2)).isoformat()
    result = forecast(store, bundle, game)
    assert sum(result["winner"].values()) == pytest.approx(1)
    pid = result["players"][0]["player_id"]
    detail = forecast(store, bundle, game, player_id=pid)
    assert len(detail["player"]["estimates"]) == 9
    json.dumps(detail, allow_nan=False)
    with pytest.raises(ValueError, match="históricos"):
        forecast(store, bundle, {**game, "date": "2023-02-01T20:00:00Z"})


def test_availability_requires_pregame_time_and_out_hides_projection(trained, tmp_path):
    source, bundle = trained
    store = Store(tmp_path / "availability.sqlite")
    for kind in ["games", "players", "boxes"]:
        store.upsert(kind, source.frame(kind).to_dict("records"))
    tip = pd.Timestamp(bundle.report["last_result"]) + pd.Timedelta(days=2)
    fixture = dict(
        id="future",
        date=tip.isoformat(),
        home="0",
        away="1",
        home_name="Test A",
        away_name="Test B",
        status="SCHEDULED",
        season=2023,
        stage=2,
    )
    store.upsert("games", [fixture])
    pid = forecast(store, bundle, fixture)["players"][0]["player_id"]
    row = dict(
        game_id="future",
        player_id=pid,
        observed_at=(tip - pd.Timedelta(hours=2)).isoformat(),
        status="OUT",
    )
    assert import_availability(store, pd.DataFrame([row])) == 1
    result = forecast(store, bundle, fixture, player_id=pid)
    assert result["player"]["estimates"] == {}
    with pytest.raises(ValueError, match="antes"):
        import_availability(
            store, pd.DataFrame([{**row, "observed_at": (tip + pd.Timedelta(hours=1)).isoformat()}])
        )


def test_private_key_windows_encoding_and_dollar_literal(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.delenv("API_SPORTS_KEY", raising=False)
    (tmp_path / ".env").write_text('API_SPORTS_KEY="TEST_PRIVATE_${OTHER}"', encoding="utf-16")
    assert config.api_key() == "TEST_PRIVATE_${OTHER}"


def test_budget_atomic_and_persistent(tmp_path):
    s = Store(tmp_path / "quota.sqlite")
    s.reserve(1)
    with pytest.raises(RuntimeError, match="agotado"):
        Store(s.path).reserve(1)
    assert s.claim("sync", 3600)
    assert not Store(s.path).claim("sync", 3600)


def test_fast_prediction_history_matches_training_history(trained):
    store, bundle = trained
    _, _, full = tables(store)
    _, _, fast = tables(store, collect=False)
    date = pd.Timestamp(bundle.report["last_result"]) + pd.Timedelta(days=2)
    assert full.team("0", "1", date, True) == fast.team("0", "1", date, True)
    assert full.player("p0_0", "0", "1", date, True) == fast.player("p0_0", "0", "1", date, True)
