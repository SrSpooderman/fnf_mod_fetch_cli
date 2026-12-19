# Diseño — fnf-mod-fetch

> Versión 0.3.0. Ver `requisitos.md`, apartado Versiones.

## Estructura

```
fnf-mod-fetch/
├── fnf_mod_fetch/
│   ├── __main__.py     # entrada: python -m fnf_mod_fetch
│   ├── cli.py          # argparse: sin subórdenes abre la interfaz; con ellas, modo script
│   ├── tui/            # interfaz Textual (app, pantallas, diálogos, estilos .tcss)
│   ├── gamebanana.py   # cliente de la API (urllib)
│   ├── installer.py    # descarga, MD5, instalación de mods y juegos completos
│   ├── archives.py     # extracción segura de .zip, .rar y .7z
│   ├── config.py       # juegos configurados, lectura/escritura de config.toml
│   ├── detect.py       # detección de juegos instalados (valores predefinidos)
│   └── engines.py      # tabla de motores y categorías de GameBanana
├── tests/
├── docs/
├── .github/workflows/  # ci.yml (pruebas) y release.yml (genera y publica)
├── scripts/            # build.sh y punto de entrada de PyInstaller
├── pyproject.toml      # script de consola: fnf-mod-fetch
├── uv.lock             # versiones fijadas
├── LICENSE
└── README.md
```

## Interfaz interactiva (RF-11, RF-12, RF-13)

Se abre con `fnf-mod-fetch` sin argumentos. Tres pestañas: Buscar, Instalados y Configuración.

**Buscar**

```
┌ fnf-mod-fetch ─────────────── mods: ~/…/mods ┐
│ [ Buscar: sonic_______________ ]              │
├──────────────────────────┬────────────────────┤
│ ▶ Vs. Sonic.exe   [EXE]  │ Vs. Sonic.exe      │
│   Sonic Legacy     ✓     │ Autor · Categoría  │
│   …                      │ Descripción corta  │
│                          │ Archivos:          │
│   ‹ Página 1 ›           │  ▸ mod.zip 120 MB ok│
├──────────────────────────┴────────────────────┤
│ / buscar  ↵ instalar  ←→ página  q salir      │
└───────────────────────────────────────────────┘
```

- Lista de resultados a la izquierda; al moverse, el panel derecho carga los
  detalles y archivos del mod seleccionado.
- `✓` = ya instalado; `[EXE]` = juego completo (no instalable como mod).
- Enter instala el archivo seleccionado (o pide elegir si hay varios). Una
  barra muestra el progreso de la descarga.
- Diálogos para confirmar sobrescritura y para avisos (ejecutable, no .zip,
  sin archivos: muestra la URL).

**Instalados**: lista de carpetas de `mods/`; `Supr` elimina con confirmación.

**Configuración**: ver el apartado Configuración.

La cabecera muestra el juego activo, su motor y el alcance de búsqueda
(`t` alterna entre «motor del juego» y «todo FNF»). `g` cambia de juego activo.

Las llamadas de red y la descarga se ejecutan en workers de Textual en hilo
aparte (RNF-08). La interfaz solo llama a `gamebanana.py` e `installer.py`;
no contiene lógica de instalación.

Si no hay ruta de mods configurada, la interfaz la pide al arrancar y la guarda
en el archivo de configuración.

```mermaid
flowchart LR
    TUI[tui/] --> GB[gamebanana.py]
    TUI --> INS[installer.py]
    CLI[cli.py subórdenes] --> GB
    CLI --> INS
    TUI --> CFG[config.py]
    CLI --> CFG
    INS --> CFG
```

## Subórdenes para scripts (RF-14)

Además de las de configuración (ver más abajo). Opciones globales: `--game
NOMBRE`, `--mods-dir RUTA` y `--all` (buscar en todo FNF).

