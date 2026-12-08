"""API-NBA v2: cuota compartida local, caché y errores sin secretos."""

from __future__ import annotations

import hashlib
import json
import time

import httpx
import pandas as pd

from nba_stats import schema
from nba_stats.config import api_key, integer


class ProviderError(RuntimeError):
    pass


class QuotaError(ProviderError):
    pass


def box_queue(frame, complete, attempts, limit):
    f = frame.loc[frame.status.eq("FINISHED")].copy()
    if f.empty or limit == 0:
        return []
    f["date"] = pd.to_datetime(f.date, utc=True)
    dates = f.date.dt.floor("D").sort_values().unique()
    v, t = [pd.Timestamp(dates[int(len(dates) * fraction)]) for fraction in (0.6, 0.8)]
    now = time.time()
    f = f.loc[~f.id.isin(complete) & f.id.map(lambda mid: now - attempts.get(mid, 0) >= 7 * 86400)]
    pools = [f.loc[f.date < v], f.loc[(f.date >= v) & (f.date < t)], f.loc[f.date >= t]]
    pools = [p.sort_values("date", ascending=False).to_dict("records") for p in pools]
    out = []
    while len(out) < limit and any(pools):
        for index in (0, 0, 1, 2):
            if pools[index] and len(out) < limit:
                out.append(pools[index].pop(0))
    return out


class API:
    def __init__(self, store, transport=None, interval=6.2):
        self.store = store
        self.secret = api_key()
        self.interval = interval
        self.last = 0
        self.client = httpx.Client(
            base_url="https://v2.nba.api-sports.io",
            headers={"x-apisports-key": self.secret},
            transport=transport,
            timeout=60,
            follow_redirects=False,
        )

    def close(self):
        self.client.close()

    def get(self, endpoint, params=None, ttl=21600):
        if endpoint not in {
            "/seasons",
            "/leagues",
            "/teams",
            "/games",
            "/players/statistics",
            "/games/statistics",
            "/status",
        }:
            raise ValueError("Recurso no autorizado por este cliente.")
        params = params or {}
        if set(params) - {"season", "league", "id", "game", "team", "date"}:
            raise ValueError("Filtro no reconocido.")
        key = hashlib.sha256(json.dumps([endpoint, params], sort_keys=True).encode()).hexdigest()
        cached = self.store.cache_get(key, ttl)
        if cached is not None:
            return cached
        day = str(pd.Timestamp.now(tz="UTC").date())
        if self.store.state("quota_blocked") == day:
            raise QuotaError("Cuota del proveedor alcanzada. Espera su renovación diaria.")
        self.store.reserve(integer("NBA_DAILY_BUDGET", 85, 1, 90))
        time.sleep(max(0, self.interval - (time.monotonic() - self.last)))
        try:
            r = self.client.get(endpoint, params=params)
            self.last = time.monotonic()
            if r.status_code == 429:
                self.store.set_state("quota_blocked", day)
                raise QuotaError("Límite del proveedor alcanzado. No se seguirá consultando hoy.")
            if r.status_code in {401, 403}:
                raise ProviderError(
                    "Acceso API-NBA rechazado. Revisa la clave y el acceso del plan gratuito."
                )
            if r.status_code != 200:
                raise ProviderError("API-NBA no pudo completar la consulta.")
            payload = r.json()
        except (httpx.HTTPError, ValueError):
            raise ProviderError(
                "API-NBA no entregó una respuesta válida. Se conserva el progreso."
            ) from None
        if not isinstance(payload, dict) or payload.get("errors"):
            raise ProviderError(
                "API-NBA rechazó los filtros o el recurso. Comprueba acceso y cobertura en tu panel."
            )
        data = payload.get("response")
        if data is None:
            raise ProviderError("API-NBA no entregó el formato esperado.")
        # No guardar /status: contiene datos personales de la cuenta.
        if endpoint == "/status":
            return {
                "subscription_active": bool(data.get("subscription", {}).get("active")),
                "daily_limit": data.get("requests", {}).get("limit_day"),
            }
        data = json.loads(json.dumps(data).replace(self.secret, "[REDACTED]"))
        if endpoint == "/games/statistics" and any(not isinstance(x, dict) for x in data):
            raise ProviderError("Estadísticas incompletas o inválidas.")
        self.store.cache_set(key, data)
        return data


def sync(store, *, audit=False, progress=None, api_factory=API):
    api = api_factory(store)
    report = {"seasons": [], "games": 0, "player_rows": 0, "team_boxes": 0, "errors": []}
    announce = progress or (lambda _: None)
    try:
        if audit:
            status = api.get("/status")
            report["account"] = status
        seasons = sorted([int(s) for s in api.get("/seasons", ttl=86400)], reverse=True)
        # No solicitar temporadas futuras que el proveedor solo anunció.
        today = pd.Timestamp.now(tz="America/New_York")
        current = today.year - (today.month < 7)
        selected = [s for s in seasons if s <= current][: integer("NBA_HISTORY_SEASONS", 3, 1, 8)]
        if not selected:
            raise ProviderError("La cuenta no devuelve temporadas utilizables.")
        teams = api.get("/teams", {"league": "standard"}, ttl=86400)
        store.upsert(
            "teams",
            [
                dict(id=str(t["id"]), name=t.get("name", ""), code=t.get("code", ""))
                for t in teams
                if t.get("nbaFranchise") and not t.get("allStar")
            ],
        )
        for season in selected:
            announce(f"Cargando calendario y resultados de {season}…")
            parsed = schema.games(api.get("/games", {"league": "standard", "season": season}))
            valid_ids = set(store.frame("teams").get("id", pd.Series(dtype=str)).astype(str))
            parsed = [g for g in parsed if g["home"] in valid_ids and g["away"] in valid_ids]
            store.upsert("games", parsed)
            report["games"] += len(parsed)
            report["seasons"].append(season)
        known = {g["id"]: g for g in store.frame("games").to_dict("records")}
        for season in selected:
            announce(f"Cargando registros de jugadores de {season}…")
            try:
                data = api.get("/players/statistics", {"season": season})
                records = schema.players(data, known)
                store.upsert("players", records)
                report["player_rows"] += len(records)
                if not records:
                    report["errors"].append(
                        "No se recibieron registros de jugadores para una temporada solicitada."
                    )
            except QuotaError:
                raise
            except ProviderError as e:
                report["errors"].append(str(e))
        # Las estadísticas oficiales por equipo requieren una consulta por partido.
        # Se reanuda entre ejecuciones. No fabricar totales sumando jugadores incompletos.
        complete = store.state("complete_box_games", [])
        attempts = store.state("box_attempts", {})
        finished = store.frame("games")
        if not finished.empty:
            for game in box_queue(
                finished, complete, attempts, integer("NBA_BOX_GAMES_PER_SYNC", 12, 0, 50)
            ):
                announce("Ampliando el historial oficial de equipos…")
                box = schema.team_box(api.get("/games/statistics", {"id": game["id"]}), game)
                store.upsert("boxes", box)
                report["team_boxes"] += len(box)
                attempts[game["id"]] = time.time()
                store.set_state("box_attempts", attempts)
                if len(box) == 2 and all(all(r[t] is not None for t in schema.STATS) for r in box):
                    complete.append(game["id"])
                    store.set_state("complete_box_games", complete)
        report["updated_at"] = pd.Timestamp.now(tz="UTC").isoformat()
    except (ProviderError, RuntimeError) as e:
        report["errors"].append(str(e))
    finally:
        api.close()
    store.set_state("last_sync", report)
    return report
