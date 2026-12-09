"""NBA.com mediante nba_api. IDs propios de NBA, sin claves ni mezcla de proveedores."""

from __future__ import annotations

import hashlib
import json
import re
import time

import pandas as pd
import requests

from nba_stats import config, schema
from nba_stats.provider import ProviderError

FIELDS = {
    "points": "PTS",
    "rebounds": "REB",
    "assists": "AST",
    "threes": "FG3M",
    "steals": "STL",
    "blocks": "BLK",
    "turnovers": "TOV",
    "fouls": "PF",
}
LOG_COLUMNS = {
    "GAME_ID",
    "GAME_DATE",
    "TEAM_ID",
    "TEAM_ABBREVIATION",
    "TEAM_NAME",
    "MATCHUP",
    "WL",
    "MIN",
    "PLAYER_ID",
    "PLAYER_NAME",
    *FIELDS.values(),
}
SCHEDULE_COLUMNS = {
    "seasonYear",
    "gameId",
    "gameStatus",
    "gameStatusText",
    "gameDateTimeUTC",
    "gameTimeUTC",
    "gameDateUTC",
    "homeTeam_teamId",
    "awayTeam_teamId",
    "homeTeam_score",
    "awayTeam_score",
}


def identifier(value):
    text = str(value)
    if text.endswith(".0"):
        text = text[:-2]
    return text if text.isdigit() else None


def valid_game(mid, season):
    return bool(mid and re.fullmatch(r"00[245]\d{7}", mid) and mid[3:5] == f"{season % 100:02d}")


def result_available(day):
    # Sin un timestamp de publicación histórico, usar una disponibilidad
    # conservadora: mediodía UTC del día siguiente al día NBA (US/Eastern).
    return (pd.Timestamp(day, tz="UTC") + pd.Timedelta(days=1, hours=12)).isoformat()


def catalog():
    from nba_api.stats.static import teams

    return [
        dict(id=str(t["id"]), name=t["full_name"], code=t["abbreviation"], source="nba_com")
        for t in teams.get_teams()
    ]


def bind(store):
    bound = store.state("data_source")
    games = store.frame("games")
    compatible = games.empty or ("source" in games and games.source.eq("nba_com").all())
    if (bound and bound != "nba_com") or not compatible:
        raise ProviderError(
            "Esta base contiene otra fuente. Usa NBA_DB=data/nba_com.sqlite para NBA.com; conserva la base anterior."
        )
    store.set_state("data_source", "nba_com")