| Orden | Requisitos |
|-------|------------|
| `fnf-mod-fetch search <texto> [--page N]` | RF-01, RF-02 |
| `fnf-mod-fetch files <id>` | RF-03, RF-10 |
| `fnf-mod-fetch install <id> [--file N] [--force]` | RF-04, RF-05, RF-06, RNF-06 |
| `fnf-mod-fetch list` | RF-07 |
| `fnf-mod-fetch remove <nombre>` | RF-08 |

## Motores (RF-17, RF-18)

| Motor (`engine`) | Categoría de GameBanana | ID | Marca en la lista |
|------------------|-------------------------|----|-------------------|
| `psych` | Psych Mod Folders | 28367 | `[Psych]` |
| `vslice` | Base Game Mod Folders | 29202 | `[V-Slice]` |
| `codename` | Codename Mod Folders | 34764 | `[Codename]` |
| — | Executables | 3827 | `[EXE]` |

Los tres motores instalan igual: `mods/<NombreDelMod>/`, con la misma regla
para quitar carpetas sobrantes (ver Flujo de instalación). Los archivos de
metadatos de cada motor (`pack.json`, `_polymod_meta.json`) no son
documentación, así que su presencia detiene el aplanado de forma natural. La
tabla de motores vive en un único módulo (`engines.py`), de modo que añadir otro
motor es añadir una entrada.

Los resultados de búsqueda solo traen la subcategoría más profunda del mod
(por ejemplo «Psych Online Skins»). `engines.py` guarda los IDs de todas las
subcategorías de cada motor y, para las que se creen más adelante, reconoce el
sufijo del nombre: «(Psych)», «(Base)» o «(Codename)».

Alcance de búsqueda, que se alterna con la tecla `t`:

- **Motor del juego** (por defecto): `GET /apiv11/Mod/Index` con
  `_aFilters[Generic_Category]=<ID>` y `_aFilters[Generic_Name]=contains,<texto>`.
- **Todo FNF**: `GET /apiv11/Game/8694/Subfeed` (como ahora). Incluye mods
  antiguos de la categoría «Legacy», sin motor. Los mods de otro motor se marcan.

Al instalar, el motor del mod sale de `_aCategory` de `ProfilePage`. Si es
otro motor distinto del del juego activo, se pide confirmación (RF-18). Si es
de «Legacy» u «Other», se instala sin preguntar, porque no se sabe el motor.

## API de GameBanana

- Búsqueda por motor: `GET /apiv11/Mod/Index?_nPerpage=15&_nPage=N&_aFilters[Generic_Category]=ID[&_aFilters[Generic_Name]=contains,TEXTO]`.
- Búsqueda en todo FNF: `GET /apiv11/Game/8694/Subfeed?_nPage=N&_csvModelInclusions=Mod&_sName=TEXTO`.
  Campos usados en ambas: `_idRow`, `_sName`, `_aSubmitter._sName`, `_aRootCategory._sName`, `_sProfileUrl`.
- Datos y archivos del mod: `GET /apiv11/Mod/<id>/ProfilePage`.
  Campos usados: `_sName`, `_aCategory` (motor o `Executables`), `_aFiles[]._sFile`,
  `_nFilesize`, `_sDownloadUrl`, `_sMd5Checksum`, `_sAnalysisResult`.

## Configuración (RF-09, RF-15, RF-16)

Archivo `~/.config/fnf-mod-fetch/config.toml` (respeta `XDG_CONFIG_HOME`):

```toml
active = "Psych Online"
scope = "engine"            # engine | all

[[games]]
name = "Psych Online"
engine = "psych"
mods_dir = "/ruta/al/juego/mods"

[[games]]
name = "FNF oficial"
engine = "vslice"
mods_dir = "/otra/ruta/mods"
```

Para una ejecución concreta: `--game NOMBRE` elige otro juego configurado y
`--mods-dir RUTA` (o `FNF_MODS_DIR`) usa esa carpeta con el motor del juego
activo, o `psych` si no hay ninguno. Ninguno de los dos modifica el archivo.

