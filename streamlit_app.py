from __future__ import annotations

import json
import os
from html import escape

import numpy as np
import pandas as pd
import streamlit as st

from nba_stats import config
from nba_stats.engine import load
from nba_stats.predict import forecast
from nba_stats.schema import STATS
from nba_stats.store import Store

st.set_page_config(page_title="NBAstatSEBV · Equipos y jugadores", layout="wide", page_icon="🏀")
st.markdown(
    """<style>
.block-container{max-width:1280px;padding-top:2.8rem}h1{font-weight:800;letter-spacing:-1.6px}
[data-testid="stMetric"]{background:#182338;border:1px solid #2B3B52;border-radius:14px;padding:16px}
.kicker{color:#FFAB57;letter-spacing:3px;font-size:12px;font-weight:700}.muted{color:#A8B5C9;font-size:17px}
.match{padding:20px;border-radius:16px;border:1px solid #2B3B52;background:#182338;font-size:24px;font-weight:750;margin:15px 0}
.tag{display:inline-block;border:1px solid #FFAB57;color:#FFAB57;border-radius:12px;padding:8px;margin-right:12px}
</style>""",
    unsafe_allow_html=True,
)
try:
    for name in [
        "NBA_SOURCE",
        "NBA_DB",
        "NBA_AUTO_SYNC",
        "NBA_HISTORY_SEASONS",
        "NBA_REQUEST_TIMEOUT",
        "API_SPORTS_KEY",
        "NINJAS_API_KEY",
        "NBA_DAILY_BUDGET",
        "NBA_BOX_GAMES_PER_SYNC",
    ]:
        if name in st.secrets:
            os.environ[name] = str(st.secrets[name])
except FileNotFoundError:
    pass


@st.cache_resource(ttl=3600, show_spinner="Preparando historial y modelos de equipos y jugadores…")
def project(path, version):
    store = Store(path)
    bundle, status = load(store)
    return store, bundle, status


store = Store(config.db_path())
try:
    store, bundle, status = project(str(store.path), store.state("content_version", "empty"))
except Exception:
    st.error(
        "No se pudo preparar el proyecto. Revisa la instalación y los registros privados del servidor; no compartas secretos."
    )
    st.stop()
games = store.frame("games")
players = store.frame("players")
if not games.empty:
    games["date"] = pd.to_datetime(games.date, utc=True)
    games = games.sort_values("date")
team_names = {r["id"]: r["name"] for r in store.frame("teams").to_dict("records")}
for g in games.to_dict("records"):
    team_names[g["home"]] = g["home_name"]
    team_names[g["away"]] = g["away_name"]

with st.sidebar:
    st.markdown("### NBA / statSEBV")
    st.caption("Equipos y jugadores · estimaciones verificables")
    st.divider()
    st.metric(
        "Partidos terminados", int(games.status.eq("FINISHED").sum()) if not games.empty else 0
    )
    st.metric("Actuaciones de jugadores", int(players.played.sum()) if not players.empty else 0)
    st.caption("Incluye prórrogas. Horarios en Chile.")
    st.caption(
        "Fuente: NBA.com · nba_api"
        if config.source() == "nba_com"
        else "Fuente: API-SPORTS · histórico según plan"
    )
    st.divider()
    st.caption(
        "Actualización privada del servidor activada."
        if config.auto_sync()
        else "Actualización automática desactivada. Usa ACTUALIZAR_DATOS.bat o activa NBA_AUTO_SYNC en Secrets."
    )
    st.caption("No se consulta la API por jugador ni por visitante. Los datos se leen de SQLite.")

st.markdown('<div class="kicker">NBA · PREDICTIVE ANALYTICS</div>', unsafe_allow_html=True)
st.title("El partido. El equipo. El jugador.")
st.markdown(
    '<div class="muted">Forma reciente, descanso y rival. Cada proyección incluye su error histórico y sus límites.</div>',
    unsafe_allow_html=True,
)
if status and status.get("errors"):
    st.warning(
        "La carga está incompleta. Se conservan los datos recibidos. Consulta el diagnóstico de la fuente seleccionada."
    )
if status and status.get("warnings"):
    st.warning("Hay temporadas o recursos sin cobertura. Consulta el diagnóstico de la descarga.")
if status and (status.get("errors") or status.get("warnings")):
    with st.expander("Diagnóstico de la descarga (sin credenciales)"):
        for message in [*status.get("errors", []), *status.get("warnings", [])]:
            st.text(message)
