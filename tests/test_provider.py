import json

import httpx
import pandas as pd
import pytest

from nba_stats import config
from nba_stats.provider import API, ProviderError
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