**Valores predefinidos (RF-15).** Si no hay archivo de configuración, se buscan
carpetas `mods/` junto a un ejecutable conocido (`PsychEngine`, `PsychOnline`,
`Funkin`, `CodenameEngine` y sus `.exe`) hasta 3 niveles por debajo de
`~/Games`, `~/Applications`, `~/Descargas`, `~/Downloads` y
`~/.local/share/Steam/steamapps/common`. El motor se deduce del ejecutable. Si
no se encuentra nada, se propone `~/Games/fnf/mods` con motor `psych`. La
propuesta se muestra en un formulario editable; no se guarda hasta aceptar.

**Carpeta inexistente (RF-16).** Se comprueba al guardar un juego, al arrancar
y antes de instalar. Diálogo con tres opciones: *Crear carpeta*, *Elegir otra
ubicación* (vuelve al formulario) y *Cancelar*. En la línea de órdenes, la
misma pregunta por consola; sin terminal interactiva (scripts), error con
instrucciones y sin crear nada.

```mermaid
flowchart TD
    A[Arranque] --> B{Hay config.toml?}
    B -- No --> C[Detectar juegos instalados]
    C --> D[Formulario con valores propuestos]
    B -- Sí --> E[Juego activo]
    D --> F{Existe mods/?}
    E --> F
    F -- Sí --> G[Pantalla principal]
    F -- No --> H{Crear, elegir otra o cancelar}
    H -- Crear --> I[Crear carpeta] --> G
    H -- Elegir otra --> D
    H -- Cancelar --> J[Pantalla principal sin poder instalar]
```

**Pantalla Configuración** (tercera pestaña o tecla `c`): lista de juegos con
su motor, carpeta y estado (existe / no existe). Acciones: añadir, editar,
eliminar, marcar como activo y el alcance de búsqueda por defecto. En la
cabecera se ve siempre el juego activo y su motor.

**Línea de órdenes:**

| Orden | Uso |
|-------|-----|
| `fnf-mod-fetch config` | Mostrar juegos, activo y ruta del archivo |
| `fnf-mod-fetch config add NOMBRE --engine psych --mods-dir RUTA` | Añadir juego (pregunta si la carpeta no existe) |
| `fnf-mod-fetch config use NOMBRE` | Cambiar el juego activo |
| `fnf-mod-fetch config remove NOMBRE` | Quitar un juego de la configuración (no borra archivos) |
| `fnf-mod-fetch config detect` | Mostrar los juegos detectados |

## Flujo de instalación

```mermaid
flowchart TD
    A[install id] --> B[ProfilePage]
    B --> C{Hay archivos en GameBanana?}
    C -- No --> D[Mostrar URL del mod y salir]
    C -- Sí --> E{Ejecutable o no es .zip?}
    E -- Sí --> F[Avisar y salir sin instalar]
    E -- No --> E2{Motor distinto del juego activo?}
    E2 -- Sí --> E3[Pedir confirmación]
    E2 -- No --> M0{Existe la carpeta mods/?}
    E3 --> M0
    M0 -- No --> M1[Crear, elegir otra o cancelar]
    M0 -- Sí --> G{Existe mods/nombre?}
    M1 --> G
    G -- Sí, sin --force --> H[Pedir confirmación]
    G -- No --> I[Descargar a carpeta temporal en mods/]
    H --> I
    I --> J{MD5 correcto?}
    J -- No --> K[Error y borrar temporal]
    J -- Sí --> L[Validar rutas del zip y extraer]
    L --> M[Quitar carpetas sobrantes]
    M --> N[Mover a mods/nombre]
```

El nombre de la carpeta sale del nombre del mod, limpio de caracteres no
válidos. Se quitan carpetas envoltorio (una única carpeta que no es de
contenido, ignorando archivos de texto sueltos, que se conservan).

## Mods de la categoría Legacy (RF-19)

GameBanana guarda en «Legacy» (ID 43772, unos 53.000 mods) lo subido antes de
separar los motores. No indica el motor, pero muchos lo dicen en el nombre
(por ejemplo, 1.172 contienen «Psych»). Cada motor tiene palabras clave en
`engines.py`: `psych`; `v-slice`, `vslice`; `codename`.