if games.empty:
    st.info(
        "Carga partidos reales con nba_api (NBA.com, sin clave). La aplicación necesita historial verificable para entrenar."
    )
    st.markdown(
        "**En tu computador:** ejecuta `CONFIGURAR_WINDOWS.bat`, después `COMPROBAR_NBA_GRATIS.bat` y `ACTUALIZAR_DATOS.bat`. API-Ninjas es una verificación opcional con clave privada."
    )
    st.markdown(
        "**En Streamlit Cloud:** Settings → Secrets. Configura la clave privada y activa la descarga:"
    )
    st.code(
        'NBA_SOURCE = "nba_com"\nNBA_DB = "data/nba_com.sqlite"\nNBA_AUTO_SYNC = false',
        language="toml",
    )
    st.caption(
        "NBA.com puede limitar o rechazar conexiones de nube. Comprueba el acceso antes de activar sincronización en Cloud. Las claves van en .env o Secrets privados."
    )
    st.stop()

upcoming, player_tab, evaluation, method = st.tabs(
    ["Próximos partidos", "Jugadores", "Evaluación", "Datos y método"]
)
future = games.loc[games.status.eq("SCHEDULED") & games.date.gt(pd.Timestamp.now(tz="UTC"))]


def choose(scope):
    if future.empty:
        st.info(
            "No hay próximos partidos cargados. Actualiza el calendario; no se inventan cruces."
        )
        return None
    options = {str(g["id"]): g for g in future.to_dict("records")}
    mid = st.selectbox(
        "Partido",
        list(options),
        format_func=lambda mid: (
            f"{options[mid]['date'].tz_convert('America/Santiago'):%d/%m %H:%M} · {options[mid]['home_name']} — {options[mid]['away_name']}"
        ),
        key=scope + "_game",
    )
    return options[mid]


def match_title(g):
    home, away = escape(g["home_name"]), escape(g["away_name"])
    st.markdown(
        f'<div class="match"><span class="tag">{home[:3].upper()}</span>{home} <span style="color:#8D9DB5">vs</span> {away}</div>',
        unsafe_allow_html=True,
    )
    st.caption(
        f"{g['date'].tz_convert('America/Santiago'):%d/%m/%Y %H:%M} (Chile) · partido completo, incluidas prórrogas"
    )


def predict(g, **kwargs):
    if bundle is None:
        st.info(
            "Falta historial completo para entrenar y probar. El progreso de descarga está guardado."
        )
        return None
    try:
        return forecast(store, bundle, g, **kwargs)
    except ValueError as e:
        st.info(str(e))
        return None


with upcoming:
    g = choose("teams")
    if g:
        match_title(g)
        r = predict(g)
        if r:
            a, b = st.columns(2)
            a.metric("Gana local", f"{r['winner']['home']:.1%}")
            b.metric("Gana visitante", f"{r['winner']['away']:.1%}")
            st.caption(
                "Probabilidades estimadas, no porcentaje de acierto global. Ganador y puntos tienen modelos diferentes."
            )
            rows = []
            for t, item in r["teams"].items():
                rows.append(
                    {
                        "Estadística": STATS[t],
                        "Local": round(item["home"]["mean"], 2),
                        "Visitante": round(item["away"]["mean"], 2),
                        "Total": round(item["home"]["mean"] + item["away"]["mean"], 2),
                    }
                )
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption(
                "Las estadísticas oficiales de equipos se habilitan por separado al reunir historial suficiente. No se rellenan sumando registros incompletos de jugadores."
            )
            model = bundle.models.get("teams:points")
            if model is not None and "points" in r["teams"]:
                total = sum(r["teams"]["points"][s]["mean"] for s in ["home", "away"])
                line = st.number_input(
                    "Línea de puntos totales",
                    min_value=0.0,
                    max_value=500.0,
                    value=220.5,
                    step=0.5,
                    key="total_line",
                )
                residual = model.total_residuals
                if residual is not None:
                    prob = (np.sum(np.maximum(0, total + residual) > line) + 1) / (
                        len(residual) + 2
                    )
                    radius = np.quantile(np.abs(residual), 0.8, method="higher")
                    c, d = st.columns(2)
                    c.metric("Más de la línea", f"{prob:.1%}")
                    d.metric(
                        "Intervalo total ≈80 %",
                        f"{max(0, np.floor(total - radius)):.0f}–{np.ceil(total + radius):.0f}",
                    )
            for warning in r["warnings"]:
                st.warning(warning)
            st.download_button(
                "Descargar pronóstico",
                json.dumps(r, ensure_ascii=False, indent=2),
                file_name="nba_equipo.json",
                mime="application/json",
                key="download_teams",
            )

