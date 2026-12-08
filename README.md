# NBAstatSEBV

Predicciones de NBA para **equipos y jugadores**, con Python, SQLite y una interfaz oscura en español. Proyecto independiente de Champions Stats.

## Qué incluye

- Ganador, puntos por equipo y total del partido, incluidas prórrogas.
- Puntos, rebotes, asistencias, triples, robos, tapones, pérdidas y faltas de jugadores; estimación de minutos y media de puntos + rebotes + asistencias (PRA).
- Líneas configurables por estadística de jugador, intervalos aproximados y error histórico del jugador cuando hay suficientes actuaciones de prueba.
- Estadísticas **oficiales** de equipos que se habilitan al reunir cobertura suficiente; no se inventan totales sumando jugadores incompletos.
- Evaluación cronológica, comparación con una referencia y tabla descargable de lo estimado frente a lo ocurrido.
- Actualización privada opcional en Streamlit Cloud, cuota limitada, caché compartida y claves fuera de Git.

**Estado de esta entrega:** integración validada con respuestas controladas y pruebas sintéticas de código. Una comprobación del propietario confirmó acceso Free a partidos y recursos de estadísticas de 2024, pero rechazó la temporada 2026 y sugirió 2022–2024. No hay porcentaje de acierto deportivo verificado. El acceso a históricos no completa la predicción de partidos actuales.

## API gratuita que necesitas

Se utiliza **API-NBA de API-SPORTS**, no SoccersAPI, football-data.org ni API-Basketball. La documentación del proveedor anuncia 100 consultas diarias y 10 por minuto en el plan gratuito, con estadísticas de equipos y jugadores. No contrates un plan de pago para empezar.

**Restricción comprobada:** en la cuenta Free probada, 2026 no está habilitado. Los 1.406 partidos devueltos y las comprobaciones positivas de estadísticas pertenecen a 2024. Que los recursos de un partido respondan no garantiza todos los campos de todos los partidos. `ACTUALIZAR_DATOS.bat` permite descargar el histórico accesible y entrenar/evaluar cuando reúne suficiente muestra; no habilita las próximas jornadas de una temporada excluida.

### Comprobar una alternativa gratuita para partidos actuales

`COMPROBAR_NBA_GRATIS.bat` ejecuta `scripts/comprobar_nba_gratis.py` desde tu Windows. Realiza hasta tres consultas públicas a NBA.com: calendario actual y registros recientes de jugadores y equipos. No lee claves, no usa la cuota de API-SPORTS, no modifica SQLite y no entrena modelos. Si necesitas añadirlo a una instalación anterior, copia ambos archivos nuevos desde el ZIP a las mismas rutas de tu carpeta actual.

El diagnóstico solo declara `ready_for_integration_test: true` si recibe un calendario de la temporada solicitada y filas recientes con las estadísticas necesarias. Un 200 vacío, datos antiguos o campos ausentes no bastan. Un rechazo o un timeout se informa sin reintentos ni cambios de red. Comparte la salida para comprobar la viabilidad desde tu conexión. El acceso puede variar según el equipo o el servidor; no se promete funcionamiento en Streamlit Cloud. Esta alternativa todavía no está integrada como fuente de entrenamiento.

1. Regístrate en <https://dashboard.api-football.com/> y selecciona **NBA**.
2. En **Account → My Access**, copia tu clave privada.
3. Guárdala únicamente en el `.env` local o en los secretos de Streamlit, como se indica abajo.
4. Usa **COMPROBAR_API.bat** para comprobar la cuenta y los recursos reales sin mostrar claves ni datos personales. Que un endpoint exista no garantiza que una temporada tenga todos los campos.

Las claves que configuraste para Champions no corresponden a este proveedor. No las publiques ni las envíes por chat. Consulta [FUENTES.md](docs/FUENTES.md).

## Windows sin Git

1. En GitHub pulsa **Code → Download ZIP** y **Extraer todo**.
2. Entra en la carpeta que contiene `streamlit_app.py` y `pyproject.toml`.
3. Haz doble clic en **CONFIGURAR_WINDOWS.bat**. Se necesita Python 3.11–3.13; se recomienda 3.12. Si solo tienes Python Install Manager, puedes instalarlo con `py install 3.12`.
4. El instalador abre tu archivo privado `.env`. Completa:

```dotenv
API_SPORTS_KEY="PEGA_AQUI_TU_CLAVE_DE_API_SPORTS"
NBA_DB=data/nba.sqlite
NBA_DAILY_BUDGET=85
NBA_HISTORY_SEASONS=3
NBA_BOX_GAMES_PER_SYNC=12
NBA_AUTO_SYNC=false
```

5. Guarda desde **Archivo → Guardar** (en Bloc de notas en español suele ser Ctrl+G). No edites `.env.example` para colocar una clave real.
6. Ejecuta **REVISAR_CLAVE.bat**, luego **COMPROBAR_API.bat** y **ACTUALIZAR_DATOS.bat**. Los dos últimos consultan la API y consumen cuota.
7. Abre **ABRIR_APP.bat** y conserva su ventana abierta.

El enlace `localhost` funciona solo en tu computador. La primera descarga puede tardar varios minutos por las pausas que respetan el plan gratuito. Se conserva el progreso si se agota la cuota.

### Si API-NBA rechaza una consulta

Ejecuta `COMPROBAR_API.bat` con el código actualizado. El diagnóstico imprime el recurso, la temporada y una categoría segura: `AUTH` (credencial), `QUOTA` (cuota), `SEASON_ACCESS` (temporada restringida), `FILTER_REJECTED` (filtros) o `API_RESPONSE` (otro rechazo). No imprime la clave, el cuerpo de error ni datos personales de la cuenta. Puedes compartir esta salida de diagnóstico; no compartas `.env` ni el JSON completo del Live Tester.