Búsqueda por motor, página N:

1. Categoría del motor, página N (como en 0.2.0).
2. Legacy, página N:
   - Sin texto: `Generic_Name=contains,<palabra clave>`.
   - Con texto: `Generic_Name=contains,<texto>` y se quedan solo los que
     contienen una palabra clave en el nombre. La API solo admite un filtro de
     nombre por petición, así que el filtro por motor se aplica aquí.
3. Juegos completos (categoría Executables, ID 3827) con el mismo texto,
   página N: funcionan solos, sea cual sea el motor (RF-20).
4. Se muestran los del motor, después los juegos completos (`[EXE]`) y por
   último los de Legacy (`[Legacy]`), sin repetidos. Hay más páginas si
   cualquiera de las fuentes las tiene. Son tres peticiones por página.

Los IDs de Legacy y sus subcategorías están en `engines.py`; en «todo FNF»
también se marcan `[Legacy]`. Instalar uno no pide confirmación de motor, pero
su ficha avisa: «Mod antiguo: puede sustituir archivos del juego base en vez
de ser una carpeta de mod; si no aparece en el menú Mods, instálalo a mano».

## Juegos completos (RF-20 a RF-25)

Los mods de la categoría Executables (por ejemplo Vs. Sonic.exe) son juegos
enteros. Se instalan en la **carpeta de juegos**, por defecto `~/Games/FNF`,
en `config.toml`:

```toml
games_dir = "/home/usuario/Games/FNF"
```

Si la clave no existe, la primera instalación de un juego completo muestra un
formulario con `~/Games/FNF` propuesto; luego el aviso de carpeta inexistente
de RF-16 si hace falta. Se edita desde Configuración o con
`fnf-mod-fetch config games-dir RUTA [--create]`.

```mermaid
flowchart TD
    A[Instalar mod Executables] --> B{Carpeta de juegos configurada?}
    B -- No --> C[Formulario con ~/Games/FNF] --> D
    B -- Sí --> D{Existe?}
    D -- No --> E[Crear, elegir otra o cancelar]
    D -- Sí --> F{Varios archivos?}
    E --> F
    F -- Sí --> G[Elegir archivo, con su descripción]
    F -- No --> H{Análisis distinto de ok?}
    G --> H
    H -- Sí --> I[Confirmar]
    H -- No --> J[Descargar y verificar MD5]
    I --> J
    J --> K[Extraer en carpeta de juegos/nombre]
    K --> L[Buscar ejecutables, chmod +x a los de Linux]
    L --> M[Mostrar cómo abrirlo]
```

- La extracción usa las mismas comprobaciones de seguridad que los mods
  (rutas, enlaces) y quita carpetas envoltorio, pero no rechaza `.exe`.
- Ejecutables: `.exe` (Windows), y ELF de Linux detectados por su cabecera, o
  `.x86_64`/`.AppImage`. Los de Linux reciben `chmod +x`.
- Mensaje final para `.exe`: ruta del ejecutable y pasos para Steam («Añadir
  un juego que no es de Steam» y activar Proton en Propiedades →
  Compatibilidad) o Lutris. No se toca `shortcuts.vdf` ni la configuración de
  Steam.
- `.fnf-mod-fetch.json` en la carpeta del juego, igual que en los mods.

**Interfaz:** nueva pestaña **Juegos completos**, con la lista de la carpeta de
juegos (Supr elimina con confirmación; Enter muestra los ejecutables y los
pasos). En la búsqueda, `[EXE]` se mantiene; Enter sobre un `[EXE]` sigue el
flujo de arriba en lugar de mostrar el aviso de 0.2.0.

**Línea de órdenes:** `install` detecta la categoría y usa la carpeta de juegos;
`list --games` y `remove --games NOMBRE`; `config games-dir RUTA [--create]`.

## Archivos .rar y .7z (RF-26)

`archives.py` elige herramienta según el formato, por este orden:

