# Pruebas

Funcionalidades que validar, con los requisitos de [requisitos.md](requisitos.md) de los que salen, su prioridad y el nivel en el que se prueban.

## Funcionalidades

| # | Funcionalidad | RF relacionados | Prioridad | Nivel | Casos clave |
|---|---|---|---|---|---|
| 1 | Validar los datos de una reserva | RF-06, RF-07 | Alta | Unitario (service), más 2 o 3 de integración | Motivo vacío o solo con espacios. Motivo de 200 caracteres vale y de 201 no (cuenta tras quitar espacios a los lados). Sala sin horas. Vehículo o equipo con horas. Hora 10:30. Horas fuera de 08–20: 07–09 y 19–21. 08:00–20:00 vale. Fin igual o anterior al inicio. En integración: cuerpo sin motivo, u hora "25:00", da 422 `VALIDACION` |
| 2 | Impedir solapes | RF-08 | Alta | Unitario e integración | Coincidencia total. Solape parcial por delante y por detrás. Una reserva dentro de otra y al revés. Contiguas (10–12 y 12–13) no se solapan. Una de día completo choca con cualquiera del mismo día. En integración: pendiente y aprobada bloquean; rechazada y cancelada no; otro recurso u otro día no |
| 3 | Solapes con peticiones simultáneas | RF-08, Aclaraciones | Media | Integración | Varias peticiones de reserva lanzadas a la vez sobre el mismo recurso, fecha y hueco. Según RF-08 solo una debería crearse y las demás recibir 409 `RECURSO_OCUPADO`; el enunciado lo asume como limitación (ver "Limitaciones") |
| 4 | Ventana para reservar | RF-09 | Alta | Unitario con reloj fijo | Ayer no. Hoy+30 sí, hoy+31 no. Sala de hoy a las 10:00: a las 09:59 sí, a las 10:00 no. Día completo de hoy: a las 07:59 sí, a las 08:00 no. Distinguir `FECHA_FUERA_DE_PLAZO` de `RESERVA_YA_EMPEZADA`. Cambio de día en Madrid frente a UTC (23:30 UTC ya es el día siguiente en Madrid) |
| 5 | Recurso inactivo o inexistente | RF-10, RF-03 | Media | Integración | Reservar, ver el detalle o la ocupación de un recurso inactivo o de un id inexistente da 404 `RECURSO_NO_ENCONTRADO`. Las reservas que ya tenía un recurso inactivo siguen en "Mis reservas" |
| 6 | Estado inicial según el rol | RF-11, RF-12 | Alta | Integración | La de un trabajador queda `PENDIENTE`, sin `resuelta_por`. La de un responsable queda `APROBADA`, con `resuelta_por` = él y `resuelta_en` = `creada_en`. Las dos ocupan el recurso |
| 7 | Aprobar y rechazar | RF-14, RF-15 | Alta | Reglas en unitario; permisos y cambio de estado en integración | Aprobar guarda `resuelta_por` y `resuelta_en`. El motivo del rechazo lo ve el solicitante. Motivo de rechazo vacío o de 201 caracteres da 422. Reserva inexistente da 404. No pendiente da 409. Ya empezada da 409 `RESERVA_EMPEZADA`. Un trabajador recibe 403. `RESERVA_PROPIA` en unitario; por la API, un responsable que intenta aprobar o rechazar la suya recibe 409 `RESERVA_NO_PENDIENTE` (ver hallazgos) |
| 8 | Cancelar | RF-17 | Alta | Unitario e integración | Pendiente y aprobada se cancelan. Rechazada o cancelada da 409. Ajena da 403 `RESERVA_AJENA`, también para un responsable. Ya empezada da 409. Después de cancelar, el tramo vuelve a estar libre y se puede reservar otra vez. `se_puede_cancelar` coincide con todo esto |
| 9 | Ocupación de un día y de un mes | RF-05 | Día: alta. Mes: media | Tramos en unitario con reloj; endpoints en integración | Una sala tiene 12 tramos (08–20); un vehículo o un equipo, 1. Pendiente y aprobada ocupan; rechazada y cancelada no. Una reserva de 10 a 12 ocupa 2 tramos. Hoy, lo ya empezado sale ocupado aunque no haya reserva. Fecha pasada o a +31 días da 422. En el mes: solo vienen los días en plazo, y un día sale ocupado solo con los 12 tramos ocupados. Mes entero fuera de plazo da 422 `FECHA_FUERA_DE_PLAZO`. `mes=2026-13` da 422 `VALIDACION` |
| 10 | Lista de pendientes | RF-13 | Media | Integración con reloj fijo | Salen las de todos los usuarios. Ordenadas por fecha y hora de inicio. No salen aprobadas, rechazadas ni canceladas. Una pendiente que ya ha empezado deja de salir, y en "Mis reservas" sigue pendiente y sin poder cancelarse. Un trabajador recibe 403. Trae `solicitante_nombre` |
| 11 | Mis reservas | RF-16 | Media | Integración | Solo salen las propias. Orden de la fecha más reciente a la más antigua. Las rechazadas traen `motivo_rechazo`. Las de un recurso inactivo siguen apareciendo. `se_puede_cancelar` es false en las ya empezadas |
| 12 | Sesión y permisos | RF-01, RF-02 | Alta | Unitario (token), integración e interfaz | Login correcto. Usuario inexistente y contraseña mala dan el mismo mensaje. `/usuarios/yo`. Sin token, token caducado, firma falsa, `sub` no numérico o usuario que ya no existe: 401, cada uno con su código. Un trabajador en endpoints de responsable recibe 403. En interfaz: entrar y cerrar sesión; sin sesión, cualquier página lleva al login; un trabajador no ve "Pendientes" y `/pendientes` le devuelve al inicio; con un token no válido en `localStorage`, la primera llamada a la API cierra la sesión y lleva al login |
| 13 | Catálogo y filtro | RF-03, RF-04 | Media | Integración, más 1 de interfaz | 27 recursos activos, ninguno inactivo. `?tipo=SALA` da 9 salas con su capacidad. Tipo inválido da 422. Cada tipo trae su dato propio. En interfaz: las pestañas filtran y cada recurso muestra su dato propio |
| 14 | Errores uniformes | RF-18 | Media | Integración, más 1 o 2 de interfaz | Todos los errores llegan como `{codigo, mensaje}` en español: 401, 403, 404 (también una ruta inexistente), 405, 409 y 422, tanto los de dominio como los de validación (JSON inválido, campo que falta, tipo incorrecto). En interfaz: el mensaje del backend se muestra tal cual, y con el backend caído sale el mensaje genérico |
| 15 | Flujos completos | Todos | Alta, pero pocos | Interfaz | (a) Un trabajador reserva una sala, el tramo sale ocupado, un responsable la aprueba y el trabajador la ve aprobada. (b) Un rechazo, con su motivo visible para el trabajador. (c) Cancelar deja libre el tramo. (d) Intentar un solape muestra el mensaje del backend |
| 16 | Operaciones que coinciden sobre la misma reserva | Aclaraciones, RF-14, RF-15, RF-17 | Media | Integración | Aprobar o rechazar una reserva ya resuelta o cancelada da 409 `RESERVA_NO_PENDIENTE`. Cancelar una rechazada da 409 `RESERVA_NO_CANCELABLE`. Dos `cambiar_estado` seguidos sobre la misma reserva, con la BD real: solo el primero devuelve `True` |

