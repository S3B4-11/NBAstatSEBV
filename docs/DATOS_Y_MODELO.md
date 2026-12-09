# Datos, predicciones y evaluación

## Unidad de análisis

Equipo: dos filas por partido, con puntos y estadísticas oficiales cuando existen. Jugador: una fila por actuación con minutos positivos conocidos. Las etiquetas incluyen prórrogas y excluyen pretemporada y equipos que el proveedor no identifique como franquicias NBA. No se cuentan DNP ni minutos ausentes como actuaciones de cero.

SQLite contiene datos normalizados, caché privada de respuestas, presupuesto diario, cursores de descarga y comparaciones históricas. Nada de ello se incluye en Git. Los identificadores se guardan como cadenas y las fechas en UTC; la interfaz muestra America/Santiago.

NBA.com entrega los registros de equipos por temporada y fase. La alternativa API-SPORTS obtiene box scores en lotes equilibrados entre entrenamiento, validación y prueba. Las respuestas incompletas se conservan, pero no se rellenan con cero. Se evita insistir durante una semana en partidos sin todos los campos. Un objetivo solo se entrena si tiene cobertura en los tres segmentos.

## Variables disponibles antes del partido

- Forma de equipos: estadísticas a favor/en contra y del rival, Elo, localía y descanso desde el último encuentro conocido.
- Forma individual: últimas 5/10 actuaciones, minutos previos, tasas por minuto previas, descanso y contexto del equipo/rival.
- Antes de generar variables de un día UTC se incorporan únicamente resultados con disponibilidad anterior a ese corte. Los resultados del mismo día no entran en sus propias variables. No se utiliza la actuación actual, ni los minutos reales de ese encuentro, para predecirla.
- No se incluyen el identificador del jugador ni el del partido como variables para memorizar resultados.

## Protocolo

60 % de las fechas de partidos terminados para entrenamiento, 20 % validación y 20 % prueba posterior. No se barajan filas. Todos los equipos y jugadores de un partido permanecen en la misma partición. Se admiten resultados anteriores conocidos de validación/prueba para actualizar la forma de la fecha siguiente; los parámetros no se reajustan con la prueba.

Cada estadística compara una referencia móvil, Ridge y gradient boosting, seleccionando por MAE de validación. El entrenamiento pondera recencia con semivida de dos años. El ganador compara Elo con regresión logística, seleccionando por log loss de validación. La imputación, escalado y parámetros solo se ajustan con entrenamiento. No se integra cara a cara por asumir que mejora: necesitaría superar una comparación temporal independiente.

Se necesitan al menos 180 partidos terminados y 60 fechas. Cada objetivo exige además 120 filas de entrenamiento, 40 de validación, 40 de prueba y 40 partidos de entrenamiento completos. Un jugador necesita cinco actuaciones anteriores para entrar en las predicciones evaluadas; los jugadores del próximo cruce se muestran por el último equipo observado y una actuación en los últimos 60 días. Esto no demuestra que estén convocados.

## Métricas e intervalos

MAE en unidades: por ejemplo, 4 puntos de MAE significan una diferencia absoluta media de 4 puntos, no 96 % de acierto. Se muestra la referencia. Las actuaciones del mismo partido están relacionadas y no equivalen a muestras independientes. El error mostrado para un jugador requiere al menos 10 actuaciones en prueba; no certifica precisión futura.

Los intervalos usan el cuantil 80 % del error absoluto de validación y redondeo hacia afuera. La cobertura real y amplitud se miden en prueba. Para el total de puntos, el residuo de validación se calcula por partido sobre la suma de ambos equipos, sin sumar intervalos marginales. Son aproximaciones; la dependencia temporal y los cambios de distribución impiden garantizar cobertura.

Las probabilidades de superar una línea se estiman con los residuos firmados de validación, truncando conteos negativos y suavizando con dos pseudoobservaciones. No son frecuencias de repetir un partido real ni una garantía. No se ha evaluado su calibración para todas las líneas arbitrarias elegidas por el usuario. PRA se muestra solo como suma de medias; no se inventa una probabilidad conjunta ni un intervalo sumando extremos.

