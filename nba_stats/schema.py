from __future__ import annotations

import math

STATS = {
    "points": "Puntos",
    "rebounds": "Rebotes",
    "assists": "Asistencias",
    "threes": "Triples",
    "steals": "Robos",
    "blocks": "Tapones",
    "turnovers": "Pérdidas",
    "fouls": "Faltas",
}
FIELDS = {
    "points": "points",
    "rebounds": "totReb",
    "assists": "assists",
    "threes": "tpm",
    "steals": "steals",
    "blocks": "blocks",
    "turnovers": "turnovers",
    "fouls": "pFouls",
}


def number(value):
    if value is None or str(value).strip() in {"", "-", "--"}:
        return None
    try:
        result = float(value)
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) and result >= 0 else None


def minutes(value):
    if value is None or str(value).strip() in {"", "-", "--"}:
        return None
    if ":" in str(value):
        try:
            m, s = map(float, str(value).split(":"))
            return m + s / 60 if m >= 0 and 0 <= s < 60 else None
        except ValueError:
            return None
    return number(value)


def games(payload):
    out = []
    states = {
        1: "SCHEDULED",
        2: "LIVE",
        3: "FINISHED",
        4: "POSTPONED",
        5: "DELAYED",
        6: "CANCELLED",
    }
    for g in payload:
        if g.get("league") != "standard" or int(g.get("stage") or 0) == 1:
            continue  # Pretemporada fuera del entrenamiento.
        home, away = g["teams"]["home"], g["teams"]["visitors"]
        state = states.get(g.get("status", {}).get("short"))
        if not state or not g.get("date", {}).get("start"):
            continue
        scores = g.get("scores") or {}
        hp = number((scores.get("home") or {}).get("points"))
        ap = number((scores.get("visitors") or {}).get("points"))
        if state == "FINISHED" and (hp is None or ap is None or hp == ap):
            continue
        out.append(
            dict(
                id=str(g["id"]),
                date=g["date"]["start"],
                season=int(g["season"]),
                stage=int(g.get("stage") or 0),
                status=state,
                home=str(home["id"]),
                away=str(away["id"]),
                home_name=home["name"],
                away_name=away["name"],
                home_points=hp if state == "FINISHED" else None,
                away_points=ap if state == "FINISHED" else None,
                periods=max(4, int((g.get("periods") or {}).get("total") or 4)),
            )
        )
    return out


def players(payload, known_games):
    out = []
    for p in payload:
        mid = str((p.get("game") or {}).get("id"))
        g = known_games.get(mid)
        if not g or g["status"] != "FINISHED":
            continue
        team = str((p.get("team") or {}).get("id"))
        if team not in {g["home"], g["away"]}:
            continue
        pid = str(p["player"]["id"])
        m = minutes(p.get("min"))
        values = {t: number(p.get(field)) for t, field in FIELDS.items()}
        # DNP explícito no se transforma en una actuación de cero puntos.
        played = m is not None and m > 0
        out.append(
            dict(
                id=f"{mid}:{pid}:{team}",
                game_id=mid,
                player_id=pid,
                player_name=" ".join(
                    str(p["player"].get(k) or "") for k in ("firstname", "lastname")
                ).strip(),
                team_id=team,
                date=g["date"],
                season=g["season"],
                minutes=m,
                played=played,
                **{k: v if played else None for k, v in values.items()},
            )
        )
    return out


def team_box(payload, game):
    out = []
    for row in payload:
        tid = str((row.get("team") or {}).get("id"))
        if tid not in {game["home"], game["away"]}:
            continue
        stats = row.get("statistics") or []
        if len(stats) != 1 or not isinstance(stats[0], dict):
            continue
        out.append(
            dict(
                id=f"{game['id']}:{tid}",
                game_id=game["id"],
                team_id=tid,
                **{t: number(stats[0].get(field)) for t, field in FIELDS.items()},
            )
        )
    return out
