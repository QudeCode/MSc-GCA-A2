# Reservas de recursos compartidos

Aplicación web interna para reservar los recursos que comparte una organización: salas de reuniones, vehículos y equipos. Los usuarios consultan los recursos y su ocupación, piden reservas y cancelan las suyas; un responsable aprueba o rechaza las pendientes.

Es un trabajo de máster. El diseño completo está en `docs/`:

- `docs/enunciado.md`: la idea del proyecto, la arquitectura y las aclaraciones.
- `docs/requisitos.md`: los requisitos funcionales.
- `docs/diagramas/`: diagramas de base de datos y de clases (PlantUML).

## Estado

Qué hay hecho:

- **Backend:** la aplicación FastAPI, la conexión a SQLite, un endpoint de salud, el script de datos iniciales, el inicio de sesión con JWT, la forma común de los errores, la consulta de recursos (lista con filtro por tipo y detalle), la ocupación de un recurso por día y por mes, la creación de reservas con sus reglas, la consulta de las reservas propias, y las pendientes, la aprobación, el rechazo y la cancelación.
- **Frontend:** el proyecto Angular, con página de login, cabecera con el usuario conectado y cierre de sesión, la lista de recursos como página de inicio, con pestañas para filtrar por tipo, la página de cada recurso, con un calendario que marca en rojo los días ocupados, la ocupación del día elegido y el formulario para reservarlo, la página «Mis reservas», con la opción de cancelar, y la página «Pendientes», solo para responsables, para aprobar o rechazar.

