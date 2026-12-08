from datetime import date

import httpx

from scripts.comprobar_nba_gratis import STATS, audit_free


def response(request, *, season="2026-27", played_date="2026-12-07"):
    if request.url.host == "cdn.nba.com":
        return httpx.Response(
            200,
            json={
                "leagueSchedule": {
                    "seasonYear": season,
                    "gameDates": [{"games": [{"gameId": "0022600001"}]}],
                }
            },
        )
    return httpx.Response(
        200,
        json={
            "resultSets": [
                {
                    "name": "LeagueGameLog",
                    "headers": ["PLAYER_ID", "TEAM_ID", "GAME_ID", "GAME_DATE", *STATS],
                    "rowSet": [[1, 1, "0022600001", played_date, 25, 5, 4, 3, 1, 1, 2, 3, 30]],
                }
            ]
        },
    )


def test_probe_validates_calendar_and_real_recent_fields_without_api_credentials(monkeypatch):
    monkeypatch.setenv("API_SPORTS_KEY", "TEST_PRIVATE_SECRET_123")
    calls = []

    def handler(request):
        assert "x-apisports-key" not in request.headers
        assert "authorization" not in request.headers
        assert "TEST_PRIVATE_SECRET_123" not in str(request.url)
        assert request.url.host in {"cdn.nba.com", "stats.nba.com"}
        calls.append(request)
        return response(request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = audit_free(client, date(2026, 12, 8))
    assert report["ready_for_integration_test"] is True
    assert report["trained"] is False
    assert report["players"]["latest_result"] == "2026-12-07"
    assert report["players"]["rows_with_recent_statistics"] == 1
    assert len(calls) == 3


def test_denied_requests_stop_each_source_without_retries_or_raw_errors():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(403, text="PRIVATE_TEST_BODY TEST_PRIVATE_SECRET_123")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = audit_free(client, date(2026, 12, 8))
    assert len(calls) == 2
    assert report["calendar"]["reason"] == "HTTP_403"
    assert report["players"]["reason"] == "HTTP_403"
    assert report["teams"]["reason"] == "NOT_TESTED_AFTER_PLAYER_CHECK_FAILED"
    assert "PRIVATE_TEST" not in str(report)
    assert report["ready_for_integration_test"] is False


def test_old_schedule_and_statistics_are_not_evidence_of_current_coverage():
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: response(request, season="2024-25", played_date="2024-12-07")
        )
    ) as client:
        report = audit_free(client, date(2026, 12, 8))
    assert report["calendar"]["ok"] is False
    assert report["players"]["ok"] is False
    assert report["ready_for_integration_test"] is False


def test_http_200_with_invalid_json_does_not_count_as_free_data():
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text="PRIVATE_TEST_HTML"))
    ) as client:
        report = audit_free(client, date(2026, 12, 8))
    assert report["calendar"]["reason"] == "NETWORK_OR_FORMAT"
    assert report["players"]["reason"] == "NETWORK_OR_FORMAT"
    assert report["ready_for_integration_test"] is False


def test_client_configuration_failure_is_shareable_and_has_no_traceback(monkeypatch, capsys):
    from scripts import comprobar_nba_gratis

    def unavailable(**kwargs):
        raise ImportError("PRIVATE_TEST_CONFIGURATION")

    monkeypatch.setattr(httpx, "Client", unavailable)
    comprobar_nba_gratis.main()
    output = capsys.readouterr().out
    assert "CLIENT_CONFIGURATION" in output
    assert "PRIVATE_TEST_CONFIGURATION" not in output
    assert "Traceback" not in output
