"""Prueba local de NBA.com: sin API-SPORTS, credenciales, persistencia ni entrenamiento."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone

import httpx

CALENDAR = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json"
LOGS = "https://stats.nba.com/stats/leaguegamelog"
STATS = ("PTS", "REB", "AST", "FG3M", "STL", "BLK", "TOV", "PF", "MIN")


def fetch(client, url, params=None):
    # Una solicitud por recurso; no reintentos, redirecciones ni evasión de rechazos.
    try:
        with client.stream("GET", url, params=params) as response:
            if response.status_code != 200:
                return None, f"HTTP_{response.status_code}"
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 12_000_000:
                    return None, "RESPONSE_TOO_LARGE"
        payload = json.loads(body)
        return (payload, None) if isinstance(payload, dict) else (None, "FORMAT")
    except httpx.TimeoutException:
        return None, "TIMEOUT"
    except (httpx.HTTPError, ValueError):
        return None, "NETWORK_OR_FORMAT"


def game_date(value):
    if not isinstance(value, str):
        return None
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%b %d %Y"):
        try:
            return datetime.strptime(value[:10] if fmt == "%Y-%m-%d" else value, fmt).date()
        except ValueError:
            pass
    return None


def statistic(value):
    try:
        if isinstance(value, str) and re.fullmatch(r"\d+:\d{2}", value):
            minutes, seconds = map(int, value.split(":"))
            return minutes + seconds / 60 if seconds < 60 else None
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (TypeError, ValueError):
        return None


def log_summary(data, today, kind):
    for dataset in data.get("resultSets", []):
        if not isinstance(dataset, dict) or dataset.get("name") != "LeagueGameLog":
            continue
        headers, rows = dataset.get("headers"), dataset.get("rowSet")
        required = {"GAME_ID", "GAME_DATE", "TEAM_ID", *STATS}
        if kind == "P":
            required.add("PLAYER_ID")
        if (
            not isinstance(headers, list)
            or not required.issubset(headers)
            or not isinstance(rows, list)
        ):
            return {"ok": False, "reason": "FIELDS_MISSING"}
        valid = []
        for row in rows:
            if not isinstance(row, list) or len(row) != len(headers):
                continue
            record = dict(zip(headers, row, strict=True))
            day = game_date(record["GAME_DATE"])
            values = [statistic(record[field]) for field in STATS]
            if (
                day is not None
                and today - timedelta(days=7) <= day <= today
                and re.fullmatch(r"00[245]\d{7}", str(record["GAME_ID"]))
                and all(v is not None for v in values)
                and values[-1] > 0
            ):
                valid.append((day, str(record["GAME_ID"])))
        return {
            "ok": bool(valid),
            "rows_with_recent_statistics": len(valid),
            "games": len({mid for _, mid in valid}),
            "latest_result": max((day for day, _ in valid), default=None).isoformat()
            if valid
            else None,
            "reason": None if valid else "NO_RECENT_COMPLETE_ROWS",
        }
    return {"ok": False, "reason": "FORMAT"}


def audit_free(client, today=None):
    today = today or datetime.now(timezone.utc).date()
    start = today.year - (today.month < 7)
    season = f"{start}-{(start + 1) % 100:02d}"
    report = {"season_requested": season, "uses_api_sports_key": False, "trained": False}
    data, error = fetch(client, CALENDAR)
    calendar = {"ok": False, "reason": error}
    if data is not None:
        schedule = data.get("leagueSchedule") or {}
        returned = str(schedule.get("seasonYear", ""))
        year = int(returned[:4]) if re.fullmatch(r"\d{4}-\d{2,4}", returned) else None
        games = [
            game
            for day in schedule.get("gameDates", [])
            for game in day.get("games", [])
            if re.fullmatch(r"00[245]\d{7}", str(game.get("gameId", "")))
        ]
        calendar = {
            "ok": year == start and bool(games),
            "season_returned": returned if year else None,
            "games": len(games),
            "reason": None if year == start and games else "NO_CURRENT_CALENDAR",
        }
    report["calendar"] = calendar
    params = {
        "Counter": 0,
        "DateFrom": (today - timedelta(days=7)).strftime("%m/%d/%Y"),
        "DateTo": "",
        "Direction": "DESC",
        "LeagueID": "00",
        "PlayerOrTeam": "P",
        "Season": season,
        "SeasonType": "Regular Season",
        "Sorter": "DATE",
    }
    data, error = fetch(client, LOGS, params)
    players = log_summary(data, today, "P") if data is not None else {"ok": False, "reason": error}
    report["players"] = players
    report["teams"] = {"ok": False, "reason": "NOT_TESTED_AFTER_PLAYER_CHECK_FAILED"}
    if players["ok"]:
        data, error = fetch(client, LOGS, {**params, "PlayerOrTeam": "T"})
        report["teams"] = (
            log_summary(data, today, "T") if data is not None else {"ok": False, "reason": error}
        )
    report["ready_for_integration_test"] = all(
        report[k]["ok"] for k in ("calendar", "players", "teams")
    )
    return report


def main():
    print("Prueba NBA.com sin claves ni cuota de API-SPORTS. Puede tardar hasta un minuto.")
    # Cliente independiente: nunca se leen .env, st.secrets, SQLite ni cabeceras de API-NBA.
    try:
        with httpx.Client(timeout=15, follow_redirects=False) as client:
            report = audit_free(client)
    except ImportError:
        report = {"ok": False, "reason": "CLIENT_CONFIGURATION", "trained": False}
    except (KeyError, TypeError, AttributeError, ValueError):
        report = {"ok": False, "reason": "UNEXPECTED_FORMAT", "trained": False}
    print(json.dumps(report, ensure_ascii=True, indent=2))
    print(
        "Comparte esta salida. No incluye claves. Esta prueba no descarga datos a la base ni entrena."
    )


if __name__ == "__main__":
    main()
