import json

import httpx
import pandas as pd
import pytest

from nba_stats import config
from nba_stats.provider import API, ProviderError, QuotaError, audit_access, sync
from nba_stats.schema import games
from nba_stats.store import Store


@pytest.fixture
def account(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("API_SPORTS_KEY", "TEST_PRIVATE_SECRET_123")
    return Store(tmp_path / "nba.sqlite")


def test_header_only_auth_cache_and_reflected_key_redaction(account):
    calls = []

    def handler(request):
        assert request.headers["x-apisports-key"] == "TEST_PRIVATE_SECRET_123"
        assert "SECRET" not in str(request.url)
        calls.append(1)
        return httpx.Response(
            200, json={"errors": [], "response": [{"name": "TEST_PRIVATE_SECRET_123"}]}
        )

    api = API(account, transport=httpx.MockTransport(handler), interval=0)
    assert api.get("/teams", {"league": "standard"}) == [{"name": "[REDACTED]"}]
    api.get("/teams", {"league": "standard"})
    api.close()
    assert len(calls) == 1


def test_http_200_errors_do_not_become_data_or_show_body(account):
    api = API(
        account,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"errors": {"token": "TEST_PRIVATE_SECRET_123"}, "response": []}
            )
        ),
        interval=0,
    )
    with pytest.raises(ProviderError) as e:
        api.get("/seasons")
    assert "SECRET" not in str(e.value)
    api.close()


def test_status_response_never_stores_personal_account(account):
    api = API(
        account,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "errors": [],
                    "response": {
                        "account": {"email": "PRIVATE_TEST_EMAIL"},
                        "subscription": {"active": True},
                        "requests": {"limit_day": 100},
                    },
                },
            )
        ),
        interval=0,
    )
    result = api.get("/status")
    api.close()
    assert result == {"subscription_active": True, "daily_limit": 100}
    with account.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM cache").fetchone()[0] == 0
    assert "PRIVATE_TEST_EMAIL" not in json.dumps(result)


def test_game_scope_excludes_preseason_and_keeps_overtime_totals():
    g = {
        "id": 1,
        "league": "standard",
        "season": 2025,
        "stage": 2,
        "date": {"start": "2025-10-01T22:00:00Z"},
        "status": {"short": 3},
        "teams": {"home": {"id": 1, "name": "A"}, "visitors": {"id": 2, "name": "B"}},
        "scores": {"home": {"points": 125}, "visitors": {"points": 120}},
        "periods": {"total": 5},
    }
    assert games([g])[0]["home_points"] == 125
    assert games([{**g, "stage": 1}]) == []


def test_official_boxes_backfill_all_time_segments(trained):
    from nba_stats.provider import box_queue

    store, _ = trained
    frame = store.frame("games")
    result = box_queue(frame, [], {}, 12)
    dates = pd.to_datetime(frame.date, utc=True).dt.floor("D").sort_values().unique()
    v, t = [pd.Timestamp(dates[int(len(dates) * f)]) for f in (0.6, 0.8)]
    selected = pd.to_datetime([r["date"] for r in result], utc=True)
    assert sum(selected < v) == 6
    assert sum((selected >= v) & (selected < t)) == 3
    assert sum(selected >= t) == 3
    assert len({r["id"] for r in result}) == 12
    complete = [r["id"] for r in result]
    assert not set(complete).intersection(r["id"] for r in box_queue(frame, complete, {}, 12))


def game_response(season):
    return {
        "id": season,
        "league": "standard",
        "season": season,
        "stage": 2,
        "date": {"start": f"{season}-10-25T22:00:00Z"},
        "status": {"short": 3},
        "teams": {"home": {"id": 1, "name": "A"}, "visitors": {"id": 2, "name": "B"}},
        "scores": {"home": {"points": 110}, "visitors": {"points": 105}},
    }


def test_explicit_season_restrictions_preserve_download_and_try_suggested_years(
    account, monkeypatch
):
    monkeypatch.setenv("NBA_HISTORY_SEASONS", "3")
    monkeypatch.setenv("NBA_BOX_GAMES_PER_SYNC", "0")
    monkeypatch.setenv("NBA_PLAYER_GAMES_PER_SYNC", "0")
    calls = []
    today = pd.Timestamp.now(tz="America/New_York")
    current = today.year - (today.month < 7)
    recent = [current - i for i in range(3)]
    allowed = [current - i for i in range(3, 6)]

    def handler(request):
        path, params = request.url.path, dict(request.url.params)
        calls.append((path, params))
        if path == "/teams":
            data = [{"id": i, "nbaFranchise": True} for i in [1, 2]]
        elif path == "/seasons":
            data = [*recent, *allowed]
        elif path == "/games":
            season = int(params["season"])
            if season in recent:
                return httpx.Response(
                    200,
                    json={
                        "errors": {
                            "plan": f"Free plans do not have access to this season, try from {min(allowed)} to {max(allowed)}."
                        },
                        "response": [],
                    },
                )
            data = [game_response(season)]
        else:
            assert path == "/players/statistics"
            assert int(params["season"]) in allowed
            data = []
        return httpx.Response(200, json={"errors": [], "response": data})

    report = sync(
        account,
        api_factory=lambda store: API(store, transport=httpx.MockTransport(handler), interval=0),
    )
    assert report["seasons"] == allowed
    assert report["skipped_seasons"] == recent[:1]
    assert report["games"] == 3
    assert set(account.frame("games").season) == set(allowed)
    assert "SEASON_ACCESS" in report["warnings"][0]
    assert len([p for p, _ in calls if p == "/games"]) == 4
    assert account.state("last_sync") == report