## Disponibilidad y lesiones

El modelo no incorpora lesiones retrospectivas que no se conocían antes del encuentro. La app admite importar un CSV privado normalizado, sin subirlo a GitHub:

```csv
game_id,player_id,observed_at,status
IDENTIFICADOR_PARTIDO,IDENTIFICADOR_JUGADOR,2026-12-08T14:00:00Z,OUT
```

Los identificadores deben provenir de la misma API. Estados admitidos: OUT, QUESTIONABLE, DOUBTFUL, PROBABLE, AVAILABLE. La fecha debe contener zona horaria y ser anterior al inicio. La app utiliza el último snapshot de las 48 horas anteriores. No añadas estados retrospectivos como si hubieran sido observados en el pasado.

```bash
python -m nba_stats import-availability ruta/privada/availability.csv
```

Una baja OUT oculta la proyección del jugador. No se redistribuyen sus minutos automáticamente ni se ajusta al equipo con un porcentaje inventado. Las estadísticas individuales y sus probabilidades están condicionadas a que juegue: no existe aquí un modelo entrenado de participación, DNP, quinteto, traspasos futuros ni lesiones.

## Límites pendientes

Esta versión no anuncia precisión sin datos reales. El código se comprueba con escenarios sintéticos y respuestas controladas, que no son evidencia deportiva. La descarga real de NBA.com fue comprobada en el entorno de desarrollo. Falta comprobar API-Ninjas con la clave privada del propietario, estudiar calibración y confirmar el rendimiento con predicciones guardadas antes de nuevos partidos. El acierto del ganador por sí solo no demuestra rentabilidad de apuestas.

## Integración nba_api y verificación Ninjas

La descarga principal usa `ScheduleLeagueV2`, `LeagueGameLog` (equipos) y `PlayerGameLogs` (jugadores), con temporada explícita y fases Regular Season/Playoffs. Excluye pretemporada y All-Star mediante el identificador oficial de partido; conserva prórrogas. Los partidos con dos registros de equipo incompatibles o marcador contradictorio con el calendario se omiten, sin escoger silenciosamente uno. Solo se enlazan jugadores con partidos finalizados y franquicias del cruce conocidos. DNP o minutos ausentes siguen sin ser actuaciones de cero.

`NBA_SOURCE=nba_com` usa identificadores de NBA.com y una base separada de API-SPORTS. No se unen proveedores por coincidencias de números o nombres. La versión 2 invalida artefactos anteriores y añade una disponibilidad conservadora de resultados para los partidos que cruzan medianoche UTC. El historial solo incorpora resultados con disponibilidad anterior al corte de predicción; los targets de entrenamiento y validación también deben estar disponibles antes del siguiente corte. Los objetivos y métricas se calculan con resultados reales descargados, nunca con los datos sintéticos de las pruebas.

Ninjas Free solo se consulta en una operación privada de diagnóstico con hasta dos peticiones: calendario del día US/Eastern y plantilla de una franquicia. Los cruces se contrastan por códigos oficiales y hora dentro de 15 minutos. Los nombres de jugadores solo se cuentan como coincidencias si identifican exactamente un jugador; ninguna coincidencia cambia un ID o un historial. La plantilla no es una convocatoria ni un informe médico. Las respuestas de Ninjas no se guardan, no se exportan y no alimentan features, entrenamientos o backtests. Solo se persisten contadores operativos propios para limitar solicitudes (por defecto 2.800/mes y 90/hora en esta instalación); no conocen llamadas de otras instalaciones ni del panel.

Añadir una segunda consulta de datos no acredita mayor acierto. Es necesario medir candidatos sobre las mismas fechas y observaciones de prueba. La cobertura y la actualidad pueden mejorar la información disponible, pero no constituyen por sí mismas una mejora estadística demostrada.
