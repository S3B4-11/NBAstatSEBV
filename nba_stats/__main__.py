from __future__ import annotations

import argparse
import json

import pandas as pd

from nba_stats import config
from nba_stats.engine import load, update
from nba_stats.predict import import_availability
from nba_stats.provider import API, ProviderError
from nba_stats.store import Store


def main(argv=None):
    p = argparse.ArgumentParser(description="NBAstatSEBV: operaciones privadas")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ["setup", "diagnose", "sync", "train", "audit", "coverage"]:
        sub.add_parser(name)
    imp = sub.add_parser("import-availability")
    imp.add_argument("file")
    args = p.parse_args(argv)
    if args.command == "setup":
        config.setup()
        print("Abre .env junto a streamlit_app.py y guarda allí API_SPORTS_KEY. No la publiques.")
        return
    if args.command == "diagnose":
        try:
            config.api_key()
            result = True
        except ValueError:
            result = False
        print(
            json.dumps(
                {"API_SPORTS_KEY_leida": result, "archivo_esperado": str(config.ROOT / ".env")},
                ensure_ascii=False,
            )
        )
        return
    store = Store(config.db_path())
    try:
        if args.command == "coverage":
            print(
                json.dumps(
                    {k: len(store.frame(k)) for k in ["games", "players", "boxes"]},
                    ensure_ascii=False,
                )
            )
            return
        if args.command == "audit":
            api = API(store)
            try:
                status = api.get("/status")
                seasons = sorted(api.get("/seasons"), reverse=True)
                if not seasons:
                    raise ProviderError("La cuenta no devuelve temporadas.")
                games = api.get("/games", {"league": "standard", "season": seasons[0]})
                finished = [g for g in games if (g.get("status") or {}).get("short") == 3]
                result = {
                    **status,
                    "season": seasons[0],
                    "games_returned": len(games),
                    "team_statistics": False,
                    "player_statistics": False,
                }
                if finished:
                    mid = finished[-1]["id"]
                    result["team_statistics"] = bool(api.get("/games/statistics", {"id": mid}))
                    result["player_statistics"] = bool(
                        api.get("/players/statistics", {"game": mid})
                    )
                print(json.dumps(result, ensure_ascii=False))
            finally:
                api.close()
            return
        if args.command == "import-availability":
            n = import_availability(
                store, pd.read_csv(args.file, dtype={"game_id": str, "player_id": str})
            )
            print(f"Snapshots previos importados: {n}")
            return
        if args.command == "sync":
            report = update(store, progress=print)
            print(json.dumps(report, ensure_ascii=False, indent=2))
        bundle, status = load(store, allow_sync=False)
        if bundle is None:
            print(
                "No se pudo entrenar: faltan resultados completos suficientes. La descarga se conserva."
            )
            raise SystemExit(2)
        print("Modelo guardado. Abre ABRIR_APP.bat y revisa Evaluación.")
    except (ValueError, ProviderError, RuntimeError):
        print(
            "Operación incompleta. Revisa la clave privada, acceso NBA, filtros y cuota en tu panel. No compartas credenciales."
        )
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