@pytest.mark.parametrize(
    "errors,code,marker",
    [
        (
            {"league": "The league parameter does not exist. PRIVATE_TEST_EMAIL"},
            "FILTER_REJECTED",
            "league",
        ),
        ({"token": "Invalid API key TEST_PRIVATE_SECRET_123"}, "AUTH", "credencial"),
        (
            {"unknown": "TEST_PRIVATE_SECRET_123 https://private.invalid PRIVATE_TEST_EMAIL"},
            "API_RESPONSE",
            "/games",
        ),
    ],
)
def test_diagnostic_explains_rejection_without_exposing_body(account, errors, code, marker):
    api = API(
        account,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"errors": errors, "response": []})
        ),
        interval=0,
    )
    with pytest.raises(ProviderError) as caught:
        api.get("/games", {"league": "standard", "season": 2026})
    api.close()
    message = str(caught.value)
    assert caught.value.code == code
    assert all(part in message for part in [marker, "2026", "/games"])
    assert all(
        part not in message
        for part in ["TEST_PRIVATE_SECRET_123", "PRIVATE_TEST_EMAIL", "https://"]
    )
    with account.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM cache").fetchone()[0] == 0


def test_http_200_quota_error_stops_more_requests(account):
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(
            200,
            json={"errors": {"requests": "You have reached the request limit."}, "response": []},
        )

    api = API(account, transport=httpx.MockTransport(handler), interval=0)
    for _ in range(2):
        with pytest.raises(QuotaError):
            api.get("/games", {"season": 2026})
    api.close()
    assert len(calls) == 1


def test_filter_error_does_not_waste_quota_trying_other_seasons(account, monkeypatch):
    monkeypatch.setenv("NBA_HISTORY_SEASONS", "3")
    calls = []

    def handler(request):
        path = request.url.path
        calls.append(path)
        data = []
        if path == "/seasons":
            data = [2025, 2024, 2023]
        elif path == "/games":
            return httpx.Response(
                200, json={"errors": {"league": "Invalid parameter."}, "response": []}
            )
        return httpx.Response(200, json={"errors": [], "response": data})

    account.upsert("games", [{"id": "existing", "season": 2023}])
    report = sync(
        account,
        api_factory=lambda store: API(store, transport=httpx.MockTransport(handler), interval=0),
    )
    assert calls.count("/games") == 1
    assert "FILTER_REJECTED" in report["errors"][0]
    assert list(account.frame("games").id) == ["existing"]


def test_audit_continues_past_restricted_season_and_reports_each_resource(account):
    closed = []

    class FakeAPI:
        def __init__(self, store):
            pass

        def get(self, path, params=None, **kwargs):
            if path == "/status":
                return {"subscription_active": True, "daily_limit": 100}
            if path == "/seasons":
                return [2025, 2024]
            if path == "/games":
                if params["season"] == 2025:
                    raise ProviderError("Temporada restringida.", code="SEASON_ACCESS")
                return [game_response(2024)]
            if path == "/games/statistics":
                raise ProviderError("Recurso rechazado.", code="FILTER_REJECTED")
            assert path == "/players/statistics"
            return [{"min": "30:00", "points": 15}]

        def close(self):
            closed.append(True)

    report = audit_access(account, api_factory=FakeAPI)
    assert report["season"] == 2024
    assert report["skipped_seasons"] == [2025]
    assert report["team_statistics"] is False
    assert report["player_statistics"] is True
    assert "FILTER_REJECTED" in report["errors"][0]
    assert len(report["warnings"]) == 1
    assert closed == [True]


def test_cli_audit_prints_safe_diagnostic_even_when_check_fails(monkeypatch, tmp_path, capsys):
    from nba_stats import __main__ as cli

    monkeypatch.setenv("NBA_SOURCE", "api_sports")

    monkeypatch.setenv("NBA_DB", str(tmp_path / "audit.sqlite"))
    monkeypatch.setattr(
        cli, "audit_access", lambda _: {"errors": ["[FILTER_REJECTED] /games: filtro league."]}
    )
    with pytest.raises(SystemExit) as caught:
        cli.main(["audit"])
    assert caught.value.code == 2
    assert "FILTER_REJECTED" in capsys.readouterr().out


def test_legacy_players_are_requested_by_game_and_resume_without_season_only_filter(
    account, monkeypatch
):
    monkeypatch.setenv("NBA_BOX_GAMES_PER_SYNC", "0")
    monkeypatch.setenv("NBA_PLAYER_GAMES_PER_SYNC", "1")
    player_requests = []

    def handler(request):
        path = request.url.path
        if path == "/seasons":
            data = [2024]
        elif path == "/teams":
            data = [{"id": i, "nbaFranchise": True} for i in [1, 2]]
        elif path == "/games":
            data = [game_response(2024)]
        else:
            assert path == "/players/statistics"
            assert dict(request.url.params) == {"game": "2024"}
            player_requests.append(1)
            data = [
                dict(
                    player={"id": i, "firstname": "Prueba", "lastname": str(i)},
                    game={"id": 2024},
                    team={"id": 1 if i <= 5 else 2},
                    min="48:00",
                    points=10,
                    totReb=5,
                    assists=3,
                    tpm=1,
                    steals=1,
                    blocks=0,
                    turnovers=1,
                    pFouls=2,
                )
                for i in range(1, 11)
            ]
        return httpx.Response(200, json={"errors": [], "response": data})

    def factory(store):
        return API(store, transport=httpx.MockTransport(handler), interval=0)

    report = sync(account, api_factory=factory)
    assert not report["errors"]
    assert report["player_rows"] == 10
    assert account.state("complete_player_games") == ["2024"]
    report = sync(account, api_factory=factory)
    assert report["player_rows"] == 0
    assert len(account.frame("players")) == 10
    assert len(player_requests) == 1