- **Pruebas:** 124 unitarias y 374 de integración del backend (ver [Pruebas](#pruebas)).

Están todos los requisitos funcionales de `docs/requisitos.md`.

Las pruebas destaparon cuatro entradas que la API respondía con un error 500, o con `ERROR_INTERNO`, en vez de con un 422 `VALIDACION`. Ya están corregidas:

- **Ids mayores que 2^63−1** (el mayor entero de SQLite) en la ruta o en `recurso_id`: SQLite no los admite y la consulta fallaba. Ahora se rechazan al validar la petición.
- **Horas con zona horaria**, como `"10:00+01:00"`, al crear una reserva: al compararlas con las horas de apertura saltaba un error. Ahora se rechazan, porque todas las horas son de Madrid.
- **Mes `0000-01`** en la ocupación del mes: cumplía el patrón, pero el año 0 no existe. Ahora se comprueba que el mes existe.
- **Cuerpo con UTF-8 no válido**: llegaba como `ERROR_INTERNO`. Ahora se trata como un JSON no válido.

Queda sin corregir el solape con peticiones simultáneas, que el enunciado asume como limitación (ver [Pruebas](#pruebas)).

## Arquitectura

Un monolito con dos partes, backend y frontend, y una base de datos SQLite en un fichero local.

- **Backend:** Python con FastAPI, SQLAlchemy y Pydantic. Capas `controller` → `service` → `repository`, más `model`, que comparten todas.
- **Frontend:** Angular, con capas `presentation`, `data` y `model`.

En las dos partes el código se organiza por módulos: `usuarios`, `recursos`, `reservas` y `common`.

## Requisitos

- Python 3.10
- Node 22, versión 22.22.3 o posterior (la mínima que admite Angular 22)

No hace falta instalar ninguna base de datos: SQLite usa un fichero local.

## Puesta en marcha del backend

Desde la raíz del repositorio:

```bash
cd src/backend
python3.10 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

La API queda en `http://127.0.0.1:8000`, con la documentación interactiva en `http://127.0.0.1:8000/docs`.

Al arrancar se crean las tablas que no existan.

### Datos iniciales

Con el entorno activado, desde `src/backend`:

```bash
python -m app.seed
```

Borra todas las tablas, con sus datos, las vuelve a crear y carga estos usuarios. Todos tienen la contraseña `Reservas2026`:

| Usuario | Nombre | Rol |
|---|---|---|
| `raul.quiros` | Raúl Quirós | Responsable |
| `joan.iniesta` | Joan Iniesta | Responsable |
| `jordi.vinyolas` | Jordi Vinyolas | Trabajador |
| `carlos.abos` | Carlos Abós | Trabajador |
| `sonia.moreno` | Sonia Moreno | Trabajador |

También carga 30 recursos: 10 salas, 10 vehículos y 10 equipos. El último de cada tipo está inactivo (ids 10, 20 y 30), así que la API devuelve 27.

Por último, carga seis reservas pendientes de trabajadores, con fechas de mañana a dentro de cinco días respecto al día en que se lanza el script. Se crean con el mismo service que usa la API, así que cumplen sus reglas:

| Quién | Recurso | Cuándo | Motivo |
|---|---|---|---|
| Jordi Vinyolas | Sala Mediterráneo | mañana, 10:00–12:00 | Reunión de planificación del trimestre |
| Carlos Abós | Sala Pirineo | mañana, 09:00–10:00 | Entrevista con un candidato |
| Sonia Moreno | Seat León | dentro de 2 días | Visita a un cliente en Zaragoza |
| Jordi Vinyolas | Proyector Epson EB-W51 | dentro de 3 días | Presentación en la feria del sector |
| Carlos Abós | Renault Kangoo | dentro de 4 días | Traslado de material al almacén |
| Sonia Moreno | Sala Tajo | dentro de 5 días, 16:00–18:00 | Formación del equipo nuevo |

Para ver lo que hay cargado:

```bash
sqlite3 reservas.db "select usuario, nombre, rol from usuario;"
sqlite3 reservas.db "select id, tipo, nombre, activo from recurso;"
sqlite3 reservas.db "select id, recurso_id, solicitante_id, fecha, hora_inicio, hora_fin, estado from reserva;"
```

### Comprobación

Para comprobar que funciona:

```bash
curl http://127.0.0.1:8000/api/salud
```

Responde `{"base_datos": true}` si la base de datos contesta, o `{"base_datos": false}` con el código 503 si no.

### Endpoints

| Método y ruta | Sesión | Qué hace |
|---|---|---|
| `GET /api/salud` | No | Dice si la base de datos responde. |
| `POST /api/auth/login` | No | Recibe `{"usuario", "contrasena"}` y devuelve `{"token", "usuario": {"id", "usuario", "nombre", "rol"}}`. |
| `GET /api/usuarios/yo` | Sí | Devuelve el usuario del token. |
| `GET /api/recursos` | Sí | Lista los recursos activos. Admite el filtro `?tipo=SALA`, `VEHICULO` o `EQUIPO`. |
| `GET /api/recursos/{id}` | Sí | Detalle de un recurso activo. |
| `GET /api/recursos/{id}/ocupacion?fecha=AAAA-MM-DD` | Sí | Ocupación del recurso en esa fecha. |
| `GET /api/recursos/{id}/ocupacion/mes?mes=AAAA-MM` | Sí | Para cada día del mes dentro del plazo, si está ocupado del todo. |
| `POST /api/reservas` | Sí | Crea una reserva. Responde 201 con la reserva creada. |
| `GET /api/reservas/mias` | Sí | Las reservas del usuario, de la fecha más reciente a la más antigua. |
| `GET /api/reservas/pendientes` | Responsable | Las pendientes de todos los usuarios que aún no han empezado, por fecha y hora de inicio, con `solicitante_id` y `solicitante_nombre`. |
| `POST /api/reservas/{id}/aprobar` | Responsable | Aprueba una reserva pendiente que no ha empezado. |
| `POST /api/reservas/{id}/rechazar` | Responsable | Recibe `{"motivo"}` y rechaza una reserva pendiente que no ha empezado. |
| `POST /api/reservas/{id}/cancelar` | Quien la pidió | Cancela una reserva propia pendiente o aprobada que no ha empezado. |

Cada recurso tiene `id`, `tipo`, `nombre`, `descripcion`, `ubicacion` y `modalidad` (`POR_HORAS` en las salas y `DIA_COMPLETO` en vehículos y equipos), y solo el dato propio de su tipo: `capacidad`, `matricula` o `numero_serie`.

**Ocupación.** Devuelve `fecha`, `modalidad` y `tramos`. En una sala son doce tramos de una hora, de 08:00 a 20:00, cada uno con `hora_inicio`, `hora_fin` y `libre`. En un vehículo o un equipo, un único tramo con `libre` y las horas a `null`. Un tramo está ocupado si lo pisa, del todo o en parte, una reserva pendiente o aprobada, o si ya ha empezado: en una sala, cuando ha pasado su hora de inicio; en día completo, a partir de las 08:00. Así, libre significa siempre que se puede reservar. La fecha tiene que estar entre hoy y dentro de 30 días.

**Ocupación del mes.** Devuelve `mes`, `modalidad` y `dias`, con `fecha` y `ocupado` para cada día del mes que esté dentro del plazo. Un día está ocupado si no le queda ningún tramo libre, con las mismas reglas que la ocupación de un día: en una sala, los doce tramos; en un vehículo o un equipo, el día. Si ningún día del mes está en plazo, responde `FECHA_FUERA_DE_PLAZO`.

**Crear una reserva.** El cuerpo lleva `recurso_id`, `fecha`, `motivo` y, solo en las salas, `hora_inicio` y `hora_fin` en punto. La de un trabajador queda `PENDIENTE`. La de un responsable nace `APROBADA`, resuelta por él mismo. En `/docs` hay dos ejemplos válidos, uno de sala y otro de día completo.

**Reservas.** Cada una lleva `id`, `recurso_id`, `recurso_nombre`, `recurso_tipo`, `fecha`, `hora_inicio`, `hora_fin`, `motivo`, `estado`, `motivo_rechazo`, `creada_en` (en UTC) y `se_puede_cancelar` (pendiente o aprobada y sin empezar).

Las reglas de fechas y horas se evalúan con el reloj del servidor en hora de Madrid. El reloj se consulta en un único sitio, `ahora()` en `app/common/service.py`.

El token es un JWT de 8 horas que se envía en cada petición con la cabecera `Authorization: Bearer <token>`. El servidor no guarda las sesiones. En `/docs` se puede probar con el botón «Authorize».

Ejemplo:

```bash
curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"usuario":"raul.quiros","contrasena":"Reservas2026"}'

curl -s http://127.0.0.1:8000/api/usuarios/yo -H "Authorization: Bearer <token>"
curl -s "http://127.0.0.1:8000/api/recursos?tipo=SALA" -H "Authorization: Bearer <token>"
curl -s "http://127.0.0.1:8000/api/recursos/1/ocupacion?fecha=2026-12-20" -H "Authorization: Bearer <token>"
curl -s "http://127.0.0.1:8000/api/recursos/11/ocupacion/mes?mes=2026-12" -H "Authorization: Bearer <token>"

curl -s -X POST http://127.0.0.1:8000/api/reservas -H "Authorization: Bearer <token>" \
  -H 'Content-Type: application/json' \
  -d '{"recurso_id":1,"fecha":"2026-12-20","hora_inicio":"10:00","hora_fin":"12:00","motivo":"Reunión de equipo"}'

curl -s http://127.0.0.1:8000/api/reservas/mias -H "Authorization: Bearer <token>"

# Con el token de un responsable
curl -s http://127.0.0.1:8000/api/reservas/pendientes -H "Authorization: Bearer <token>"
curl -s -X POST http://127.0.0.1:8000/api/reservas/1/aprobar -H "Authorization: Bearer <token>"
curl -s -X POST http://127.0.0.1:8000/api/reservas/2/rechazar -H "Authorization: Bearer <token>" \
  -H 'Content-Type: application/json' -d '{"motivo":"La sala está en mantenimiento"}'

# Con el token de quien pidió la reserva
curl -s -X POST http://127.0.0.1:8000/api/reservas/3/cancelar -H "Authorization: Bearer <token>"
```

Las fechas de los ejemplos tienen que estar entre hoy y dentro de 30 días.

### Errores

Todos los errores tienen la misma forma, `{"codigo": "...", "mensaje": "..."}`. El mensaje está en español y está pensado para mostrarse tal cual.

| Código | HTTP | Cuándo |
|---|---|---|
| `CREDENCIALES_INVALIDAS` | 401 | Usuario o contraseña incorrectos en el login. |
| `SESION_REQUERIDA` | 401 | Falta el token en un endpoint con sesión. |
| `SESION_CADUCADA` | 401 | El token ha pasado sus 8 horas. |
| `SESION_INVALIDA` | 401 | El token está mal formado o mal firmado, o su usuario ya no existe. |
| `PERMISO_DENEGADO` | 403 | El endpoint exige el rol RESPONSABLE. |
| `RECURSO_NO_ENCONTRADO` | 404 | El recurso no existe o está inactivo. |
| `FECHA_FUERA_DE_PLAZO` | 422 | La fecha es pasada o está a más de 30 días, o el mes no tiene ningún día en plazo. |
| `MOTIVO_OBLIGATORIO` | 422 | Falta el motivo de la reserva, o solo tiene espacios. |
| `MOTIVO_DEMASIADO_LARGO` | 422 | El motivo pasa de 200 caracteres. |
| `HORAS_OBLIGATORIAS` | 422 | Una reserva de sala sin hora de inicio o de fin. |
| `HORAS_NO_ADMITIDAS` | 422 | Una reserva de vehículo o equipo con horas. |
| `HORA_NO_EN_PUNTO` | 422 | Una hora con minutos, por ejemplo 10:30. |
| `HORARIO_FUERA_DE_RANGO` | 422 | La reserva de sala empieza antes de las 08:00 o acaba después de las 20:00. |
| `HORAS_INVERTIDAS` | 422 | La hora de fin no es posterior a la de inicio. |
| `RESERVA_YA_EMPEZADA` | 422 | La reserva es para hoy y su inicio (o las 08:00, en día completo) ya ha pasado. |
| `RECURSO_OCUPADO` | 409 | Coincide, del todo o en parte, con otra reserva pendiente o aprobada del recurso. |
| `MOTIVO_RECHAZO_OBLIGATORIO` | 422 | Rechazar sin motivo, o solo con espacios. |
| `MOTIVO_RECHAZO_DEMASIADO_LARGO` | 422 | El motivo del rechazo pasa de 200 caracteres. |
| `RESERVA_NO_ENCONTRADA` | 404 | La reserva no existe. |
| `RESERVA_PROPIA` | 403 | Un responsable intenta aprobar o rechazar su propia reserva. |
| `RESERVA_AJENA` | 403 | Alguien intenta cancelar una reserva que no es suya, aunque sea responsable. |
| `RESERVA_NO_PENDIENTE` | 409 | Aprobar o rechazar una reserva que ya no está pendiente. |
| `RESERVA_NO_CANCELABLE` | 409 | Cancelar una reserva rechazada o ya cancelada. |
| `RESERVA_EMPEZADA` | 409 | Aprobar, rechazar o cancelar una reserva que ya ha empezado. |
| `VALIDACION` | 422 | La petición no tiene la forma esperada. |
| `NO_ENCONTRADO` | 404 | La ruta no existe. |
| `METODO_NO_PERMITIDO` | 405 | La ruta no admite ese método. |
| `ERROR_INTERNO` | 500 | Error no previsto. El detalle solo queda en el log del servidor. |

Si dos operaciones llegan a la vez sobre la misma reserva, gana la primera y la otra recibe `RESERVA_NO_PENDIENTE` o `RESERVA_NO_CANCELABLE`: el cambio de estado se comprueba y se hace en una sola sentencia.

### Configuración

| Variable de entorno | Para qué sirve | Valor por defecto |
|---|---|---|
| `RESERVAS_DB_PATH` | Ruta del fichero SQLite | `src/backend/reservas.db` |
| `RESERVAS_JWT_SECRET` | Clave con la que se firman los tokens | Una clave fija de desarrollo, escrita en el código |

La clave por defecto solo sirve para desarrollo en local: fuera de local hay que definir `RESERVAS_JWT_SECRET` con un valor propio. Si cambia la clave, los tokens emitidos con la anterior dejan de valer.

Ejemplo:

```bash
RESERVAS_DB_PATH=/ruta/otra.db uvicorn app.main:app --reload
```

## Puesta en marcha del frontend

Desde la raíz del repositorio:

```bash
cd src/frontend
npm install
npm start
```

La aplicación queda en `http://localhost:4200`. Los dos procesos, backend y frontend, se arrancan por separado, cada uno en su terminal.

El servidor de desarrollo reenvía las peticiones a `/api` al backend en `http://127.0.0.1:8000` (configurado en `src/frontend/proxy.conf.json`). Así el frontend llama a la API con rutas relativas y no hace falta configurar CORS. Si el backend no contesta, las páginas muestran un mensaje de error genérico.

Sin sesión, cualquier ruta lleva a `/login`. Tras entrar, la página de inicio es `/recursos`. La página de cada recurso, `/recursos/{id}`, muestra:

- sus datos;
- un calendario propio, con la semana empezando en lunes, que solo deja elegir días de hoy a dentro de 30 días y marca en rojo los ocupados del todo. Se puede pasar al mes siguiente o al anterior sin salir del plazo;
- la ocupación del día elegido: los tramos de una sala, o libre u ocupado en un vehículo o un equipo;
- el formulario para reservarlo, con el motivo y, en las salas, la hora de inicio y la de fin. Al reservar se muestra el estado de la reserva y se refrescan la ocupación y el calendario. Si la API la rechaza, se muestra su mensaje tal cual.

Esta página vive en el módulo `reservas`: compone la ficha del recurso, que es de `recursos`, con la ocupación y el formulario. Así se respeta que `reservas` usa `recursos` y nunca al revés.

La cabecera enlaza a «Recursos», «Mis reservas» y, solo para los responsables, «Pendientes».

- **Mis reservas** (`/mis-reservas`): las reservas del usuario con el recurso, la fecha, las horas, el motivo, el estado y, si está rechazada, el motivo del rechazo. Las que se pueden cancelar tienen un botón «Cancelar».
- **Pendientes** (`/pendientes`): las reservas pendientes de todos, con quién la pidió, el recurso, cuándo y el motivo, y los botones «Aprobar» y «Rechazar». Rechazar pide el motivo. Un trabajador que escriba la ruta a mano vuelve a la página de inicio, y la API también rechazaría sus llamadas.

Tras cada acción la lista se refresca, y si la API la rechaza se muestra su mensaje tal cual.

## Pruebas

Las pruebas son del backend, con pytest. El plan está en [`docs/pruebas.md`](docs/pruebas.md): qué se prueba, en qué nivel y por qué, las decisiones sobre los fallos encontrados y el estado final.

| Nivel | Pruebas | Qué cubre |
|---|---|---|
| Unitario (`tests/unit/`) | 124 | Las reglas de los services, sin base de datos y con el reloj fijo: datos de una reserva, solapes, plazo y "ya empezada" al minuto, aprobar, rechazar y cancelar, tramos de ocupación, token y rol. |
| Integración (`tests/integration/`) | 374 | La API de verdad, con el `TestClient` de FastAPI y una SQLite temporal por prueba: códigos HTTP y de error, sesión y permisos, estados, solapes, listas y su orden, ocupación, errores uniformes y valores límite raros en los parámetros. |

Las pruebas de interfaz (`tests/e2e/`, con Playwright) aún no están hechas.

No hace falta arrancar el backend ni el frontend: las pruebas levantan la API en el mismo proceso. Tampoco tocan `reservas.db`, porque cada prueba usa su propia base de datos temporal.

### Requisitos e instalación

Requisitos: Python 3.10 (`python3.10` en el `PATH`) y `bash`.

Desde la raíz de un clon limpio:

```bash
bash scripts/instalar-pruebas.sh
```

El script crea el entorno virtual `src/backend/.venv` si no existe, instala `src/backend/requirements-dev.txt` (las dependencias de la aplicación más pytest, pytest-cov, httpx y Playwright) y descarga el Chromium de Playwright.

### Ejecución

Desde la raíz del repositorio:

```bash
cd src/backend
source .venv/bin/activate

# Todas
pytest

# Cada nivel
pytest -m unit
pytest -m integration
```

El resultado esperado es **497 pasadas y 1 fallo**.

El fallo es a propósito: `test_peticiones_simultaneas_al_mismo_hueco_solo_crean_una`, en `tests/integration/reservas_test.py`, lanza 8 reservas del mismo hueco a la vez y se crean las 8 en vez de 1. El enunciado asume que el solape no está garantizado ante peticiones simultáneas, y la prueba se deja en rojo, sin marcarla como fallo esperado, como evidencia de esa limitación. Más detalle en ["Limitaciones" de `docs/pruebas.md`](docs/pruebas.md#limitaciones).

### Cobertura

Con el entorno activado, desde `src/backend`:

```bash
pytest -m "unit or integration" --cov=app --cov-branch --cov-report=term-missing --cov-report=html
```

La cobertura con ramas es del **98 %**. La tabla sale en la terminal, con las líneas que faltan, y el informe HTML queda en `src/backend/htmlcov/index.html`:

```bash
open htmlcov/index.html       # macOS
xdg-open htmlcov/index.html   # Linux
```

`seed.py` no se mide (ver `src/backend/.coveragerc`), porque está fuera del plan de pruebas. Lo poco que queda sin cubrir, y por qué no merece una prueba, está en el apartado "Estado" de `docs/pruebas.md`.

## Estructura

```
.
├── docs/                     # enunciado, requisitos, diagramas y plan de pruebas (pruebas.md)
├── scripts/
│   └── instalar-pruebas.sh   # entorno de pruebas: dependencias y Chromium de Playwright
└── src/
    ├── backend/
    │   ├── requirements.txt
    │   ├── requirements-dev.txt  # dependencias de las pruebas
    │   ├── pytest.ini            # configuración de pytest y marcadores por nivel
    │   ├── .coveragerc           # configuración de la cobertura (excluye seed.py)
    │   ├── app/
    │   │   ├── main.py       # aplicación FastAPI; crea las tablas al arrancar
    │   │   ├── seed.py       # datos iniciales (python -m app.seed)
    │   │   ├── entidades.py  # registra todas las entidades para crear las tablas
    │   │   ├── common/       # base de datos, endpoint de salud y errores comunes
    │   │   ├── usuarios/     # entidad Usuario, inicio de sesión y control de rol
    │   │   ├── recursos/     # entidades Recurso, Sala, Vehiculo y Equipo, y su consulta
    │   │   └── reservas/     # entidad Reserva, ocupación, crear y consultar las propias
    │   └── tests/
    │       ├── conftest.py   # base de datos temporal, reloj fijo, datos de prueba y cliente de la API
    │       ├── unit/         # reglas de los services, sin base de datos (*_test.py)
    │       ├── integration/  # la API con base de datos; conftest.py con comprobar_error y comprobar_ok
    │       └── e2e/          # pruebas de interfaz con Playwright (aún vacía)
    └── frontend/             # proyecto Angular 22
        ├── package.json
        ├── angular.json
        ├── proxy.conf.json   # reenvía /api al backend
        └── src/
            ├── main.ts
            └── app/          # componente raíz, configuración y rutas
                ├── common/
                │   ├── model/         # tipo de los errores de la API
                │   └── data/          # mensaje de error que se muestra
                ├── usuarios/
                │   ├── model/         # tipos de usuario y rol
                │   ├── data/          # servicio de sesión e interceptor del token
                │   └── presentation/  # login, cabecera y guards de sesión y de responsable
                ├── recursos/
                │   ├── model/         # tipos de recurso, con sus etiquetas
                │   ├── data/          # servicio que llama a /api/recursos
                │   └── presentation/  # lista con pestañas por tipo y ficha del recurso
                └── reservas/
                    ├── model/         # tipos de reserva y ocupación, con sus etiquetas
                    ├── data/          # servicio de ocupación y reservas
                    └── presentation/  # página del recurso, calendario, formulario, mis reservas y pendientes
```
