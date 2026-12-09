import json

import httpx
import pandas as pd
import pytest

from nba_stats import config
from nba_stats.ninjas import NinjasClient, check
from nba_stats.provider import ProviderError
from nba_stats.store import Store


def test_ninjas_verification_is_ephemeral_and_does_not_match_ambiguous_names(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("NINJAS_API_KEY", "TEST_PRIVATE_NINJAS_123")
    store = Store(tmp_path / "nba.sqlite")
    for pid in ["1", "2"]:
        store.upsert(
            "players",
            [
                dict(
                    id=pid,
                    player_id=pid,
                    player_name="Jugador Prueba",
                    team_id="1610612738",
                    date="2026-11-01T00:00:00Z",
                )
            ],
        )
    calls = []

    def forbidden(*args):
        raise AssertionError("No se pueden almacenar respuestas de Ninjas Free.")

    monkeypatch.setattr(store, "cache_set", forbidden)
    monkeypatch.setattr(store, "upsert", forbidden)
    monkeypatch.setattr(store, "set_state", forbidden)

    def handler(request):
        calls.append(request)
        assert request.headers["x-api-key"] == "TEST_PRIVATE_NINJAS_123"
        assert "TEST_PRIVATE" not in str(request.url)
        assert request.url.host == "api.api-ninjas.com"
        if request.url.path.endswith("games"):
            return httpx.Response(200, json=[])
        return httpx.Response(
            200, json=[dict(league="nba", team={"abbreviation": "BOS"}, name="Jugador Prueba")]
        )

    report = check(
        store, client_factory=lambda s: NinjasClient(s, transport=httpx.MockTransport(handler))
    )
    assert not report["errors"]
    assert report["roster_players_returned"] == 1
    assert report["unambiguous_roster_name_matches"] == 0
    assert report["used_for_training"] is False
    assert report["payloads_saved"] is False
    assert "TEST_PRIVATE" not in json.dumps(report)
    assert len(calls) == 2
    with store.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM cache").fetchone()[0] == 0
        assert con.execute("SELECT SUM(n) FROM provider_requests").fetchone()[0] == 4


@pytest.mark.parametrize(
    "status,payload",
    [(401, {"error": "TEST_PRIVATE_NINJAS_123"}), (200, {"error": "TEST_PRIVATE_NINJAS_123"})],
)
def test_ninjas_failures_do_not_echo_key_or_body(tmp_path, monkeypatch, status, payload):
    monkeypatch.setenv("NINJAS_API_KEY", "TEST_PRIVATE_NINJAS_123")
    client = NinjasClient(
        Store(tmp_path / "nba.sqlite"),
        transport=httpx.MockTransport(lambda _: httpx.Response(status, json=payload)),
    )
    with pytest.raises(ProviderError) as error:
        client.get("/v1/basketballgames", {"league": "nba", "date": "2026-12-08"})
    client.close()
    assert "TEST_PRIVATE" not in str(error.value)


def test_monthly_and_hourly_budgets_reserve_atomically(tmp_path):
    store = Store(tmp_path / "counter.sqlite")
    store.reserve_windows("ninjas", [("month", 3), ("hour", 1)])
    with pytest.raises(RuntimeError):
        store.reserve_windows("ninjas", [("month", 3), ("hour", 1)])
    with store.connect() as con:
        rows = dict(con.execute("SELECT period,n FROM provider_requests"))
    assert rows == {"month": 1, "hour": 1}


def test_ninjas_calendar_compares_official_ids_and_detects_score_conflicts(tmp_path, monkeypatch):
    from nba_stats import ninjas

    store = Store(tmp_path / "compare.sqlite")
    at = pd.Timestamp.now(tz="America/New_York").normalize() + pd.Timedelta(hours=15)
    store.upsert(
        "games",
        [
            dict(
                id="nba_game",
                date=at.isoformat(),
                home="1610612738",
                away="1610612747",
                status="FINISHED",
                home_points=100,
                away_points=95,
            )
        ],
    )

    class Client:
        def __init__(self, store):
            pass

        def get(self, endpoint, params):
            if endpoint.endswith("players"):
                return []
            return [
                dict(
                    league="nba",
                    start_time=at.isoformat(),
                    home_team={"abbreviation": "BOS"},
                    away_team={"abbreviation": "LAL"},
                    status="final",
                    home_score=105,
                    away_score=95,
                )
            ]

        def close(self):
            pass

    monkeypatch.setattr(
        ninjas,
        "catalog",
        lambda: [dict(id="1610612738", code="BOS"), dict(id="1610612747", code="LAL")],
    )
    report = check(store, client_factory=Client)
    assert report["calendar_matches"] == 1
    assert report["final_score_conflicts"] == 1
    assert store.frame("games").iloc[0].home_points == 100