| Formato | Orden |
|---------|-------|
| `.rar` | `unrar`, `unar`, `7zz`, `7z`, `7za`, `bsdtar` |
| `.7z` | `7zz`, `7z`, `7za`, `unar`, `bsdtar` |

Para `.rar` van primero `unrar` y `unar` porque algunas compilaciones de 7-Zip
no abren RAR (comprobado con el paquete `7zip` de Fedora y un RAR5 real). Con
cada herramienta se lista primero el contenido para validar las rutas (mismas
reglas que con zip) y después se extrae. Si una herramienta no puede leer el
archivo, se borra lo que haya extraído y se prueba la siguiente; un nombre
peligroso detiene la extracción sin probar más. Tras extraer se revisa el
árbol: ningún enlace simbólico ni nada fuera de la carpeta.

Que haya herramienta se comprueba **antes de descargar** (`can_extract`). Sin
herramienta: mensaje con el paquete a instalar (`unrar` o `unar` para RAR;
`7zip`, `p7zip` o `unar` para 7z) y no se descarga nada.

## Distribución (RNF-09, RNF-10)

Textual y sus dependencias son Python puro (sin el extra `syntax`), así que se
pueden empaquetar sin compilar nada. En cada versión se publican dos archivos:

| Archivo | Qué contiene | Requisito en el equipo | Tamaño aprox. |
|---------|--------------|------------------------|---------------|
| `fnf-mod-fetch.pyz` | Código y dependencias en un zipapp (generado con `shiv` o `zipapp`) | `python3` 3.10+, presente en casi todas las distribuciones | 3–5 MB |
| `fnf-mod-fetch` (binario) | Lo anterior más un intérprete de Python (PyInstaller, modo un solo archivo) | Nada | 15–25 MB |

Uso para el usuario: descargar, `chmod +x` y ejecutar. Para quien lo prefiera,
también se puede instalar con `pipx install` o `uv tool install`.

Para desarrollo se usa `uv` con `uv.lock`, de modo que las versiones de las
dependencias quedan fijadas y los dos archivos se generan con las mismas.

Un flujo de GitHub Actions, al crear una etiqueta `vX.Y.Z`:

```mermaid
flowchart LR
    T[Etiqueta vX.Y.Z] --> P[Pruebas]
    P --> Z[Generar .pyz]
    P --> B[Generar binario con PyInstaller]
    Z --> R[Release con ambos archivos y SHA256]
    B --> R
```

El binario usa el Python que gestiona `uv` (python-build-standalone) y el
cargador de PyInstaller, ambos compilados para una glibc antigua, así que no
hace falta una imagen manylinux. Comprobado: un binario generado en Fedora
arranca en Debian 12 sin Python instalado. El flujo de versión lo verifica en
cada release (`debian:12-slim` para el binario, `python:3.10-slim` para el
`.pyz`).

El script `scripts/build.sh` genera ambos archivos y `SHA256SUMS`, en local o
en CI.

## Pruebas

- Unitarias: normalización de carpetas, nombre de carpeta, validación de rutas
  del zip, filtro de ejecutables, lectura y escritura de varios juegos,
  prioridad de `--game`/`--mods-dir`, detección de juegos en un árbol de
  carpetas falso, motor de un mod a partir de su categoría.
- HTTP simulado: parseo de búsqueda y de DownloadPage con respuestas guardadas.
- Interfaz: pruebas con `App.run_test()` de Textual (búsqueda, selección,
  instalación y eliminación con la API simulada; primer arranque con valores
  propuestos; carpeta inexistente con las tres opciones; cambio de juego y de
  alcance; confirmación al instalar un mod de otro motor).
- Integración: instalación completa con un zip generado en la prueba y servidor
  HTTP local.
- Distribución: arrancar el `.pyz` y el binario en un contenedor limpio sin
  dependencias instaladas y ejecutar `--version` y `search`.
- Extremo a extremo manual: buscar e instalar un mod real y comprobar que
  aparece en el menú Mods de Psych Online.
