# Fuentes revisadas el 08/12/2026

## API-NBA (API-SPORTS): fuente implementada

- Base: `https://v2.nba.api-sports.io`.
- Autenticación por cabecera `x-apisports-key`, nunca por URL.
- Oferta publicada: Free, 100 solicitudes/día, 10/min. Se configura un presupuesto local conservador de 85 y pausas de 6,2 segundos entre solicitudes no cacheadas.
- Recurso `/seasons`: descubre temporadas válidas; `/teams?league=standard`: identifica franquicias y excluye All-Star; `/games?league=standard&season=YYYY`: calendario y resultados.
- `/players/statistics?season=YYYY`: registros individuales por partido. El filtro por temporada está documentado; el programa comprueba filas obtenidas. La completitud real de una cuenta aún necesita una prueba autenticada.
- `/games/statistics?id=GAME_ID`: box score oficial de ambos equipos, con una solicitud por partido. El cliente reanuda los lotes y no deduce totales oficiales de filas incompletas de jugadores.
- `/status`: diagnóstico de suscripción y límite; se omiten nombres/correos y nunca se almacena su respuesta completa.
- Un HTTP 200 puede contener `errors` o un conjunto vacío. Se detecta; vacío no se presenta como cobertura completa.
- El catálogo `/seasons` no confirma permisos de una cuenta. Los rechazos se clasifican sin exponer el cuerpo de respuesta. Solo un rechazo explícito de temporada permite pasar a otra; los años sugeridos por el proveedor se contrastan con el catálogo y se consultan dentro de un presupuesto acotado. Un histórico accesible no garantiza el calendario actual.
- El catálogo revisado no documenta lesiones. No se implementa un endpoint imaginario.

Referencias primarias:

1. <https://www.api-football.com/news/post/how-to-get-started-with-api-nba-the-complete-beginners-guide>
2. <https://api-sports.io/sports/nba>
3. <https://api-sports.io/documentation/nba/v2>
4. <https://www.api-football.com/news/post/2026-2027-nba-season-guide-to-using-data-with-api-sports>

La comprobación autenticada ejecutada por el propietario devolvió suscripción activa con límite 100/día, rechazo explícito de `/games` para 2026 y sugerencia 2022–2024. Para 2024 devolvió 1.406 partidos y respuestas no vacías de estadísticas de equipos y jugadores en un partido probado. Esto no valida todos los campos de toda la temporada ni acceso a datos actuales. La documentación comercial no sustituye esa comprobación. `COMPROBAR_API.bat` permite repetirla sin exponer la clave. No compres más cobertura sin comprobarla.

## Alternativas revisadas, no contratadas

BALLDONTLIE Free permite equipos, jugadores y partidos, pero no Game Player Stats ni Player Injuries. ALL-STAR publica USD9,99/mes para esos recursos. Se descarta como fuente principal gratuita para el alcance completo. No hay cliente de pago ni altas de suscripciones en el programa. <https://docs.balldontlie.io/>

`nba_api` es un cliente sin clave de NBA.com, distinto de API-NBA. Sus autores advierten que los servidores de NBA.com rechazan o no responden a muchas IP de nube. No se usa como dependencia del despliegue ni se prometen descargas desde Streamlit; tampoco se sugieren proxies para eludir controles. <https://github.com/swar/nba_api>

Se añadió un diagnóstico local independiente (`COMPROBAR_NBA_GRATIS.bat`) con solicitudes HTTP directas a los recursos públicos de NBA.com descritos por ese cliente: calendario `scheduleLeagueV2_1.json` y `leaguegamelog` con `PlayerOrTeam=P/T`. Comprueba temporada y campos/fechas recientes; no lee claves ni importa datos. La consulta al calendario desde el entorno de desarrollo devolvió HTTP 403, por lo que sigue pendiente una prueba en el equipo del propietario. Un resultado positivo permitiría evaluar una integración, no certifica estabilidad ni permiso de redistribución. Parámetros y formato: <https://github.com/swar/nba_api/blob/master/docs/nba_api/stats/endpoints/leaguegamelog.md>.

Informe oficial de disponibilidad: <https://www.nba.com/players/injury-report>. Se enlaza para consulta y se admite importar estados previos; no se descarga automáticamente ni se inventa una cobertura histórica.

## Uso de datos

No se distribuye una base de datos de terceros con el repositorio. Su licencia es independiente del código MIT. Antes de publicar datos o monetizar, comprueba el uso permitido con el proveedor y los titulares correspondientes. No se afirma haber adquirido derechos sobre escudos o imágenes; la interfaz utiliza texto y monogramas propios.
