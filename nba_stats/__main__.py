from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from nba_stats import __version__, config
from nba_stats.engine import load, update
from nba_stats.predict import import_availability
from nba_stats.provider import ProviderError, audit_access
from nba_stats.store import Store


def main(argv=None):
    p = argparse.ArgumentParser(description="NBAstatSEBV: operaciones privadas")
    sub = p.add_subparsers(dest="command", required=True)
    for name in [
        "setup",
        "diagnose",
        "sync",
        "train",
        "audit",
        "audit-nba-com",
        "audit-ninjas",
        "coverage",
        "check-install",
    ]:
        sub.add_parser(name)
    imp = sub.add_parser("import-availability")
    imp.add_argument("file")
    args = p.parse_args(argv)
    if args.command == "check-install":
        if Path.cwd().resolve() != config.ROOT.resolve():
            print(
                "El entorno Python apunta a otra carpeta del proyecto. Ejecuta CONFIGURAR_WINDOWS.bat desde esta carpeta antes de actualizar."
            )
            raise SystemExit(2)
        print(f"NBAstatSEBV {__version__} | Fuente: {config.source()} | Carpeta: {config.ROOT}")
        return
    if args.command == "setup":
        config.setup()
        print(
            "NBA.com no necesita clave. En tu .env privado puedes añadir NINJAS_API_KEY para la verificación opcional. No publiques claves."
        )
        return
    if args.command == "diagnose":
        flags = {}
        for key in ["API_SPORTS_KEY", "NINJAS_API_KEY"]:
            try:
                config.private_key(key)
                flags[key + "_leida"] = True
            except ValueError:
                flags[key + "_leida"] = False
        print(
            json.dumps(
                {
                    "version": __version__,
                    **flags,
                    "NBA_SOURCE": config.source(),
                    "archivo_esperado": str(config.ROOT / ".env"),
                    "carpeta_codigo": str(config.ROOT),
                },
                ensure_ascii=False,
            )
        )
        return
    sync_report = None
    try:
        store = Store(config.db_path("nba_com" if args.command == "audit-nba-com" else None))
        if args.command == "coverage":
            print(
                json.dumps(
                    {k: len(store.frame(k)) for k in ["games", "players", "boxes"]},
                    ensure_ascii=False,
                )
            )
            return
        if args.command in {"audit", "audit-nba-com", "audit-ninjas"}:
            if args.command == "audit-ninjas":
                from nba_stats.ninjas import check

                result = check(store)
            elif args.command == "audit-nba-com" or config.source() == "nba_com":
                from nba_stats.nba_com import audit_access as nba_audit

                result = nba_audit(store)
            else:
                result = audit_access(store)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if result["errors"]:
                raise SystemExit(2)
            return
        if args.command == "import-availability":
            n = import_availability(
                store, pd.read_csv(args.file, dtype={"game_id": str, "player_id": str})
            )
            print(f"Snapshots previos importados: {n}")
            return
        if args.command == "sync":
            report = update(store, progress=print)
            sync_report = report
            print(json.dumps(report, ensure_ascii=False, indent=2))
        print(
            "Preparando modelos y evaluación con el historial local. Puede tardar varios minutos; este paso no consulta APIs."
        )
        bundle, status = load(store, allow_sync=False)
        if bundle is None:
            print("No se pudo entrenar. Se conserva la descarga; consulta el diagnóstico:")
            print(json.dumps(status, ensure_ascii=False, indent=2))
            raise SystemExit(2)
        if sync_report and sync_report.get("errors"):
            print(
                "Modelo local guardado, pero la actualización quedó incompleta. Revisa los errores anteriores; se conservan los datos recibidos."
            )
            raise SystemExit(2)
        if len(bundle.models) < 17:
            print(
                f"Modelo parcial guardado: {len(bundle.models)}/17 objetivos de estadísticas disponibles. Revisa cobertura en Evaluación; guardar un modelo no confirma proyecciones individuales completas."
            )
            raise SystemExit(2)
        print(
            "Modelo guardado con 17/17 objetivos de estadísticas. Abre ABRIR_APP.bat y revisa Evaluación."
        )
    except ImportError:
        print(
            "Faltan dependencias. Ejecuta CONFIGURAR_WINDOWS.bat para instalar nba_api en el entorno del proyecto."
        )
        raise SystemExit(2) from None
    except ProviderError as error:
        print(f"Operación incompleta: {error}")
        raise SystemExit(2) from None
    except (ValueError, RuntimeError):
        print(
            "Operación incompleta. Revisa NBA_SOURCE, la instalación y la conexión. Para audit-ninjas configura NINJAS_API_KEY en el .env privado. No compartas credenciales."
        )
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
