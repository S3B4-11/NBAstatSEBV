# Fuentes revisadas el 08/12/2026

## NBA.com mediante nba_api: fuente principal

- Cliente `nba_api` 1.12.x, instalado desde PyPI; no requiere cuenta ni clave.
- `ScheduleLeagueV2`: calendario con identificadores oficiales y horas UTC.
- `LeagueGameLog`: resultados y estadísticas de equipos por partido.
- `PlayerGameLogs`: puntos, rebotes, asistencias, triples anotados, robos, tapones, pérdidas, faltas y minutos por jugador y partido.
- Se solicitan temporadas explícitas y fases Regular Season/Playoffs. Los IDs permiten excluir pretemporada/All-Star. No se mezclan IDs con otros proveedores.
- Las peticiones respetan pausas y caché privada. Un rechazo/timeout detiene la descarga, conserva su progreso y no inicia evasión de restricciones ni cambios de red.
- **Prueba real del SDK en el entorno de desarrollo:** calendario 2026–27 con 1.230 partidos normalizados; la descarga de 2026–27, 2025–26 y 2024–25 terminó sin errores, con 3.871 partidos entre calendario e histórico, 64.198 filas individuales y 5.916 registros de estadísticas de equipo. Las filas pueden incluir DNP y no todas son observaciones de entrenamiento. Esto acredita recepción de datos, no precisión futura.
- Los autores advierten que NBA.com puede limitar o rechazar algunas IP de nube. Un éxito en este entorno no garantiza otro despliegue.

Referencias primarias:

1. <https://pypi.org/project/nba-api/>
2. <https://github.com/swar/nba_api>
3. <https://github.com/swar/nba_api/blob/master/docs/nba_api/stats/endpoints/playergamelogs.md>
4. <https://github.com/swar/nba_api/blob/master/src/nba_api/stats/endpoints/scheduleleaguev2.py>

El diagnóstico HTTP directo anterior (`scripts/comprobar_nba_gratis.py`) no es lo que ejecuta ahora `COMPROBAR_NBA_GRATIS.bat`: ese BAT comprueba el SDK real, que sí respondió en la prueba descrita. La biblioteca MIT no concede por sí misma derechos de redistribución o monetización de los datos de NBA.com.

## API-Ninjas: verificación opcional y efímera

Su catálogo NBA publica calendario de la temporada actual, resultados finales, clasificaciones, equipos y plantillas. `season=2026` representa 2026–27. No se encontró en esos endpoints documentación de box scores individuales por partido.

El plan Free publica 3.000 solicitudes al mes y 100 por hora. Su tabla de precios marca almacenamiento/caché como no permitido, requiere atribución y no permite uso comercial. Por ello `COMPROBAR_NINJAS.bat` realiza hasta dos consultas privadas de diagnóstico: calendario del día US/Eastern y plantilla de una franquicia. Las respuestas solo viven durante la comprobación; no se guardan en SQLite, archivos, caché, modelo o backtest. Se persisten únicamente nuestros contadores operativos propios.

Los cruces se comparan con el calendario local por códigos oficiales de franquicia y hora, sin equiparar IDs de proveedores. Los nombres ambiguos no se convierten en identificadores. Una plantilla no confirma participación o lesión; no se aplica retrospectivamente a las variables del modelo. No hay mejora de precisión atribuida a Ninjas sin una prueba válida. Falta la comprobación autenticada de la clave del propietario; no se solicita por chat ni se publica.

Referencias: <https://api-ninjas.com/api/nba>, <https://api-ninjas.com/pricing>, <https://api-ninjas.com/tos>. No se ha contratado un plan. Revisa las condiciones vigentes antes de cambiar el uso de los datos.

## API-NBA (API-SPORTS): alternativa histórica conservada

- Base `https://v2.nba.api-sports.io`; autenticación por cabecera `x-apisports-key`.
- La cuenta Free probada por el propietario devolvió suscripción activa, límite 100/día y rechazo de 2026 con sugerencia 2022–2024. Para 2024 devolvió 1.406 partidos y recursos no vacíos de equipos/jugadores en un partido comprobado. No acredita todos los campos de toda la temporada.
- `NBA_SOURCE=api_sports`, con `NBA_DB=data/nba.sqlite`, conserva el cliente original, su caché, límites y backfill por partido. La base principal NBA.com se mantiene separada.
- `/status` se resume sin datos personales y nunca se almacena completo. Los errores se clasifican sin mostrar cuerpos ni claves. El catálogo `/seasons` no demuestra permisos de la cuenta.

Referencias: <https://api-sports.io/sports/nba>, <https://api-sports.io/documentation/nba/v2>, <https://www.api-football.com/news/post/how-to-get-started-with-api-nba-the-complete-beginners-guide>.

## Lesiones y derechos de datos

Informe oficial de disponibilidad: <https://www.nba.com/players/injury-report>. Se enlaza para consulta y se admite importar snapshots privados observados antes del encuentro; no se inventa un historial médico ni una cobertura automática de lesiones.

El repositorio distribuye código y pruebas controladas, no una base cruda de proveedores. La licencia de datos y marcas es independiente del código MIT. No hay afiliación con la NBA.