## Niveles

Todo el entorno de pruebas está en Python: pytest para las unitarias y las de integración, y Playwright para las de interfaz.

- **Unitario (backend).** Todas las reglas están en los services, y el reloj se consulta en un solo sitio: `common_service.ahora()`. Basta con sustituir el reloj y el repository para probar los límites de horas, plazo y "ya empezada" al minuto, sin base de datos.
- **Integración (API con base de datos).** Sirve para lo que depende de datos guardados y de HTTP: solapes, estados, quién puede qué (401/403), forma de los errores y orden de las listas. Se usa el `TestClient` de FastAPI contra un SQLite temporal (con `RESERVAS_DB_PATH`). Como va en el mismo proceso, el reloj también se puede fijar aquí.
- **Interfaz (navegador, Playwright).** Solo para lo que únicamente se ve de punta a punta: guards e interceptor, mensajes mostrados y los flujos. Son lentas y no controlan el reloj (el backend va en otro proceso), así que son pocas y usan fechas de mañana en adelante.

## Fuera de las pruebas

- **Unitarias de Angular.** La lógica propia del frontend (guards, interceptor, `mensajeDeError`, el pipe `datoPropio`, las funciones de fechas y el calendario) se cubre desde las pruebas de interfaz.
- **`/api/salud` y `seed.py`.** No salen de ningún RF. El seed, como mucho, se puede reutilizar para preparar datos.
- **La duración exacta de 8 horas del token, el rendimiento y lo que está fuera del alcance de la aplicación** (editar reservas, notificaciones, administración).