class NBAClient:
    def __init__(self, store, interval=1.2):
        self.store, self.interval, self.last = store, interval, 0

    def teams(self):
        return catalog()

    def fetch(self, kind, season, season_type="Regular Season", date_from="", *, cache=True):
        from nba_api.stats.endpoints import leaguegamelog, playergamelogs, scheduleleaguev2

        if kind not in {"schedule", "teams", "players"}:
            raise ValueError("Recurso NBA.com no reconocido.")
        key = hashlib.sha256(
            json.dumps(["nba_com_v1", kind, season, season_type, date_from]).encode()
        ).hexdigest()
        current = pd.Timestamp.now(tz="America/New_York")
        start = int(season[:4])
        ttl = 21600 if start >= current.year - (current.month < 7) else 30 * 86400
        if kind == "schedule":
            ttl = 21600
        cached = self.store.cache_get(key, ttl) if cache else None
        if cached is not None:
            return cached
        time.sleep(max(0, self.interval - (time.monotonic() - self.last)))
        timeout = config.integer("NBA_REQUEST_TIMEOUT", 20, 5, 45)
        try:
            if kind == "schedule":
                endpoint = scheduleleaguev2.ScheduleLeagueV2(season=season, timeout=timeout)
                frame = endpoint.season_games.get_data_frame()
                required = {"gameId", "gameStatus", "homeTeam_teamId", "awayTeam_teamId"}
            elif kind == "teams":
                endpoint = leaguegamelog.LeagueGameLog(
                    season=season,
                    season_type_all_star=season_type,
                    player_or_team_abbreviation="T",
                    date_from_nullable=date_from,
                    timeout=timeout,
                )
                frame = endpoint.league_game_log.get_data_frame()
                required = {"GAME_ID", "GAME_DATE", "TEAM_ID", "MATCHUP", "WL", "PTS"}
            else:
                endpoint = playergamelogs.PlayerGameLogs(
                    season_nullable=season,
                    season_type_nullable=season_type,
                    date_from_nullable=date_from,
                    timeout=timeout,
                )
                frame = endpoint.player_game_logs.get_data_frame()
                required = {
                    "GAME_ID",
                    "TEAM_ID",
                    "PLAYER_ID",
                    "PLAYER_NAME",
                    "MIN",
                    *FIELDS.values(),
                }
        except requests.exceptions.Timeout:
            raise ProviderError(
                f"NBA.com no respondió a {kind}. Se detiene esta descarga y se conserva el progreso. Prueba desde tu conexión de Windows.",
                code="NBA_TIMEOUT",
            ) from None
        except (
            requests.exceptions.RequestException,
            ValueError,
            KeyError,
            AttributeError,
            TypeError,
            ImportError,
        ):
            raise ProviderError(
                f"NBA.com rechazó la consulta o cambió el formato de {kind}. No se reintenta ni se cambia de red automáticamente.",
                code="NBA_RESPONSE",
            ) from None
        finally:
            self.last = time.monotonic()
        if not required.issubset(frame.columns):
            raise ProviderError(
                f"NBA.com: faltan columnas necesarias en {kind}.", code="NBA_FIELDS"
            )
        columns = SCHEDULE_COLUMNS if kind == "schedule" else LOG_COLUMNS
        frame = frame.loc[:, [c for c in frame.columns if c in columns]].astype(object)
        data = frame.where(frame.notna(), None).to_dict("records")
        if cache:
            self.store.cache_set(key, data)
        return data


def schedule_games(rows, season, teams):
    names = {t["id"]: t["name"] for t in teams}
    result = []
    for row in rows:
        mid = identifier(row.get("gameId"))
        home, away = identifier(row.get("homeTeam_teamId")), identifier(row.get("awayTeam_teamId"))
        if not valid_game(mid, season) or home not in names or away not in names or home == away:
            continue
        value = row.get("gameDateTimeUTC") or row.get("gameTimeUTC")
        if value and "T" not in str(value) and row.get("gameDateUTC"):
            value = str(row["gameDateUTC"])[:10] + "T" + str(value)
        try:
            at = pd.Timestamp(value)
            if pd.isna(at):
                continue
            at = at.tz_localize("UTC") if at.tzinfo is None else at.tz_convert("UTC")
        except (ValueError, TypeError):
            continue
        state = {1: "SCHEDULED", 2: "LIVE", 3: "FINISHED"}.get(schema.number(row.get("gameStatus")))
        status_text = str(row.get("gameStatusText") or "").lower()
        if "postpon" in status_text:
            state = "POSTPONED"
        if "cancel" in status_text:
            state = "CANCELLED"
        if state is None:
            continue
        hp, ap = schema.number(row.get("homeTeam_score")), schema.number(row.get("awayTeam_score"))
        if state == "FINISHED" and (hp is None or ap is None or hp == ap):
            continue
        result.append(
            dict(
                id=mid,
                date=at.isoformat(),
                season=season,
                stage=2,
                status=state,
                home=home,
                away=away,
                home_name=names[home],
                away_name=names[away],
                home_points=hp if state == "FINISHED" else None,
                away_points=ap if state == "FINISHED" else None,
                source="nba_com",
                date_precision="tipoff",
                outcome_available_at=result_available(at.tz_convert("America/New_York").date())
                if state == "FINISHED"
                else None,
            )
        )
    return result


