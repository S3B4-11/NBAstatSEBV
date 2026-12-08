from __future__ import annotations

import pandas as pd
from threadpoolctl import threadpool_limits

from nba_stats.features import tables
from nba_stats.model import win_probability
from nba_stats.schema import STATS


def context(store, fixture):
    rows = store.frame("availability")
    if rows.empty:
        return {}
    at = pd.to_datetime(rows.observed_at, utc=True)
    tip = pd.Timestamp(fixture["date"])
    rows = rows.loc[
        rows.game_id.eq(str(fixture["id"])) & (at < tip) & (at >= tip - pd.Timedelta(hours=48))
    ]
    return {r["player_id"]: r["status"] for r in rows.sort_values("observed_at").to_dict("records")}


@threadpool_limits.wrap(limits=2)
def forecast(store, bundle, fixture, player_id=None, line=20.5, line_target="points"):
    date = pd.Timestamp(fixture["date"])
    if date <= pd.Timestamp(bundle.report["last_result"]):
        raise ValueError(
            "Para partidos históricos usa Evaluación. El modelo ya aprendió de fechas posteriores."
        )
    _, _, history = tables(store, cutoff=date, collect=False)
    home, away = str(fixture["home"]), str(fixture["away"])
    if min(len(history.teams[home]), len(history.teams[away])) < 5:
        raise ValueError("Algún equipo tiene menos de cinco partidos anteriores conocidos.")
    rows = []
    for own, other, side in [(home, away, "home"), (away, home, "away")]:
        rows.append(
            {
                "game_id": str(fixture["id"]),
                "side": side,
                **history.team(own, other, date, side == "home"),
            }
        )
    rows = pd.DataFrame(rows)
    result = {
        "fixture": {k: str(fixture[k]) for k in ["id", "date", "home", "away"]},
        "model_id": bundle.report["model_id"],
        "teams": {},
        "warnings": [],
    }
    probability = float(win_probability(bundle, rows)[0])
    result["winner"] = {"home": probability, "away": 1 - probability}
    for target in STATS:
        model = bundle.models.get("teams:" + target)
        if model is not None:
            result["teams"][target] = {
                s: model.estimate(rows.loc[rows.side.eq(s)]) for s in ["home", "away"]
            }
    states = context(store, fixture)
    available = []
    for pid, past in history.players.items():
        latest = past[-1]
        if (
            len(past) >= 5
            and latest["team_id"] in {home, away}
            and (date - latest["date"]).days <= 60
        ):
            available.append(
                {
                    "player_id": pid,
                    "player_name": latest["player_name"],
                    "team_id": latest["team_id"],
                    "status": states.get(pid, "Sin confirmación previa"),
                    "last_played": latest["date"].isoformat(),
                }
            )
    result["players"] = available
    if player_id is not None:
        candidate = next((p for p in available if p["player_id"] == str(player_id)), None)
        if candidate is None:
            raise ValueError(
                "Jugador sin historial reciente suficiente en los equipos de este cruce."
            )
        result["player"] = {**candidate, "estimates": {}}
        if candidate["status"] == "OUT":
            result["player"]["unavailable"] = (
                "Baja informada antes del partido: no se publica una proyección de actuación."
            )
            return result
        own = candidate["team_id"]
        other = away if own == home else home
        features = pd.DataFrame([history.player(str(player_id), own, other, date, own == home)])
        for target in [*STATS, "minutes"]:
            model = bundle.models.get("players:" + target)
            if model is not None:
                result["player"]["estimates"][target] = model.estimate(
                    features, line if target == line_target else None
                )
        parts = result["player"]["estimates"]
        if all(t in parts for t in ["points", "rebounds", "assists"]):
            result["player"]["pra_mean"] = sum(
                parts[t]["mean"] for t in ["points", "rebounds", "assists"]
            )
        if line_target in parts:
            result["player"]["line"] = {
                "target": line_target,
                "value": float(line),
                "over": parts[line_target]["over"],
            }
        result["warnings"].append(
            "Proyección condicionada a que el jugador participe. La convocatoria y los minutos no están confirmados; una baja no aplica ajustes arbitrarios al equipo."
        )
    if (date - pd.Timestamp(bundle.report["last_result"])).days > 14:
        result["warnings"].append(
            "Modelo con resultados antiguos: actualiza datos antes de interpretar estas estimaciones."
        )
    return result


def import_availability(store, frame):
    required = {"game_id", "player_id", "observed_at", "status"}
    if not required.issubset(frame):
        raise ValueError("Faltan game_id, player_id, observed_at o status.")
    games = store.frame("games").set_index("id")
    records = []
    for r in frame.to_dict("records"):
        mid, pid = str(r["game_id"]), str(r["player_id"])
        at = pd.Timestamp(r["observed_at"])
        if (
            at.tzinfo is None
            or mid not in games.index
            or r["status"] not in {"OUT", "QUESTIONABLE", "DOUBTFUL", "PROBABLE", "AVAILABLE"}
        ):
            raise ValueError("Estado, fecha con zona horaria o identificador inválido.")
        if at >= pd.Timestamp(games.loc[mid, "date"]):
            raise ValueError("El snapshot debe haberse observado antes del inicio.")
        records.append(
            {
                "id": f"{mid}:{pid}:{at.isoformat()}",
                "game_id": mid,
                "player_id": pid,
                "observed_at": at.isoformat(),
                "status": r["status"],
            }
        )
    store.upsert("availability", records)
    return len(records)
