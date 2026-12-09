from pathlib import Path

import joblib
import pandas as pd
from streamlit.testing.v1 import AppTest

from nba_stats import config
from nba_stats.engine import fingerprint
from nba_stats.provider import API
from nba_stats.store import Store


def test_empty_app_no_api_or_fake_accuracy(monkeypatch, tmp_path):
    monkeypatch.setenv("NBA_SOURCE", "api_sports")
    monkeypatch.setenv("NBA_DB", str(tmp_path / "empty.sqlite"))
    monkeypatch.setenv("NBA_AUTO_SYNC", "false")
    monkeypatch.setattr(config, "ROOT", tmp_path)

    def forbidden(*args, **kwargs):
        raise AssertionError("No debe llamar una API sin activación.")

    monkeypatch.setattr(API, "get", forbidden)
    app = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "streamlit_app.py", default_timeout=30
    ).run()
    assert not app.exception
    assert not any("Acierto" in m.label for m in app.metric)
    assert len(app.text_input) == 0


def test_all_tabs_players_downloads_and_reruns(trained, monkeypatch, tmp_path):
    monkeypatch.setenv("NBA_SOURCE", "api_sports")
    source, bundle = trained
    path = tmp_path / "app.sqlite"
    store = Store(path)
    for kind in ["games", "players", "boxes"]:
        store.upsert(kind, source.frame(kind).to_dict("records"))
    for key in [*bundle.models, "winner"]:
        store.replace("backtest:" + key, source.frame("backtest:" + key).to_dict("records"))
    tip = pd.Timestamp(bundle.report["last_result"]) + pd.Timedelta(days=2)
    monkeypatch.setenv("NBA_DB", str(path))
    monkeypatch.setenv("NBA_AUTO_SYNC", "false")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    store.upsert(
        "games",
        [
            dict(
                id="future",
                date=tip.isoformat(),
                home="0",
                away="1",
                home_name="Equipo prueba 0",
                away_name="Equipo prueba 1",
                status="SCHEDULED",
                season=2023,
                stage=2,
            )
        ],
    )
    (tmp_path / "artifacts").mkdir()
    joblib.dump(
        {"fingerprint": fingerprint(store), "bundle": bundle},
        tmp_path / "artifacts" / "model.joblib",
    )
    app = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "streamlit_app.py", default_timeout=45
    ).run()
    assert not app.exception
    assert len(app.tabs) == 4
    assert any(m.label == "Acierto del ganador en prueba" for m in app.metric)
    assert any(x.label == "Comprobar partido por partido" for x in app.selectbox)
    assert any(x.label == "Jugador" for x in app.selectbox)
    downloads = app.get("download_button")
    assert len(downloads) >= 4
    assert len({d.proto.id for d in downloads}) == len(downloads)
    next(s for s in app.selectbox if s.label == "Comprobar partido por partido").select(
        "players:points"
    ).run()
    assert not app.exception
    next(s for s in app.number_input if s.label == "Línea de puntos del jugador").set_value(
        22.5
    ).run()
    assert not app.exception
    next(s for s in app.selectbox if s.label == "Estadística de la línea").select("rebounds").run()
    assert not app.exception
    assert any(s.label == "Línea de rebotes del jugador" for s in app.number_input)
