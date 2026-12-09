# Evaluación reproducida con NBA.com

Evaluación ejecutada el 08/12/2026 (Chile), después de integrar `nba_api` 1.12.x. Fuente: NBA.com, temporadas 2024–25, 2025–26 y 2026–27. API-Ninjas no participó en esta evaluación.

Se recibieron 3,871 partidos entre calendario e histórico, de los cuales 2,981 estaban finalizados; 64,198 filas individuales, con 64,192 actuaciones de minutos positivos. Estos son conteos de cobertura, no tamaños de prueba.

Modelo: `d3d9a225ee372cf8`. Validación desde `2026-01-01T00:00:00+00:00` y prueba desde `2026-04-14T00:00:00+00:00`; último resultado cargado `2026-12-08T01:00:00+00:00`. Cortes por fechas UTC, con la disponibilidad conservadora documentada de resultados. No se distribuyen la base ni filas deportivas crudas.

## Ganador

- Modelo seleccionado en validación: **65.43 %**, 282 aciertos de 431 partidos de prueba.
- Referencia Elo: **64.50 %**. Diferencia observada: **+0.93 puntos porcentuales**, equivalente a cuatro aciertos más en esta muestra.
- Log loss: 0.6335; Brier: 0.2213. Menor es mejor.
- Intervalo Wilson nominal 95 % del acierto: 60.8–69.8 %. No corrige toda la dependencia temporal entre partidos.

La diferencia observada no demuestra una mejora estadísticamente concluyente ni se atribuye a usar dos proveedores. No garantiza el rendimiento futuro ni rentabilidad.

## Error de las estadísticas

MAE es error absoluto medio en unidades de la estadística. Un MAE de 4,65 puntos no es un 95,35 % de acierto. La referencia se evalúa sobre las mismas observaciones de prueba; los modelos se seleccionaron con validación, no mirando esta tabla.

| Ámbito | Estadística | Modelo | MAE seleccionado | MAE referencia | Filas de prueba |
|---|---|---|---:|---:|---:|
| Equipo | Puntos | ridge | 9.943 | 9.832 | 862 |
| Equipo | Rebotes | rolling | 5.174 | 5.174 | 848 |
| Equipo | Asistencias | ridge | 4.060 | 4.022 | 848 |
| Equipo | Triples anotados | ridge | 2.886 | 2.879 | 848 |
| Equipo | Robos | rolling | 2.332 | 2.332 | 848 |
| Equipo | Tapones | ridge | 1.864 | 1.885 | 848 |
| Equipo | Pérdidas | rolling | 3.019 | 3.019 | 848 |
| Equipo | Faltas | ridge | 3.254 | 3.334 | 848 |
| Jugador | Puntos | ridge | 4.650 | 4.706 | 9,154 |
| Jugador | Rebotes | ridge | 1.900 | 1.920 | 9,154 |
| Jugador | Asistencias | ridge | 1.333 | 1.354 | 9,154 |
| Jugador | Triples anotados | rolling | 0.902 | 0.902 | 9,154 |
| Jugador | Robos | ridge | 0.719 | 0.722 | 9,154 |
| Jugador | Tapones | rolling | 0.509 | 0.509 | 9,154 |
| Jugador | Pérdidas | ridge | 0.910 | 0.932 | 9,154 |
| Jugador | Faltas | boosting | 1.103 | 1.122 | 9,154 |
| Jugador | Minutos | boosting | 5.177 | 5.352 | 9,154 |

Las filas de jugadores del mismo partido están relacionadas y no equivalen a partidos independientes. Algunos objetivos no superaron la referencia en prueba; se conserva el resultado para no escoger retrospectivamente el ganador de esa muestra. Las métricas agregadas de jugadores incluyen distintas funciones, equipos y minutos; revisa el backtest individual en la app.

## Reproducir y límites

Descarga los datos con `ACTUALIZAR_DATOS.bat` y abre **Evaluación**. Los datos nuevos cambian las fechas de corte y las métricas, por lo que tu resultado puede diferir de esta instantánea. Los modelos todavía no han sido evaluados de forma prospectiva con predicciones registradas antes de una nueva jornada. Las probabilidades de líneas arbitrarias y el historial de lesiones siguen pendientes de validación. Revisar esta prueba no autoriza reutilizarla como un conjunto virgen al ajustar futuras versiones.