## Hallazgos que afectan a cómo probar

1. **`RESERVA_PROPIA` no se puede alcanzar por la API.** Las reservas de un responsable nacen aprobadas, así que `_comprobar_resoluble` responde antes `RESERVA_NO_PENDIENTE`. `RESERVA_PROPIA` se prueba en unitario, con un repository falso; por la API, la prueba espera `RESERVA_NO_PENDIENTE`.
2. **El orden de las comprobaciones cambia qué error sale.** Al crear: motivo, recurso, plazo, horas, "ya empezada" y solape. Por ejemplo, un motivo vacío sobre un recurso inexistente da `MOTIVO_OBLIGATORIO`. En la ocupación se comprueba el plazo antes que el recurso, así que un id inexistente con una fecha fuera de plazo da 422 y no 404. Cada prueba rompe una sola regla.
3. **El token no usa el reloj común.** Se crea con `datetime.now()` directamente. La caducidad se prueba fabricando un token con `exp` pasado.
4. **`RESERVAS_DB_PATH` se lee al importar.** Hay que fijarlo antes de importar `app`.
5. **No había herramientas de pruebas instaladas.** Faltaban `pytest`, `httpx` (el `TestClient` lo necesita) y Playwright. Resuelto: están en `src/backend/requirements-dev.txt`, con `pytest-cov`, y se instalan con `scripts/instalar-pruebas.sh`.

## Decisiones sobre los fallos de las pruebas de integración

Las pruebas de integración destaparon entradas que la aplicación responde con un 500 (o con `ERROR_INTERNO`) en vez de con un error claro. Primero se dejaron en rojo, esperando lo decidido aquí, y después se corrigió la aplicación para los puntos 2 a 5 sin tocar las pruebas (commit `304f6d2`). El punto 6 sigue en rojo.

1. **Fallo de las propias pruebas.** `_cuerpo_de_sala` recibía `recurso_id` como parámetro y como campo que cambiar, y lanzaba `TypeError` antes de llamar a la API. Corregido en la prueba.
2. **Ids mayores que el máximo de 64 bits (2^63).** SQLite no los admite y el repository lanza `OverflowError` (500). Un id fuera de rango es una entrada no válida: se espera 422 `VALIDACION`, no 404. Aplica al detalle de un recurso, a reservar (`recurso_id`), a la ocupación del día y a aprobar, rechazar y cancelar. Con 2^63−1, que sí cabe, sigue siendo 404. El mismo fallo con el `sub` de un token no se prueba: solo se alcanza con un token firmado con la clave del servidor, y no lo cubriría la misma corrección, porque un token no válido debe dar 401 y no 422. **Corregido:** límite superior `ID_MAXIMO` en los ids de las rutas (`IdEnRuta`) y en `recurso_id` del cuerpo; también cubre la ocupación del mes.
3. **Hora con zona horaria** (`"10:00+01:00"`). Pydantic la acepta y el service la compara con horas sin zona: `TypeError` (500). Se espera 422 `VALIDACION`. **Corregido:** `CrearReservaDTO` rechaza las horas con zona.
4. **Mes `0000-01`.** Cumple el patrón del parámetro, pero `date(0, 1, 1)` lanza `ValueError` (500). Se espera 422 `VALIDACION`. **Corregido:** un validador del parámetro `mes` comprueba, tras el patrón, que el mes existe.
5. **Cuerpo con UTF-8 no válido.** FastAPI no puede leer el cuerpo y el manejador de errores lo devuelve como `ERROR_INTERNO`, "Se ha producido un error inesperado.", en contra de RF-18. Se espera 422 `VALIDACION`. **Corregido:** el manejador traduce el 400 de FastAPI a 422 `VALIDACION`, como un JSON no válido.
6. **Solapes con peticiones simultáneas.** Falla como se preveía (ver "Limitaciones"): se crean todas las reservas del mismo hueco. **Sin corregir**, por decisión: es una limitación que asume el enunciado.

## Limitaciones

