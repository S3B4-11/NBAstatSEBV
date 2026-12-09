# NBAstatSEBV

Predicciones de NBA para **equipos y jugadores**, con Python, SQLite y una interfaz oscura en español.

## Fuentes y estado real

- **NBA.com mediante `nba_api` es ahora la fuente principal.** No necesita cuenta ni clave. Descarga calendario y registros por partido de equipos y jugadores, de la temporada actual y de las dos anteriores por defecto. La disponibilidad depende de NBA.com y de tu conexión; no hay garantía de consultas ilimitadas ni de acceso desde Streamlit Cloud.
- **API-Ninjas es opcional para verificar calendario y una plantilla actuales.** Su plan Free publica 3.000 consultas/mes y 100/hora, y marca almacenamiento/caché como no permitido. Por eso sus respuestas se procesan en memoria: no entran en SQLite, modelos, descargas ni backtests. Solamente se guardan nuestros contadores de solicitudes. No es una fuente de estadísticas individuales por partido.
- **API-SPORTS se conserva como alternativa de históricos**, seleccionable explícitamente. La prueba del propietario confirmó acceso a 2024 y rechazo de 2026, con sugerencia 2022–2024. No se mezcla su base con la de NBA.com ni se equiparan sus identificadores.

La descarga real de NBA.com fue comprobada en desarrollo para 2026–27 y las dos temporadas anteriores, además de las pruebas de código con respuestas controladas. Consulta la evaluación que genera tu instalación: sus porcentajes corresponden a una muestra histórica concreta, no garantizan partidos futuros ni acreditan que sumar proveedores mejore la precisión. API-Ninjas sigue pendiente de comprobar con tu clave privada.

## Qué incluye

- Ganador, puntos de cada equipo y total del partido, incluidas prórrogas.
- Puntos, rebotes, asistencias, triples anotados, robos, tapones, pérdidas y faltas por jugador; minutos y media de puntos + rebotes + asistencias (PRA).
- Líneas configurables, probabilidades estimadas y rangos aproximados. Proyecciones condicionadas a que el jugador participe.
- Evaluación cronológica, MAE por estadística/jugador, cobertura de intervalos, referencia y comparación descargable de predicción frente a resultado.
- Selección de modelos usando validación anterior a la prueba. No se sube el porcentaje ni se elige un modelo mirando la prueba final.
- Importación privada de disponibilidad observada antes del partido. Una plantilla actual no confirma lesiones, participación o quinteto.

## Windows: instalar o actualizar sin Git

**Si aparece el encabezado antiguo «Consulta API-NBA y consume cuota gratuita», estás ejecutando un BAT anterior.** En la versión 0.2.1 o posterior, el actualizador identifica versión, fuente y carpeta antes de descargar. `REVISAR_CLAVE.bat` también muestra la versión y `carpeta_codigo`, sin claves. Un entorno editable que apunte a otra carpeta detiene la actualización y pide volver a ejecutar el instalador.

Si quedaron varias copias mezcladas, usa una instalación limpia: extrae el ZIP más reciente en una carpeta nueva como `NBAstatSEBV_actualizado`, copia **solo tu `.env` privado** desde la instalación anterior, y ejecuta allí `CONFIGURAR_WINDOWS.bat` para crear un entorno nuevo. No copies `.venv`. En ese `.env`, deja `NBA_SOURCE=nba_com` y `NBA_DB=data/nba_com.sqlite`. Conserva la carpeta anterior como respaldo. Todos los BAT deben abrirse desde esta carpeta nueva.

1. Descarga **Code → Download ZIP** y extrae todo. Si actualizas, cierra la app y copia los archivos del ZIP sobre los de tu instalación actual; conserva `.env`, `.venv`, `data`, `artifacts` y `reports/local`. El ZIP no contiene tus claves ni esas carpetas privadas.
2. En la carpeta que contiene `pyproject.toml` y `streamlit_app.py`, ejecuta **CONFIGURAR_WINDOWS.bat**. Instala también `nba_api` dentro de tu entorno existente. Se recomienda Python 3.12 (se admiten 3.11–3.13).
3. Se abre tu archivo privado **`.env`**. Si ya existía, el instalador conserva sus claves y añade las nuevas opciones ausentes. La configuración principal es:

```dotenv
NBA_SOURCE=nba_com
NBA_DB=data/nba_com.sqlite
NBA_HISTORY_SEASONS=3
NBA_AUTO_SYNC=false
NBA_REQUEST_TIMEOUT=20
NINJAS_API_KEY="PEGA_AQUI_TU_CLAVE_OPCIONAL_DE_NINJAS"
```

Puedes dejar `NINJAS_API_KEY` vacío para usar NBA.com. Nunca pongas una clave real en `.env.example`, GitHub, capturas o mensajes. Guarda desde **Archivo → Guardar** (en Bloc de notas en español suele ser Ctrl+G).