with player_tab:
    g = choose("players")
    if g:
        match_title(g)
        r = predict(g)
        if r:
            roster = r["players"]
            if not roster:
                st.info(
                    "Todavía no hay jugadores con cinco actuaciones recientes en estos equipos. Actualiza los registros de jugadores."
                )
            else:
                options = {p["player_id"]: p for p in roster}
                pid = st.selectbox(
                    "Jugador",
                    list(options),
                    format_func=lambda pid: (
                        f"{options[pid]['player_name']} · {team_names.get(options[pid]['team_id'], '')} · {options[pid]['status']}"
                    ),
                    key="player_select",
                )
                line_target = st.selectbox(
                    "Estadística de la línea",
                    list(STATS),
                    format_func=STATS.get,
                    key="player_line_stat",
                )
                defaults = {
                    "points": 20.5,
                    "rebounds": 5.5,
                    "assists": 4.5,
                    "threes": 1.5,
                    "steals": 0.5,
                    "blocks": 0.5,
                    "turnovers": 1.5,
                    "fouls": 2.5,
                }
                line = st.number_input(
                    "Línea de puntos del jugador"
                    if line_target == "points"
                    else "Línea de " + STATS[line_target].lower() + " del jugador",
                    min_value=0.0,
                    max_value=100.0,
                    value=defaults[line_target],
                    step=0.5,
                    key="player_line_" + line_target,
                )
                r = predict(g, player_id=pid, line=line, line_target=line_target)
                if r:
                    person = r["player"]
                    st.subheader(person["player_name"])
                    st.caption(
                        "Último equipo observado; participación y quinteto no confirmados. Solo registros anteriores al partido."
                    )
                    if person.get("unavailable"):
                        st.warning(person["unavailable"])
                    else:
                        out = []
                        for t, v in person["estimates"].items():
                            report = bundle.report["targets"].get("players:" + t, {})
                            own = report.get("by_player", {}).get(pid, {})
                            out.append(
                                {
                                    "Estadística": STATS.get(t, "Minutos"),
                                    "Estimación": round(v["mean"], 2),
                                    "Intervalo ≈80 %": f"{v['low']:.0f}–{v['high']:.0f}",
                                    "Error histórico de este jugador": round(own["mae"], 2)
                                    if own.get("n", 0) >= 10
                                    else "Poca muestra",
                                    "Actuaciones en prueba": own.get("n", 0),
                                }
                            )
                        st.dataframe(pd.DataFrame(out), hide_index=True, width="stretch")
                        if person.get("pra_mean") is not None:
                            st.metric(
                                "Puntos + rebotes + asistencias (PRA)", f"{person['pra_mean']:.1f}"
                            )
                        if "line" in person:
                            st.metric(
                                "Más de la línea · " + STATS[line_target],
                                f"{person['line']['over']:.1%}",
                            )
                        st.caption(
                            "Las probabilidades de superar líneas usan errores de validación. Los intervalos son aproximados y se miden contra partidos reales en Evaluación."
                        )
                    for warning in r["warnings"]:
                        st.warning(warning)
                    st.download_button(
                        "Descargar proyección del jugador",
                        json.dumps(r, ensure_ascii=False, indent=2),
                        file_name="nba_jugador.json",
                        mime="application/json",
                        key="download_player",
                    )
            st.link_button(
                "Consultar informe oficial de lesiones", "https://www.nba.com/players/injury-report"
            )
            st.caption(
                "No hay un historial de lesiones integrado y validado. Se admite importar snapshots privados previos; las plantillas actuales no confirman participación ni se aplican a partidos pasados."
            )

