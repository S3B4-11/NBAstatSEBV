from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time

import joblib

from nba_stats import config
from nba_stats.model import train
from nba_stats.provider import ProviderError, sync


def verify_source(store):
    selected = config.source()
    if selected == "nba_com":
        from nba_stats.nba_com import bind

        bind(store)
    else:
        games = store.frame("games")
        if store.state("data_source") == "nba_com" or (
            not games.empty and "source" in games and games.source.eq("nba_com").any()
        ):
            raise ProviderError(
                "Esta base usa NBA.com. Para API-SPORTS configura NBA_DB=data/nba.sqlite."
            )
        store.set_state("data_source", "api_sports")


def fingerprint(store):
    digest = hashlib.sha256(b"pipeline_v2_result_availability")
    for kind in ["games", "players", "boxes"]:
        digest.update(store.frame(kind).to_json(orient="records").encode())
    return digest.hexdigest()


def update(store, progress=None):
    verify_source(store)
    if config.source() == "nba_com":
        from nba_stats.nba_com import sync as nba_sync

        report = nba_sync(store, progress=progress)
    else:
        report = sync(store, progress=progress)
    store.set_state("content_version", fingerprint(store))
    return report


def load(store, progress=None, refresh=False, allow_sync=True):
    status = store.state("last_sync")
    try:
        verify_source(store)
    except ProviderError as error:
        return None, {"errors": [str(error)]}
    if (config.auto_sync() and allow_sync) or refresh:
        try:
            if config.source() == "api_sports":
                config.api_key()
            if refresh or store.claim("cloud_refresh", 12 * 3600):
                status = update(store, progress)
                if status.get("errors") and not any(
                    status.get(k, 0) for k in ["games", "player_rows", "team_boxes"]
                ):
                    store.set_state("cloud_refresh", time.time() + 3600)
        except (ValueError, RuntimeError):
            status = {
                "errors": [
                    "No se pudo sincronizar la fuente seleccionada. Revisa el diagnóstico privado de conexión y configuración."
                ]
            }
    path = config.ROOT / "artifacts" / "model.joblib"
    version = fingerprint(store)
    if path.exists():
        try:
            saved = joblib.load(path)
            if saved["fingerprint"] == version:
                return saved["bundle"], status
        except Exception:
            pass  # Un artefacto antiguo se reconstruye con la base; no se aceptan subidas de modelos.
    try:
        bundle = train(store)
    except ValueError as e:
        return None, {**(status or {}), "errors": (status or {}).get("errors", []) + [str(e)]}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, suffix=".joblib")
    os.close(fd)
    try:
        joblib.dump({"fingerprint": version, "bundle": bundle}, temp)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    report = config.ROOT / "reports" / "local" / "evaluation.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps(bundle.report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    return bundle, status
