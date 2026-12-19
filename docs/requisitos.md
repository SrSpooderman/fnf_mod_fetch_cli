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
| RF-06 | Avisar antes de instalar cuando el mod es de la categoría de ejecutables (juegos completos) o el archivo no es un `.zip`, sin instalarlo como mod. |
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

- Formatos `.rar` y `.7z` (se informa y se deja el archivo descargado).
- Descargas desde Google Drive, MEGA u otros servicios externos.
- Modo online de Psych Online e interfaz gráfica de escritorio.
- Otros motores además de Psych, V-Slice y Codename (se pueden añadir después).
- Carpeta `addons/` de Codename Engine.
- Mods que son ejecutables independientes (Indie Cross, Vs. Sonic.exe…).