4. Ejecuta **REVISAR_CLAVE.bat**: muestra solo nombres, presencia de claves y ruta del archivo privado.
5. Ejecuta **COMPROBAR_NBA_GRATIS.bat**: ahora comprueba el SDK `nba_api`, su calendario y las columnas de los registros recientes. No usa API-SPORTS ni API-Ninjas.
6. Ejecuta **ACTUALIZAR_DATOS.bat** para descargar y entrenar. Conserva el progreso si falla un recurso. Las pausas y la caché evitan repetir descargas innecesarias. Un timeout o rechazo detiene el lote sin cambiar de red ni iniciar bucles de reintentos.
7. Abre **ABRIR_APP.bat** y conserva su ventana abierta. `localhost` funciona solamente en tu computador.
8. Opcional: con tu clave de Ninjas ya guardada, ejecuta **COMPROBAR_NINJAS.bat**. Usa hasta dos consultas privadas y muestra un diagnóstico compartible, sin guardar respuestas ni cambiar modelos. Compara cruces por franquicias oficiales y hora, nunca por IDs de proveedores; informa discrepancias sin sobrescribir resultados.

Una respuesta vacía o sin campos necesarios no se considera cobertura completa. Si una descarga parcial reúne datos suficientes para algún objetivo, los demás permanecen deshabilitados hasta reunir muestra suficiente. **ENTRENAR_MODELO.bat** reentrena sin consultar APIs.

### Bases separadas

NBA.com usa `data/nba_com.sqlite`. Si el `.env` anterior todavía indica `NBA_DB=data/nba.sqlite` y seleccionas `NBA_SOURCE=nba_com`, se abre automáticamente `data/nba_com.sqlite`; la base anterior queda conservada. Si indicas una ruta personalizada que contiene otro proveedor, se rechaza la mezcla. Para volver a los históricos de API-SPORTS:

```dotenv
NBA_SOURCE=api_sports
NBA_DB=data/nba.sqlite
API_SPORTS_KEY="PEGA_AQUI_LA_CLAVE_DE_API_SPORTS"
```

`COMPROBAR_API.bat` comprueba la fuente seleccionada. Los errores de API-SPORTS siguen distinguiendo credencial, cuota, filtros y restricción de temporada.

En la alternativa API-SPORTS, los registros individuales se descargan por partido con `game=ID`, en lotes equilibrados por fechas (`NBA_PLAYER_GAMES_PER_SYNC=12` por defecto). Se eliminó la consulta rechazada que usaba solamente `season`. Esta descarga consume cuota y no habilita temporadas excluidas. Si quedan errores o menos de 17 objetivos de estadísticas, la terminal informa una actualización incompleta o un modelo parcial; guardar un modelo ya no implica anunciar una carga completa.

## Cómo evaluar una mejora real

Revisa **Evaluación** después de descargar y entrenar. Acierto del ganador, log loss y MAE de puntos/rebotes/asistencias se comparan con una referencia en las mismas fechas de prueba. Una probabilidad de superar una línea no es un porcentaje de acierto del valor exacto ni una garantía. Se muestran tamaños de muestra y backtests descargables.

NBA.com no proporciona en estos registros la hora histórica de publicación del box score. Se conserva el inicio exacto cuando está disponible y, para decidir cuándo un resultado puede alimentar variables, se usa conservadoramente el mediodía UTC posterior al día NBA (US/Eastern). Si falta la hora de inicio histórica, se usa el inicio del día NBA como límite inferior, identificado como `day_start`. Las variables y los cortes de entrenamiento/validación respetan la disponibilidad: no se adelanta un resultado por el mero hecho de haber empezado antes de medianoche. Esto puede retrasar la forma reciente y debe revisarse junto con las métricas.

Las plantillas actuales de Ninjas nunca se aplican retrospectivamente a la prueba. No se inventan históricos de lesiones ni se ajustan probabilidades arbitrariamente por una baja. Ver [datos y modelo](docs/DATOS_Y_MODELO.md) y [fuentes](docs/FUENTES.md).

## Streamlit Cloud

Selecciona este repositorio, rama `main`, archivo `streamlit_app.py` y Python 3.12. En **Settings → Secrets**, sin una sección `[secrets]`:

```toml
NBA_SOURCE = "nba_com"
NBA_DB = "data/nba_com.sqlite"
NBA_HISTORY_SEASONS = "3"
NBA_AUTO_SYNC = false
# Opcional: esta clave no activa consultas públicas a Ninjas.
NINJAS_API_KEY = "PEGA_AQUI_TU_CLAVE_PRIVADA"
```

No se promete descarga desde Cloud: NBA.com puede rechazar IP de nube. Comprueba la conexión antes de activar `NBA_AUTO_SYNC = true` allí. Con sincronización activada, el servidor comparte caché y revisa nuevas descargas como máximo cada 12 horas de uso; los visitantes no tienen botones para gastar cuota. API-Ninjas no se consulta automáticamente en la app. Su integración Free se limita al diagnóstico privado y efímero.

El disco de Cloud es privado y efímero; subir código no sube la base de tu computador. Perder el disco exige reconstruir los datos y no recupera los snapshots privados perdidos. No se ha implementado una transferencia automática del histórico local al servidor ni se publican datos crudos en GitHub.

## Terminal

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m nba_stats setup
.venv/bin/python -m nba_stats audit-nba-com
.venv/bin/python -m nba_stats sync
.venv/bin/python -m nba_stats audit-ninjas
.venv/bin/python -m streamlit run streamlit_app.py
```

En Windows usa `.venv\Scripts\python.exe`. `python -m nba_stats coverage` muestra filas disponibles. Las pruebas se ejecutan con `python -m pytest -q` y no certifican precisión deportiva.

Código MIT. Los datos y las marcas tienen condiciones independientes de la licencia del código. No hay afiliación con la NBA ni garantía de resultados futuros.