def completed_games(rows, season, teams, known):
    names = {t["id"]: t["name"] for t in teams}
    frame = pd.DataFrame(rows)
    if frame.empty:
        return [], [], 0
    games, boxes, conflicts = [], [], 0
    for raw_mid, group in frame.groupby("GAME_ID"):
        mid = identifier(raw_mid)
        if not valid_game(mid, season) or len(group) != 2:
            continue
        pair = group.to_dict("records")
        home = next((r for r in pair if " vs. " in str(r.get("MATCHUP"))), None)
        away = next((r for r in pair if " @ " in str(r.get("MATCHUP"))), None)
        if home is None or away is None:
            continue
        h, a = identifier(home.get("TEAM_ID")), identifier(away.get("TEAM_ID"))
        hp, ap = schema.number(home.get("PTS")), schema.number(away.get("PTS"))
        if h not in names or a not in names or h == a or hp is None or ap is None or hp == ap:
            continue
        if {home.get("WL"), away.get("WL")} != {"W", "L"} or (home["WL"] == "W") != (hp > ap):
            continue
        old = known.get(mid)
        if old and (
            old["home"] != h
            or old["away"] != a
            or (
                old["status"] == "FINISHED"
                and (old["home_points"] != hp or old["away_points"] != ap)
            )
        ):
            conflicts += 1
            continue
        try:
            day = pd.Timestamp(home["GAME_DATE"]).date()
            if (
                day != pd.Timestamp(away["GAME_DATE"]).date()
                or day > pd.Timestamp.now(tz="America/New_York").date()
            ):
                continue
        except (TypeError, ValueError):
            continue
        # Sin calendario, el inicio del día NBA es un límite inferior conservador
        # del inicio; la disponibilidad del resultado se conserva por separado.
        at = (
            old["date"]
            if old
            else pd.Timestamp(day, tz="America/New_York").tz_convert("UTC").isoformat()
        )
        precision = old.get("date_precision", "tipoff") if old else "day_start"
        games.append(
            dict(
                id=mid,
                date=at,
                season=season,
                stage=2,
                status="FINISHED",
                home=h,
                away=a,
                home_name=names[h],
                away_name=names[a],
                home_points=hp,
                away_points=ap,
                source="nba_com",
                date_precision=precision,
                outcome_available_at=result_available(day),
            )
        )
        for r, tid in [(home, h), (away, a)]:
            boxes.append(
                dict(
                    id=f"{mid}:{tid}",
                    game_id=mid,
                    team_id=tid,
                    source="nba_com",
                    **{t: schema.number(r.get(col)) for t, col in FIELDS.items()},
                )
            )
    return games, boxes, conflicts


def player_records(rows, known):
    out = []
    for r in rows:
        mid, pid, team = (
            identifier(r.get("GAME_ID")),
            identifier(r.get("PLAYER_ID")),
            identifier(r.get("TEAM_ID")),
        )
        game = known.get(mid)
        if (
            not pid
            or not game
            or game["status"] != "FINISHED"
            or team not in {game["home"], game["away"]}
        ):
            continue
        mins = schema.minutes(r.get("MIN"))
        played = mins is not None and mins > 0
        out.append(
            dict(
                id=f"{mid}:{pid}:{team}",
                game_id=mid,
                player_id=pid,
                player_name=str(r.get("PLAYER_NAME") or ""),
                team_id=team,
                date=game["date"],
                season=game["season"],
                minutes=mins,
                played=played,
                source="nba_com",
                **{t: schema.number(r.get(col)) if played else None for t, col in FIELDS.items()},
            )
        )
    return out


