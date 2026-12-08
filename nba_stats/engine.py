from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time

import joblib

from nba_stats import config
from nba_stats.model import train
from nba_stats.provider import sync


def fingerprint(store):
    digest = hashlib.sha256()
    for kind in ["games", "players", "boxes"]:
        digest.update(store.frame(kind).to_json(orient="records").encode())
    return digest.hexdigest()


def update(store, progress=None):
    report = sync(store, progress=progress)
    store.set_state("content_version", fingerprint(store))
    return report


def load(store, progress=None, refresh=False, allow_sync=True):
    status = store.state("last_sync")
    if (config.auto_sync() and allow_sync) or refresh:
        try:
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
                    "No se pudo sincronizar. Revisa API_SPORTS_KEY, el acceso de la cuenta y su cuota."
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
        return None, {"errors": (status or {}).get("errors", []) + [str(e)]}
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
