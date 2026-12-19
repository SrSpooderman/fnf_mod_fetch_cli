# Requisitos — fnf-mod-fetch

Herramienta de terminal, con interfaz interactiva, para buscar, descargar e
instalar mods de Friday Night Funkin' desde GameBanana en la carpeta `mods/` de
un juego: Psych Engine (y Psych Online), V-Slice (FNF oficial) o Codename Engine.

## Versiones

- **0.1.0**: RF-01 a RF-14 y RNF-01 a RNF-10, solo para Psych Engine. RF-09
  limitado a una carpeta de mods (`--mods-dir`, `FNF_MODS_DIR` o `mods_dir` en
  `config.toml`).
- **0.2.0**: varios motores (Psych, V-Slice, Codename), RF-09 con varios
  juegos y RF-15 a RF-18.
- **0.3.0**: mods de la categoría Legacy (RF-19), juegos completos fuera del
  juego (RF-20 a RF-25) y archivos `.rar`/`.7z` (RF-26).

## Contexto

El descargador integrado de Psych Online recibe respuestas vacías de la API de
GameBanana en Linux (`Invalid char 0 at position 0`), aunque la API responde con
normalidad a otros clientes. La fuente alternativa del juego depende de un
servidor propio que no siempre está disponible.

## Requisitos funcionales

| ID | Requisito |
|----|-----------|
| RF-01 | Buscar mods de FNF en GameBanana por texto, con paginación. |
| RF-02 | Mostrar por cada resultado: ID, nombre, autor, categoría y URL. |
| RF-03 | Mostrar los archivos descargables de un mod: nombre, tamaño y resultado del análisis de GameBanana. |
| RF-04 | Descargar un archivo de un mod y verificar su MD5. |
| RF-05 | Extraer archivos `.zip` en `mods/<nombre>/`, quitando un nivel de carpeta sobrante cuando el contenido viene anidado. |
| RF-06 | Avisar antes de instalar cuando el mod es de la categoría de ejecutables (juegos completos) o el archivo no es un `.zip`, sin instalarlo como mod. Desde 0.3.0 los juegos completos se instalan según RF-20 y los `.rar`/`.7z` según RF-26. |
| RF-07 | Listar los mods instalados en la carpeta `mods/`. |
| RF-08 | Eliminar un mod instalado, con confirmación. |
| RF-09 | Configurar uno o varios juegos (nombre, motor y carpeta `mods/`), con uno activo. Se editan desde la interfaz (pantalla Configuración) y desde la línea de órdenes; `--game` y `--mods-dir` permiten cambiarlo para una ejecución. |
| RF-10 | Si un mod no tiene archivos alojados en GameBanana (por ejemplo, enlaces externos), mostrar la URL del mod para descargarlo a mano. |
| RF-11 | Interfaz interactiva en terminal como modo principal: buscar, recorrer resultados, ver detalles e instalar o eliminar con teclado o ratón, sin escribir IDs. |
| RF-12 | Mostrar el progreso de la descarga. |
| RF-13 | Marcar en la lista los mods ya instalados y los que son ejecutables. |
| RF-14 | Subórdenes no interactivas (`search`, `files`, `install`, `list`, `remove`) para uso en scripts. |
| RF-15 | Valores predefinidos: en el primer arranque se propone un juego con motor Psych y la carpeta `mods/` detectada en ubicaciones habituales; si no se detecta ninguna, se propone una ruta por defecto. El usuario puede aceptarla o cambiarla. |
| RF-16 | Si la carpeta `mods/` configurada no existe (al configurarla, al arrancar o al instalar), avisar y ofrecer: crearla, elegir otra ubicación o cancelar. Nunca se crea sin confirmación. |
| RF-17 | Por defecto la búsqueda se limita a la categoría de GameBanana del motor del juego activo. Opción para buscar en todo FNF (incluye mods antiguos sin motor asignado); ahí se marcan los mods de otro motor. |
| RF-18 | Instalar un mod de otro motor que el del juego activo pide confirmación explicando que puede no funcionar. |
| RF-19 | La búsqueda por motor incluye también los mods de la categoría antigua «Legacy» que mencionan el motor en su nombre (por ejemplo «Psych»). Se muestran marcados como `[Legacy]` y su ficha avisa de que pueden necesitar instalación manual. |
| RF-20 | Instalar mods que son juegos completos (categoría Executables) en una carpeta de juegos, fuera de la carpeta `mods/`, cada uno en `<carpeta de juegos>/<nombre>/`. La búsqueda por motor los incluye, marcados `[EXE]`, porque funcionan solos sea cual sea el motor. |
| RF-21 | La carpeta de juegos es configurable (interfaz y línea de órdenes). Se propone `~/Games/FNF`; si no existe, mismo aviso que RF-16 (crear, elegir otra o cancelar). |
| RF-22 | Si un juego completo tiene varios archivos, el usuario elige cuál; se muestra la descripción de cada archivo, que suele indicar la plataforma (Windows, Linux, Android…). |
| RF-23 | Tras instalar un juego completo, mostrar los ejecutables encontrados. Los de Linux quedan con permiso de ejecución. Para los `.exe` se explica cómo abrirlos con Steam (Proton) o Lutris; no se modifica la configuración de Steam. |
| RF-24 | Listar los juegos completos instalados y eliminarlos con confirmación. |
| RF-25 | Avisar antes de instalar un archivo cuyo análisis de GameBanana no sea «ok». |
| RF-26 | Extraer archivos `.rar` y `.7z` (mods y juegos completos) con una herramienta del sistema si está disponible (`unrar`, `unar`, `7zz`, `7z`, `7za` o `bsdtar`). Si no hay ninguna, se informa de qué instalar antes de descargar nada. |

## Requisitos no funcionales

| ID | Requisito |
|----|-----------|
| RNF-01 | Python 3.10 o superior. Única dependencia externa: Textual (interfaz). El cliente de la API y el instalador usan solo la biblioteca estándar. |
| RNF-02 | Funciona en Linux; sin código específico de una distribución. |
| RNF-03 | User-Agent propio identificando la herramienta; sin datos del usuario. |
| RNF-04 | Peticiones secuenciales y con tiempo de espera; sin descargas en paralelo. |
| RNF-05 | Extracción segura: rechazar rutas absolutas o con `..` dentro del zip. |
| RNF-06 | No sobrescribir un mod existente sin confirmación. |
| RNF-07 | El repositorio no contiene rutas personales, credenciales ni datos de infraestructura. Licencia MIT. |
| RNF-08 | Las operaciones de red no bloquean la interfaz. |
| RNF-09 | El usuario final no instala dependencias: se distribuye como un archivo ejecutable que ya las incluye. |
| RNF-10 | Los archivos de distribución se generan automáticamente en cada versión, de forma reproducible. |

## Fuera de alcance

- Descargas desde Google Drive, MEGA u otros servicios externos.
- Modo online de Psych Online e interfaz gráfica de escritorio.
- Otros motores además de Psych, V-Slice y Codename (se pueden añadir después).
- Carpeta `addons/` de Codename Engine.
- Añadir juegos completos a Steam o Lutris automáticamente (solo se explica cómo).
- Formatos distintos de `.zip`, `.rar` y `.7z`.