def sync(store, *, progress=None, client_factory=NBAClient):
    bind(store)
    client = client_factory(store)
    announce = progress or (lambda _: None)
    report = dict(
        data_source="nba_com",
        seasons=[],
        games=0,
        player_rows=0,
        team_boxes=0,
        errors=[],
        warnings=[],
    )
    try:
        teams = client.teams()
        store.upsert("teams", teams)
        today = pd.Timestamp.now(tz="America/New_York")
        latest = today.year - (today.month < 7)
        for start in range(latest, latest - config.integer("NBA_HISTORY_SEASONS", 3, 1, 8), -1):
            season = f"{start}-{(start + 1) % 100:02d}"
            announce(f"NBA.com: calendario {season}…")
            schedule = schedule_games(client.fetch("schedule", season), start, teams)
            store.upsert("games", schedule)
            report["games"] += len(schedule)
            if not schedule:
                report["warnings"].append(
                    f"Calendario {season} vacío; los registros históricos no inventan próximos partidos."
                )
            for kind in ["Regular Season", "Playoffs"]:
                announce(f"NBA.com: equipos {season}, {kind}…")
                known = {g["id"]: g for g in store.frame("games").to_dict("records")}
                games, boxes, conflicts = completed_games(
                    client.fetch("teams", season, kind), start, teams, known
                )
                store.upsert("games", games)
                store.upsert("boxes", boxes)
                report["games"] += len([g for g in games if g["id"] not in known])
                report["team_boxes"] += len(boxes)
                if conflicts:
                    report["warnings"].append(
                        f"{conflicts} partidos con datos oficiales contradictorios omitidos."
                    )
                announce(f"NBA.com: jugadores {season}, {kind}…")
                known = {g["id"]: g for g in store.frame("games").to_dict("records")}
                players = player_records(client.fetch("players", season, kind), known)
                store.upsert("players", players)
                report["player_rows"] += len(players)
            report["seasons"].append(start)
        if not report["player_rows"]:
            report["warnings"].append(
                "No se importaron actuaciones de jugadores. Revisa cobertura antes de usar proyecciones individuales."
            )
    except (ProviderError, RuntimeError) as error:
        report["errors"].append(str(error))
    report["updated_at"] = pd.Timestamp.now(tz="UTC").isoformat()
    store.set_state("last_sync", report)
    return report


def audit_access(store, *, client_factory=NBAClient):
    client = client_factory(store)
    today = pd.Timestamp.now(tz="America/New_York")
    start = today.year - (today.month < 7)
    season = f"{start}-{(start + 1) % 100:02d}"
    report = dict(data_source="nba_com", season=season, requires_key=False, errors=[], warnings=[])
    since = (today - pd.Timedelta(days=7)).strftime("%m/%d/%Y")
    try:
        report["calendar_rows"] = len(
            schedule_games(client.fetch("schedule", season, cache=False), start, client.teams())
        )
        for kind in ["teams", "players"]:
            data = client.fetch(kind, season, date_from=since, cache=False)
            recent = []
            for row in data:
                try:
                    day = pd.Timestamp(row.get("GAME_DATE")).date()
                except (TypeError, ValueError):
                    continue
                if pd.isna(day):
                    continue
                if (
                    valid_game(identifier(row.get("GAME_ID")), start)
                    and (today - pd.Timedelta(days=7)).date() <= day <= today.date()
                ):
                    recent.append(row)
            report[kind + "_rows_last_week"] = len(recent)
            required = {"MIN", *FIELDS.values()}
            report[kind + "_fields_present"] = bool(recent) and required.issubset(recent[0])
            complete = [
                row
                for row in recent
                if all(schema.number(row.get(col)) is not None for col in FIELDS.values())
                and (schema.minutes(row.get("MIN")) or 0) > 0
            ]
            report[kind + "_complete_stat_rows"] = len(complete)
        report["ready_for_sync"] = bool(
            report["calendar_rows"]
            and report.get("teams_complete_stat_rows")
            and report.get("players_complete_stat_rows")
        )
    except (ProviderError, RuntimeError) as error:
        report["errors"].append(str(error))
    return report
