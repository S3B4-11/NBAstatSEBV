from types import SimpleNamespace

import pandas as pd
import pytest
import requests

from nba_stats import config
from nba_stats.engine import verify_source
from nba_stats.features import tables
from nba_stats.nba_com import (
    FIELDS,
    NBAClient,
    bind,
    completed_games,
    player_records,
    schedule_games,
    sync,
)
from nba_stats.provider import ProviderError
from nba_stats.store import Store

TEAMS = [
    dict(id="1610612738", name="Prueba A", code="BOS", source="nba_com"),
    dict(id="1610612747", name="Prueba B", code="LAL", source="nba_com"),
]


@pytest.fixture
def nba_case(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("NBA_SOURCE", "nba_com")
    monkeypatch.setenv("NBA_HISTORY_SEASONS", "1")
    monkeypatch.setenv("NBA_AUTO_SYNC", "false")
    today = pd.Timestamp.now(tz="America/New_York")
    season = today.year - (today.month < 7)
    mid = f"002{season % 100:02d}00001"
    at = (
        pd.Timestamp.now(tz="UTC").floor("D") - pd.Timedelta(days=15) + pd.Timedelta(hours=23)
    ).isoformat()
    schedule = dict(
        gameId=mid,
        gameStatus=3,
        gameDateTimeUTC=at,
        homeTeam_teamId=TEAMS[0]["id"],
        awayTeam_teamId=TEAMS[1]["id"],
        homeTeam_score=110,
        awayTeam_score=100,
    )
    day = pd.Timestamp(at).tz_convert("America/New_York").date().isoformat()
    teams = [
        dict(
            GAME_ID=mid,
            GAME_DATE=day,
            TEAM_ID=t["id"],
            MATCHUP="BOS vs. LAL" if i == 0 else "LAL @ BOS",
            WL="W" if i == 0 else "L",
            **{col: (110 if i == 0 else 100) if col == "PTS" else 8 for col in FIELDS.values()},
        )
        for i, t in enumerate(TEAMS)
    ]
    player = dict(
        GAME_ID=mid,
        TEAM_ID=TEAMS[0]["id"],
        PLAYER_ID=123,
        PLAYER_NAME="Jugador de prueba",
        MIN=30,
        **{col: 5 for col in FIELDS.values()},
    )
    return SimpleNamespace(
        store=Store(tmp_path / "nba_com.sqlite"),
        season=season,
        schedule=schedule,
        teams=teams,
        player=player,
        mid=mid,
    )


def test_import_preserves_official_stats_dnp_and_deduplicates(nba_case):
    c = nba_case

    class Client:
        def __init__(self, store):
            pass

        def teams(self):
            return TEAMS

        def fetch(self, kind, season, season_type="Regular Season"):
            if kind == "schedule":
                return [c.schedule]
            if season_type == "Playoffs":
                return []
            if kind == "teams":
                return c.teams
            return [c.player, {**c.player, "PLAYER_ID": 124, "MIN": None}]

    for _ in range(2):
        report = sync(c.store, client_factory=Client)
        assert not report["errors"]
    assert len(c.store.frame("games")) == 1
    assert len(c.store.frame("boxes")) == 2
    assert len(c.store.frame("players")) == 2
    dnp = c.store.frame("players").set_index("player_id").loc["124"]
    assert not dnp.played and pd.isna(dnp.points)
    teams, players, _ = tables(c.store)
    assert len(teams) == 2 and len(players) == 1
    assert set(teams.points) == {100, 110}
    assert c.store.state("data_source") == "nba_com"


def test_partial_failure_keeps_downloaded_games_and_boxes(nba_case):
    c = nba_case

    class Client:
        def __init__(self, store):
            pass

        def teams(self):
            return TEAMS

        def fetch(self, kind, *args):
            if kind == "schedule":
                return [c.schedule]
            if kind == "teams":
                return c.teams
            raise ProviderError("NBA.com no respondió.", code="NBA_TIMEOUT")

    report = sync(c.store, client_factory=Client)
    assert "NBA_TIMEOUT" in report["errors"][0]
    assert len(c.store.frame("games")) == 1
    assert len(c.store.frame("boxes")) == 2
    assert c.store.state("last_sync") == report


def test_inconsistent_official_scores_are_not_silently_overwritten(nba_case):
    c = nba_case
    parsed = schedule_games([c.schedule], c.season, TEAMS)
    changed = [{**r, "PTS": 999} if r["WL"] == "W" else r for r in c.teams]
    games, boxes, conflicts = completed_games(changed, c.season, TEAMS, {c.mid: parsed[0]})
    assert not games and not boxes and conflicts == 1
    assert not player_records([{**c.player, "TEAM_ID": 999}], {c.mid: parsed[0]})


def test_provider_databases_and_ids_cannot_be_mixed(nba_case, monkeypatch):
    c = nba_case
    c.store.upsert("games", [{"id": "api_sports_1"}])
    with pytest.raises(ProviderError, match="otra fuente"):
        bind(c.store)
    assert list(c.store.frame("games").id) == ["api_sports_1"]
    monkeypatch.setenv("NBA_DB", "data/nba.sqlite")
    assert config.db_path().name == "nba_com.sqlite"
    monkeypatch.setenv("NBA_SOURCE", "api_sports")
    assert config.db_path().name == "nba.sqlite"
    c.store.set_state("data_source", "nba_com")
    with pytest.raises(ProviderError):
        verify_source(c.store)


def test_sdk_uses_correct_player_endpoint_cache_and_hides_network_exceptions(nba_case, monkeypatch):
    from nba_api.stats.endpoints import playergamelogs, scheduleleaguev2

    calls = []

    def player_endpoint(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            player_game_logs=SimpleNamespace(get_data_frame=lambda: pd.DataFrame([nba_case.player]))
        )

    monkeypatch.setattr(playergamelogs, "PlayerGameLogs", player_endpoint)
    monkeypatch.setenv("NINJAS_API_KEY", "TEST_PRIVATE_NINJAS")
    client = NBAClient(nba_case.store, interval=0)
    season = f"{nba_case.season}-{(nba_case.season + 1) % 100:02d}"
    client.fetch("players", season)
    client.fetch("players", season)
    assert len(calls) == 1
    assert calls[0]["season_nullable"] == season
    assert "headers" not in calls[0] and "proxy" not in calls[0]

    def timeout(**kwargs):
        raise requests.exceptions.ReadTimeout("TEST_PRIVATE_NINJAS private proxy URL")

    monkeypatch.setattr(scheduleleaguev2, "ScheduleLeagueV2", timeout)
    with pytest.raises(ProviderError) as error:
        client.fetch("schedule", season)
    assert error.value.code == "NBA_TIMEOUT"
    assert "TEST_PRIVATE" not in str(error.value)


def test_cross_midnight_result_is_not_available_for_earlier_features(nba_case):
    c = nba_case
    first = schedule_games([c.schedule], c.season, TEAMS)[0]
    c.store.upsert("games", [first])
    target = {
        **first,
        "id": f"002{c.season % 100:02d}00002",
        "date": (pd.Timestamp(first["date"]) + pd.Timedelta(days=1)).isoformat(),
        "outcome_available_at": (
            pd.Timestamp(first["outcome_available_at"]) + pd.Timedelta(days=1)
        ).isoformat(),
    }
    c.store.upsert("games", [target])
    before, _, _ = tables(c.store)
    target_rows = before.loc[before.game_id.eq(target["id"])]
    assert target_rows.f_games.eq(0).all()
    c.store.upsert("games", [{**first, "home_points": 500}])
    after, _, _ = tables(c.store)
    columns = [col for col in after if col.startswith("f_")]
    pd.testing.assert_frame_equal(
        target_rows[columns], after.loc[after.game_id.eq(target["id"]), columns]
    )
    _, _, history = tables(c.store, cutoff=pd.Timestamp(target["date"]), collect=False)
    assert len(history.teams[TEAMS[0]["id"]]) == 0


def test_setup_adds_optional_key_without_changing_existing_private_values(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    (tmp_path / ".env").write_text(
        'API_SPORTS_KEY="TEST_PRIVATE_${UNCHANGED}"\nNBA_DB=data/nba.sqlite\n', encoding="utf-16"
    )
    config.setup()
    values = config.private_values()
    assert values["API_SPORTS_KEY"] == "TEST_PRIVATE_${UNCHANGED}"
    assert values["NINJAS_API_KEY"] == ""
    assert values["NBA_SOURCE"] == "nba_com"


def test_sdk_audit_does_not_present_old_or_undated_rows_as_recent(nba_case):
    from nba_stats.nba_com import audit_access

    c = nba_case

    class Client:
        def __init__(self, store):
            pass

        def teams(self):
            return TEAMS

        def fetch(self, kind, *args, **kwargs):
            if kind == "schedule":
                return [c.schedule]
            if kind == "teams":
                return [{**c.teams[0], "GAME_DATE": "2020-01-01"}]
            return [{**c.player, "GAME_DATE": None}]

    report = audit_access(c.store, client_factory=Client)
    assert report["calendar_rows"] == 1
    assert report["teams_rows_last_week"] == 0
    assert report["players_rows_last_week"] == 0
    assert report["ready_for_sync"] is False