with evaluation:
    if bundle is None:
        st.info(
            "Aún no hay evaluación real: falta historial para los cortes de entrenamiento, validación y prueba."
        )
    else:
        report = bundle.report
        st.subheader("Lo estimado frente a lo ocurrido")
        st.caption(
            f"Validación desde {report['validation_start'][:10]} · prueba desde {report['test_start'][:10]} · cortes UTC"
        )
        w = report["winner"]
        a, b, c = st.columns(3)
        a.metric("Acierto del ganador en prueba", f"{w['accuracy']:.1%}")
        b.metric("Aciertos / partidos", f"{w['correct']} / {w['n']}")
        c.metric("Log loss", f"{w['log_loss']:.3f}")
        st.caption(
            f"Referencia Elo: {w['baseline_accuracy']:.1%}. Estas métricas no se atribuyen a jugadores ni a estadísticas distintas."
        )
        entries = []
        for key, item in report["targets"].items():
            if item["active"]:
                scope, t = key.split(":")
                entries.append(
                    {
                        "Objetivo": ("Jugador · " if scope == "players" else "Equipo · ")
                        + STATS.get(t, "Minutos"),
                        "Modelo": item["selected"],
                        "MAE": round(item["test"]["mae"], 3),
                        "MAE referencia": round(item["baseline"]["mae"], 3),
                        "Cobertura ≈80 %": f"{item['test']['coverage80']:.1%}",
                        "Filas de prueba": item["test"]["n"],
                        "Partidos de prueba": item["test_games"],
                    }
                )
        st.dataframe(pd.DataFrame(entries), hide_index=True, width="stretch")
        st.info(
            "MAE es error medio en unidades, no porcentaje de acierto. La cobertura cuenta resultados reales dentro de un intervalo, no aciertos exactos. Una cobertura alta con rangos amplios no demuestra precisión."
        )
        choices = {"winner": "Ganador"}
        choices.update(
            {
                k: ("Jugador · " if k.startswith("players:") else "Equipo · ")
                + STATS.get(k.split(":")[1], "Minutos")
                for k, v in report["targets"].items()
                if v["active"]
            }
        )
        target = st.selectbox(
            "Comprobar partido por partido",
            list(choices),
            format_func=choices.get,
            key="backtest_target",
        )
        backtest = store.frame("backtest:" + target)
        if not backtest.empty:
            backtest = backtest.loc[backtest.model_id.eq(report["model_id"])]
            if target.startswith("players:") and not backtest.empty:
                names = (
                    backtest[["player_id", "player_name"]]
                    .drop_duplicates()
                    .set_index("player_id")
                    .player_name.to_dict()
                )
                selected = st.selectbox(
                    "Filtrar jugador",
                    ["Todos", *names],
                    format_func=lambda p: names.get(p, p),
                    key="backtest_player",
                )
                if selected != "Todos":
                    backtest = backtest.loc[backtest.player_id.eq(selected)]
            st.dataframe(
                backtest.drop(columns=["model_id"], errors="ignore"),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Descargar comparación CSV",
                backtest.to_csv(index=False),
                file_name="nba_evaluacion.csv",
                mime="text/csv",
                key="download_backtest",
            )
        st.download_button(
            "Descargar informe de evaluación",
            json.dumps(report, ensure_ascii=False, indent=2),
            file_name="nba_evaluacion.json",
            mime="application/json",
            key="download_evaluation",
        )
        st.caption(report["player_scope"])

with method:
    st.subheader("De dónde sale cada estimación")
    st.write(
        "NBA.com mediante nba_api aporta calendario y registros por partido de equipos y jugadores. SQLite conserva el progreso y la caché de esta fuente. API-Ninjas Free se usa solo en una comprobación privada y efímera: sus respuestas no se almacenan ni entrenan el modelo. Dos proveedores no demuestran mayor acierto."
    )
    st.write(
        "Se comparan medias móviles, regresión Ridge y gradient boosting por estadística, con selección por MAE de validación. El ganador compara Elo y regresión logística por log loss. Se mantienen juntos los partidos del mismo día y nunca se usan sus resultados para pronosticarlos."
    )
    st.write(
        "Las proyecciones de jugadores están condicionadas a participar: no se ha entrenado un modelo de DNP, quinteto o lesión. Importar una baja previa permite ocultar la proyección de ese jugador; no modifica arbitrariamente las probabilidades del equipo."
    )
    st.write(
        "El cupo gratuito anunciado es 100 consultas diarias y 10 por minuto; la aplicación deja margen con 85. El consumo real se comparte entre tus instalaciones. Reiniciar un servidor que pierde su disco puede volver a consumir consultas."
    )
    st.caption(
        "Historial retrospectivo, no seguimiento prospectivo ni garantía de rentabilidad. Datos/licencias independientes del código. Proyecto sin afiliación con la NBA."
    )
    st.link_button("Cliente nba_api", "https://github.com/swar/nba_api")
    st.link_button("API-Ninjas · calendario y plantillas", "https://api-ninjas.com/api/nba")
    pending = [
        k for k, v in (bundle.report["targets"] if bundle else {}).items() if not v["active"]
    ]
    if pending:
        st.caption("Pendientes de historial suficiente: " + ", ".join(pending))
