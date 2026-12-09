"""API-Ninjas Free: verificación efímera; sin guardar respuestas ni usarlas en entrenamiento."""

from __future__ import annotations

import re
import unicodedata

import httpx
import pandas as pd

from nba_stats import config
from nba_stats.nba_com import catalog
from nba_stats.provider import ProviderError


class NinjasClient:
    def __init__(self, store, transport=None):
        self.store = store
        self.secret = config.ninjas_key()
        try:
            self.client = httpx.Client(
                base_url="https://api.api-ninjas.com",
                headers={"X-Api-Key": self.secret},
                transport=transport,
                timeout=20,
                follow_redirects=False,
            )
        except (ImportError, ValueError):
            raise ProviderError(
                "No se pudo iniciar el cliente de API-Ninjas. Revisa la configuración de conexión.",
                code="NINJAS_CONNECTION",
            ) from None

    def get(self, endpoint, params):
        if (
            endpoint not in {"/v1/basketballgames", "/v1/basketballplayers"}
            or set(params) - {"league", "date", "team"}
            or params.get("league") != "nba"
        ):
            raise ValueError("Consulta de API-Ninjas no autorizada.")
        now = pd.Timestamp.now(tz="UTC")
        self.store.reserve_windows(
            "ninjas",
            [
                (now.strftime("%Y-%m"), config.integer("NBA_NINJAS_MONTHLY_BUDGET", 2800, 1, 2900)),
                (
                    now.strftime("%Y-%m-%dT%H"),
                    config.integer("NBA_NINJAS_HOURLY_BUDGET", 90, 1, 95),
                ),
            ],
        )
        try:
            response = self.client.get(endpoint, params=params)
            if response.status_code in {401, 403}:
                raise ProviderError(
                    "API-Ninjas rechazó la clave o el acceso al recurso.", code="NINJAS_ACCESS"
                )
            if response.status_code == 429:
                raise ProviderError(
                    "API-Ninjas alcanzó su límite. Se detiene la comprobación.", code="NINJAS_QUOTA"
                )
            if response.status_code != 200:
                raise ProviderError(
                    "API-Ninjas no pudo completar esta consulta.", code="NINJAS_RESPONSE"
                )
            data = response.json()
            if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
                raise ProviderError(
                    "API-Ninjas devolvió un formato inesperado.", code="NINJAS_FORMAT"
                )
        except (httpx.HTTPError, ValueError):
            raise ProviderError(
                "API-Ninjas no respondió o devolvió datos inválidos.", code="NINJAS_CONNECTION"
            ) from None
        # Deliberadamente sin cache_set, upsert, exportaciones o almacenamiento de payloads.
        return data

    def close(self):
        self.client.close()


def normalized_name(value):
    text = unicodedata.normalize("NFKD", str(value))
    return re.sub(
        r"[^a-z]", "", "".join(c for c in text if not unicodedata.combining(c)).casefold()
    )


def check(store, *, client_factory=NinjasClient):
    report = dict(
        provider="api_ninjas",
        mode="ephemeral_verification",
        used_for_training=False,
        payloads_saved=False,
        errors=[],
        warnings=[],
    )
    report["attribution"] = "API Ninjas · https://api-ninjas.com/api/nba"
    client = client_factory(store)
    try:
        date = pd.Timestamp.now(tz="America/New_York").date()
        report["date_requested"] = date.isoformat()
        games = client.get("/v1/basketballgames", {"league": "nba", "date": date.isoformat()})
        codes = {t["code"]: t["id"] for t in catalog()}
        local = store.frame("games")
        matched, conflicts, comparable = 0, 0, 0
        observed_team = "BOS"
        for game in games:
            h = (game.get("home_team") or {}).get("abbreviation")
            a = (game.get("away_team") or {}).get("abbreviation")
            if game.get("league") != "nba" or h not in codes or a not in codes:
                continue
            observed_team = h
            try:
                at = pd.Timestamp(game.get("start_time"))
                if at.tzinfo is None or at.tz_convert("America/New_York").date() != date:
                    continue
            except (ValueError, TypeError):
                continue
            if local.empty:
                continue
            # IDs de proveedores diferentes nunca se equiparan. Se contrasta por
            # franquicias oficiales y hora inequívoca, sin crear registros nuevos.
            candidates = local.loc[local.home.eq(codes[h]) & local.away.eq(codes[a])]
            if candidates.empty:
                continue
            dates = pd.to_datetime(candidates.date, utc=True)
            close = candidates.loc[(dates - at).abs().le(pd.Timedelta(minutes=15))]
            if len(close) == 1:
                comparable += 1
                matched += 1
                g = close.iloc[0]
                if g.status == "FINISHED" and game.get("status") == "final":
                    if g.home_points != game.get("home_score") or g.away_points != game.get(
                        "away_score"
                    ):
                        conflicts += 1
        report.update(
            games_returned=len(games),
            calendar_matches=matched,
            comparable_games=comparable,
            final_score_conflicts=conflicts,
        )
        roster = client.get("/v1/basketballplayers", {"league": "nba", "team": observed_team})
        rows = [
            p
            for p in roster
            if p.get("league") == "nba"
            and (p.get("team") or {}).get("abbreviation") == observed_team
            and isinstance(p.get("name"), str)
        ]
        report.update(roster_team=observed_team, roster_players_returned=len(rows))
        players = store.frame("players")
        names = {}
        if not players.empty:
            players["date"] = pd.to_datetime(players.date, utc=True)
            recent = players.sort_values("date").drop_duplicates("player_id", keep="last")
            recent = recent.loc[recent.team_id.eq(codes[observed_team])]
            for p in recent.to_dict("records"):
                names.setdefault(normalized_name(p["player_name"]), set()).add(p["player_id"])
        report["unambiguous_roster_name_matches"] = sum(
            len(names.get(normalized_name(p["name"]), ())) == 1 for p in rows
        )
        report["warnings"].append(
            "Una plantilla no confirma participación, lesiones ni quinteto. Este estado actual no se aplica a partidos históricos."
        )
        if not comparable:
            report["warnings"].append(
                "No hubo cruces locales inequívocos para contrastar el calendario; no equivale a una mejora del modelo."
            )
        if len(games) >= 50 or len(roster) >= 50:
            report["warnings"].append(
                "La respuesta podría estar paginada; no se declara cobertura completa."
            )
    except (KeyError, AttributeError, TypeError, ValueError):
        report["errors"].append("API-Ninjas devolvió campos de calendario o plantilla inesperados.")
    except (ProviderError, RuntimeError) as error:
        report["errors"].append(str(error))
    finally:
        client.close()
    return report
