"""API-NBA v2: cuota compartida local, caché y errores sin secretos."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import deque

import httpx
import pandas as pd

from nba_stats import schema
from nba_stats.config import api_key, integer


class ProviderError(RuntimeError):
    def __init__(self, message, *, code="PROVIDER_ERROR", suggested_seasons=()):
        super().__init__(message)
        self.code = code
        self.suggested_seasons = tuple(suggested_seasons)

    def __str__(self):
        text = super().__str__()
        return text if self.code == "PROVIDER_ERROR" else f"[{self.code}] {text}"


class QuotaError(ProviderError):
    pass


def response_error(errors, endpoint, params, secret):
    """Traducir categorías conocidas, sin imprimir cuerpos ni valores del proveedor."""
    # Redactar antes de inspeccionar: incluso una clave reflejada que parezca un año
    # no puede convertirse en parte del diagnóstico ni en una temporada de reintento.
    raw = json.dumps(errors, ensure_ascii=False).replace(secret, "[REDACTED]").lower()
    names = set(errors) if isinstance(errors, dict) else set()
    fields = sorted(names.intersection({"season", "league", "id", "game", "team", "date"}))
    season = params.get("season")
    context = endpoint
    if isinstance(season, int) and 2000 <= season <= 2100:
        context += f" (temporada {season})"
    context += ": "
    if any(
        s in raw for s in ("too many requests", "request limit", "requests limit", "rate limit")
    ):
        return QuotaError(context + "cuota o límite de consultas alcanzado.", code="QUOTA")
    if names.intersection({"token", "key", "api_key", "api-key"}) or any(
        s in raw for s in ("invalid api key", "invalid api-key", "missing api key")
    ):
        return ProviderError(context + "credencial rechazada por API-NBA.", code="AUTH")
    if (
        season is not None
        and "season" in raw
        and any(
            s in raw
            for s in (
                "free plan",
                "subscription",
                "not have access",
                "no access",
                "not allowed",
                "not available",
                "not covered",
                "not authorized",
            )
        )
    ):
        suggested = set()
        for start, end in re.findall(r"\bfrom\s+(20\d{2})\s+to\s+(20\d{2})\b", raw):
            if 0 <= int(end) - int(start) <= 25:
                suggested.update(range(int(start), int(end) + 1))
        # Solo la intersección con /seasons será utilizable. No adivinar años.
        suffix = ""
        if suggested:
            suffix = " El proveedor sugiere: " + ", ".join(map(str, sorted(suggested))) + "."
        return ProviderError(
            context + "el proveedor restringe el acceso a esta temporada." + suffix,
            code="SEASON_ACCESS",
            suggested_seasons=sorted(suggested, reverse=True),
        )
    if fields or "parameter" in raw or "filter" in raw:
        detail = " (" + ", ".join(fields) + ")" if fields else ""
        return ProviderError(
            context + "filtros rechazados" + detail + ". Comprueba esta consulta en Live Tester.",
            code="FILTER_REJECTED",
        )
    return ProviderError(
        context + "respuesta rechazada. Revisa el recurso en el Live Tester de NBA.",
        code="API_RESPONSE",
    )


def read_game_seasons(api, report, *, progress=None, stop_after=None):
    """Probar temporadas acotadas; solo un rechazo explícito de temporada permite continuar."""
    announce = progress or (lambda _: None)
    seasons = sorted({int(s) for s in api.get("/seasons", ttl=86400)}, reverse=True)
    today = pd.Timestamp.now(tz="America/New_York")
    current = today.year - (today.month < 7)
    available = [s for s in seasons if 2000 <= s <= current]
    count = integer("NBA_HISTORY_SEASONS", 3, 1, 8)
    queue = deque(available[:count])
    report["requested_seasons"] = list(queue)
    if not queue:
        raise ProviderError("La cuenta no devuelve temporadas utilizables.")
    attempted = set()
    loaded = 0
    # Hasta tres consultas adicionales SOLO si el propio proveedor sugiere años.
    while queue and len(attempted) < count + 3 and loaded < (stop_after or count):
        season = queue.popleft()
        if season in attempted:
            continue
        attempted.add(season)
        announce(f"Cargando calendario y resultados de {season}…")
        try:
            data = api.get("/games", {"league": "standard", "season": season})
        except QuotaError:
            raise
        except ProviderError as error:
            if error.code != "SEASON_ACCESS":
                raise
            report["skipped_seasons"].append(season)
            report["warnings"].append(str(error))
            suggested = [
                s for s in error.suggested_seasons if s in available and s not in attempted
            ]
            # Priorizar los años sugeridos para no gastar consultas en más años
            # recientes que el mismo aviso podría excluir.
            queue = deque([*suggested, *(s for s in queue if s not in suggested)])
            continue
        if not data:
            report["warnings"].append(f"/games (temporada {season}): sin partidos devueltos.")
            continue
        loaded += 1
        yield season, data
    if not loaded:
        report["errors"].append(
            "No se recibió ningún calendario utilizable. Revisa los avisos de temporadas y el acceso de la cuenta; no compres un plan sin comprobar la cobertura."
        )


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
        if not isinstance(payload, dict):
            raise ProviderError("API-NBA no entregó el formato esperado.")
        if payload.get("errors"):
            error = response_error(payload["errors"], endpoint, params, self.secret)
            if isinstance(error, QuotaError):
                self.store.set_state("quota_blocked", day)
            raise error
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
    report = {
        "seasons": [],
        "skipped_seasons": [],
        "games": 0,
        "player_rows": 0,
        "team_boxes": 0,
        "errors": [],
        "warnings": [],
    }
    announce = progress or (lambda _: None)
    try:
        if audit:
            status = api.get("/status")
            report["account"] = status
        teams = api.get("/teams", {"league": "standard"}, ttl=86400)
        store.upsert(
            "teams",
            [
                dict(id=str(t["id"]), name=t.get("name", ""), code=t.get("code", ""))
                for t in teams
                if t.get("nbaFranchise") and not t.get("allStar")
            ],
        )
        for season, data in read_game_seasons(api, report, progress=announce):
            parsed = schema.games(data)
            valid_ids = set(store.frame("teams").get("id", pd.Series(dtype=str)).astype(str))
            parsed = [g for g in parsed if g["home"] in valid_ids and g["away"] in valid_ids]
            store.upsert("games", parsed)
            report["games"] += len(parsed)
            if parsed:
                report["seasons"].append(season)
            else:
                report["warnings"].append(
                    f"Temporada {season}: la respuesta no contiene partidos NBA utilizables."
                )
        known = {g["id"]: g for g in store.frame("games").to_dict("records")}
        # El filtro season por sí solo fue rechazado en la cuenta real. Usar
        # game, validado por audit, con backfill equilibrado y cuota acotada.
        finished = store.frame("games")
        player_complete = store.state("complete_player_games", [])
        player_attempts = store.state("player_attempts", {})
        if not finished.empty:
            for game in box_queue(
                finished,
                player_complete,
                player_attempts,
                integer("NBA_PLAYER_GAMES_PER_SYNC", 12, 0, 50),
            ):
                announce("Ampliando el historial de jugadores por partido…")
                try:
                    data = api.get("/players/statistics", {"game": game["id"]})
                    records = schema.players(data, known)
                    store.upsert("players", records)
                    report["player_rows"] += len(records)
                    player_attempts[game["id"]] = time.time()
                    store.set_state("player_attempts", player_attempts)
                    played = [r for r in records if r["played"]]
                    complete = bool(played) and all(
                        all(r[t] is not None for t in schema.STATS) for r in played
                    )
                    for tid in [game["home"], game["away"]]:
                        team = [r for r in played if r["team_id"] == tid]
                        complete = (
                            complete and len(team) >= 5 and sum(r["minutes"] for r in team) >= 200
                        )
                    if complete:
                        player_complete.append(game["id"])
                        store.set_state("complete_player_games", player_complete)
                    if not records:
                        report["warnings"].append(
                            "Un partido no devolvió registros de jugadores; no se rellenan con cero."
                        )
                except QuotaError:
                    raise
                except ProviderError as error:
                    report["errors"].append(str(error))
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


def audit_access(store, *, api_factory=API):
    """Diagnóstico compartible, sin credenciales, cuerpos de error ni datos de cuenta."""
    api = api_factory(store)
    report = {"errors": [], "warnings": [], "skipped_seasons": []}
    try:
        report.update(api.get("/status"))
        for season, data in read_game_seasons(api, report, stop_after=1):
            report.update(season=season, games_returned=len(data))
            finished = schema.games(data)
            finished = [g for g in finished if g["status"] == "FINISHED"]
            if not finished:
                report["warnings"].append(
                    "No hay partidos finalizados utilizables para comprobar estadísticas."
                )
                break
            mid = max(finished, key=lambda g: g["date"])["id"]
            # Cada recurso tiene su resultado: un fallo no oculta las demás comprobaciones.
            for name, endpoint, params in [
                ("team_statistics", "/games/statistics", {"id": mid}),
                ("player_statistics", "/players/statistics", {"game": mid}),
            ]:
                try:
                    report[name] = bool(api.get(endpoint, params))
                except QuotaError:
                    raise
                except ProviderError as error:
                    report[name] = False
                    report["errors"].append(str(error))
            break
    except (ProviderError, RuntimeError) as error:
        report["errors"].append(str(error))
    finally:
        api.close()
    return report