`/seasons` es un catálogo: que un año figure allí no demuestra que tu cuenta tenga acceso a sus partidos. La descarga continúa con otras temporadas del lote cuando el proveedor restringe explícitamente una. Si el mensaje sugiere un rango de años, se comprueba contra el catálogo y se permiten hasta tres consultas de calendario adicionales dentro de la cuota. Los fallos de clave, cuota o filtros detienen la consulta para no repetir peticiones incompatibles. Una respuesta vacía sigue siendo ausencia de datos, no un entrenamiento válido.

Descargar temporadas antiguas no habilita el calendario actual ni demuestra acceso a estadísticas de jugadores. `COMPROBAR_API.bat` comprueba por separado los recursos de equipos y jugadores de un partido finalizado accesible. No compres un plan para resolver un rechazo sin confirmar antes el recurso y la temporada en el panel.

Para actualizar una instalación descargada como ZIP sin perder su configuración, descarga y extrae el ZIP nuevo en otra carpeta. Copia `nba_stats/provider.py`, `nba_stats/__main__.py` y `streamlit_app.py` sobre esos mismos archivos de tu instalación actual. Conserva tu `.env`, `data`, `artifacts` y `.venv`. Cierra la app antes de reemplazar los archivos; después ejecuta `COMPROBAR_API.bat`.

## Streamlit Cloud

Despliega este repositorio, rama `main`, archivo `streamlit_app.py`, Python 3.12. En **Settings → Secrets** coloca estas variables de raíz, sin una sección `[secrets]`:

```toml
API_SPORTS_KEY = "PEGA_AQUI_TU_CLAVE_PRIVADA"
NBA_AUTO_SYNC = true
NBA_DAILY_BUDGET = "85"
NBA_HISTORY_SEASONS = "3"
NBA_BOX_GAMES_PER_SYNC = "12"
```

Guarda y usa **Reboot app** una vez. El servidor descarga, entrena y comparte datos/modelos entre visitantes. Revisa nuevas descargas como máximo cada 12 horas de uso y comparte su caché. No hay botones públicos para gastar cuota o acceder a claves.

SQLite y los modelos se guardan en el disco privado del servidor, no en GitHub. Si Cloud pierde su disco se reconstruyen consumiendo cuota; los snapshots históricos privados perdidos no reaparecen. El contador de esta instalación no conoce las llamadas de tu computador ni las realizadas antes de perder el disco. El proveedor controla el cupo real de la cuenta. No se garantiza persistencia ni una tarea automática mientras la app está dormida.

## Qué tarda más con la versión gratuita

Los calendarios/resultados y los registros de jugadores se solicitan por temporada. Las estadísticas oficiales de equipos requieren una llamada por partido; se descargan por lotes y se distribuyen entre entrenamiento, validación y prueba. Por eso puntos y jugadores pueden estar disponibles antes que las estadísticas avanzadas de equipos. Ejecutar varias veces no garantiza superar la cuota y puede desperdiciarla; consulta la cobertura y continúa cuando se renueve.

No se completa una estadística desconocida con cero. Una actuación DNP o sin minutos conocidos no se trata como un partido de cero puntos. Los jugadores se muestran por su último equipo observado, sin afirmar que estén convocados.

## Lesiones y participación

El catálogo de API-NBA revisado no documenta un endpoint de lesiones. No se promete un feed automático inexistente. La app enlaza al informe oficial de la NBA y admite importar **snapshots privados observados antes del partido**, mediante CSV. Ver [DATOS_Y_MODELO.md](docs/DATOS_Y_MODELO.md).

Las proyecciones de jugadores están condicionadas a que participen. Una baja `OUT` previa oculta su proyección; no reduce arbitrariamente las probabilidades del equipo. No hay un modelo entrenado de DNP, lesiones, quinteto o cambios de entrenador. Esas variables necesitan historial previo verificable para probar su aportación.

## Cómo medir el acierto

En **Evaluación** se muestra acierto del ganador, log loss, MAE por estadística, cobertura y referencia. Puedes filtrar el backtest por jugador y descargarlo. El 80 % de un intervalo es un objetivo aproximado de cobertura, no un 80 % de acierto del valor exacto. La probabilidad de superar una línea usa errores de validación, no es un porcentaje de rentabilidad ni una promesa de acierto.

Los modelos se eligen con validación, nunca mirando qué candidato gana en prueba. Se reservan fechas posteriores y se exige muestra suficiente por objetivo. Las métricas de actuaciones de jugadores no representan casos de ausencia y varias filas de un partido no son observaciones independientes. Consulta [el método](docs/DATOS_Y_MODELO.md).

## Terminal, Linux y macOS

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m nba_stats setup
# Edita .env en tu editor privado.
.venv/bin/python -m nba_stats diagnose
.venv/bin/python -m nba_stats audit
.venv/bin/python -m nba_stats sync
.venv/bin/python -m streamlit run streamlit_app.py
```

En Windows usa `.venv\Scripts\python.exe`. **ENTRENAR_MODELO.bat** vuelve a entrenar sin consultar APIs. `python -m nba_stats coverage` muestra filas disponibles. Las pruebas de desarrollo se ejecutan con `python -m pytest -q`; no certifican precisión deportiva.

Código MIT. Las condiciones de los datos y marcas son independientes; el acceso gratuito a una API no concede automáticamente permiso para redistribuir o monetizar su contenido. No hay afiliación con la NBA ni garantías sobre próximos partidos.