- **Solapes con peticiones simultáneas.** El enunciado asume que el solape no está garantizado ante peticiones simultáneas: el service comprueba el solape y guarda en pasos separados. La prueba de la funcionalidad 3 puede fallar, o fallar solo a veces, por esa limitación, y no se cambia `src/` para que pase. Se deja en rojo, sin marcarla como fallo esperado (`xfail`), como evidencia del defecto.
- **Reloj del navegador.** El frontend calcula "hoy" y el plazo de 30 días con la hora del navegador, y el backend con la de Madrid. Si no coinciden (otra zona horaria, cerca de medianoche), el calendario puede ofrecer días que la API rechaza o al revés. No se prueba: las pruebas de interfaz evitan los extremos (hoy, el día 30 y cerca de medianoche).

## Estado

### Hecho

Pruebas del backend en `src/backend/tests/`, con pytest y un conftest común: base de datos SQLite temporal por prueba, reloj fijo (lunes 14 de diciembre de 2026, 09:00 en Madrid), datos de prueba y cliente de la API.

| Nivel | Ficheros | Pruebas | Funcionalidades |
|---|---|---|---|
| Unitario | `unit/reservas_test.py`, `unit/usuarios_test.py` | 124 | 1, 2, 4, 7, 8 y 9; la parte de token de la 12 |
| Integración | `integration/common_test.py`, `usuarios_test.py`, `recursos_test.py`, `reservas_test.py` y `smoke_test.py` | 374 | 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 13, 14 y 16; la parte de API de la 12 |

- Las de integración comprueban siempre el código HTTP y, en los errores, el código del cuerpo y la forma `{codigo, mensaje}`, con `comprobar_error` y `comprobar_ok` de `tests/integration/conftest.py`.
- Además del plan, prueban valores límite raros en los parámetros: ids de 0, negativos y en los extremos de 64 bits; fechas y meses mal formados o en los años 1 y 9999; horas con segundos, microsegundos o zona horaria; motivos con espacios Unicode, emojis o 100 000 caracteres; tokens manipulados; y cuerpos que no son JSON. También el error inesperado (500): llega con la forma común y sin el detalle.
- Lo que destaparon está en "Decisiones sobre los fallos de las pruebas de integración"; los puntos 2 a 5 están corregidos en la aplicación.
- Cobertura con ramas: el comando está en `CLAUDE.md`. `seed.py` no se mide (`src/backend/.coveragerc`), porque está fuera de las pruebas.

### Sin hacer

- **Pruebas de interfaz (Playwright).** `tests/e2e/` está vacía. Quedan pendientes la parte de interfaz de las funcionalidades 12, 13 y 14 y la 15 entera (flujos completos).
- **Lo que queda sin cubrir y no merece prueba.** El código que solo usa `seed.py` (`recrear_tablas`, `crear_recursos`, `crear_usuario` y los `guardar` de sus repositories), `/api/salud` con la base de datos caída, la rama final de `_error_http` (otros códigos HTTP, que hoy no se pueden alcanzar) y `Recurso.modalidad` de la clase base, que es defensiva.

### Resultados

- **Unitarias e integración:** 497 pasadas y 1 fallo, en 8 segundos.
- **El fallo** es la prueba de peticiones simultáneas (funcionalidad 3): se crean las 8 reservas del mismo hueco en vez de 1. Se deja en rojo, sin `xfail`, como evidencia de la limitación.
- **Cobertura con ramas**, sin `seed.py`: 98 % en total. Son 733 de 749 sentencias y 94 de 96 ramas. Están al 100 % los services, repositories, models y controllers de reservas, los controllers de recursos y usuarios, y `main.py`.

| Fichero | Cobertura | Sin cubrir |
|---|---|---|
| `common/controller.py` | 95 % | Línea 32: el 503 de `/api/salud`. Línea 97: la rama final de `_error_http`, para otros códigos HTTP |
| `common/database.py` | 90 % | Líneas 43–44: `recrear_tablas()`, que solo usa `seed.py` |
| `common/service.py` | 88 % | Líneas 14–15: la base de datos que no responde, en `/api/salud` |
| `recursos/model.py` | 98 % | Línea 48: `Recurso.modalidad` de la clase base, defensiva |
| `recursos/repository.py` | 88 % | Líneas 8–10: `guardar_todos()`, que solo usa `seed.py` |
| `recursos/service.py` | 93 % | Línea 6: `crear_recursos()`, que solo usa `seed.py` |
| `usuarios/repository.py` | 81 % | Líneas 8–11: `guardar()`, que solo usa `seed.py` |
| `usuarios/service.py` | 98 % | Línea 46: `crear_usuario()`, que solo usa `seed.py` |

Lo que queda sin cubrir es justo lo de "Sin hacer". Ninguna línea de reglas de negocio está sin probar.
