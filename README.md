# fnf-mod-fetch

Busca, descarga e instala mods de Friday Night Funkin' desde
[GameBanana](https://gamebanana.com/games/8694) en la carpeta `mods/` de tu
juego, desde la terminal. Motores soportados:

| Motor | Categoría de GameBanana |
|-------|-------------------------|
| Psych Engine / Psych Online | Psych Mod Folders |
| V-Slice (FNF oficial) | Base Game Mod Folders |
| Codename Engine | Codename Mod Folders |

Surge porque el descargador integrado de Psych Online falla en Linux
(`Invalid char 0 at position 0`) aunque la API de GameBanana funciona.

## Descarga

En la página de [Releases](https://github.com/SrSpooderman/fnf_mod_fetch_cli/releases)
hay dos archivos. Ninguno necesita instalar dependencias:

| Archivo | Necesita |
|---------|----------|
| `fnf-mod-fetch` | Nada (incluye Python) |
| `fnf-mod-fetch.pyz` | `python3` 3.10 o superior |

```sh
chmod +x fnf-mod-fetch
./fnf-mod-fetch
```

El `.pyz` descomprime sus dependencias la primera vez en `~/.shiv/`.

También se puede instalar con `pipx install git+https://github.com/SrSpooderman/fnf_mod_fetch_cli`
o `uv tool install git+https://github.com/SrSpooderman/fnf_mod_fetch_cli`.

## Uso

Sin argumentos se abre la interfaz interactiva. La primera vez busca juegos
instalados (en `~/Games`, `~/Applications`, Descargas y la carpeta de Steam) y
propone la configuración en un formulario editable. Si no encuentra ninguno,
propone `~/Games/fnf/mods` con Psych Engine.

| Tecla | Acción |
|-------|--------|
| `/` | Buscar |
| `↑` `↓` | Moverse por los resultados |
| `Enter` | Instalar el mod (o elegir archivo si tiene varios) |
| `←` `→` | Página anterior / siguiente |
| `t` | Buscar solo en el motor del juego / en todo FNF |
| `g` | Cambiar de juego activo |
| `c` | Configuración: añadir, editar, activar o quitar juegos |
| `o` | Abrir la página del mod en el navegador |
| `Supr` | En Instalados, eliminar el mod; en Juegos completos, el juego; en Configuración, quitar el juego |
| `q` | Salir |

Por defecto solo se buscan mods del motor del juego activo. En «todo FNF»
aparecen también mods antiguos sin motor asignado, y los de otro motor salen
marcados (`[V-Slice]`, `[Codename]`…). `[EXE]` marca juegos completos (por
ejemplo, Vs. Sonic.exe): no se instalan como mod. `✓` marca los instalados.

La búsqueda por motor incluye también:

- **Juegos completos** (`[EXE]`, por ejemplo Vs. Sonic.exe): funcionan solos.
  Se instalan en la carpeta de juegos (por defecto se propone `~/Games/FNF`),
  cada uno en su carpeta, y al terminar se indica qué ejecutable abrir. Para un
  `.exe` se explica cómo añadirlo a Steam con Proton o a Lutris. Se gestionan
  en la pestaña **Juegos completos**.
- **Mods antiguos** (`[Legacy]`): subidos antes de que GameBanana separase los
  motores y que mencionan el motor en el nombre. Algunos sustituyen archivos
  del juego base y hay que instalarlos a mano.

Instalar un mod de otro motor, o un archivo cuyo análisis de GameBanana no
es «ok», pide confirmación. Después de instalar un mod, actívalo en el menú
**Mods** del juego.

### Carpeta de mods

Si la carpeta `mods/` de un juego no existe, la herramienta avisa y deja
elegir entre crearla, indicar otra ubicación o cancelar. Nunca la crea sin
preguntar.

### Configuración

Se guarda en `~/.config/fnf-mod-fetch/config.toml` y se puede editar desde la
interfaz, con órdenes o a mano:

```toml
active = "Psych Online"
scope = "engine"            # engine | all

[[games]]
name = "Psych Online"
engine = "psych"            # psych | vslice | codename
mods_dir = "/ruta/al/juego/mods"
```

```sh
fnf-mod-fetch config                     # ver juegos y juego activo
fnf-mod-fetch config detect              # juegos encontrados en el equipo
fnf-mod-fetch config add "Psych Online" --engine psych --mods-dir /ruta/mods
fnf-mod-fetch config use "Psych Online"
fnf-mod-fetch config remove "Psych Online"   # no borra archivos
fnf-mod-fetch config scope all
fnf-mod-fetch config games-dir ~/Games/FNF --create   # carpeta de juegos completos
```

Para una sola ejecución, sin cambiar la configuración: `--game NOMBRE` o
`--mods-dir RUTA` (también la variable `FNF_MODS_DIR`).

### Órdenes para scripts

```sh
fnf-mod-fetch search sonic --page 2      # del motor del juego activo
fnf-mod-fetch search sonic --all         # en todo FNF
fnf-mod-fetch files 123456
fnf-mod-fetch install 123456 --file 1    # -y acepta las confirmaciones
fnf-mod-fetch list                       # --games para los juegos completos
fnf-mod-fetch remove "Nombre del mod"    # --games para un juego completo
```

Sin terminal interactiva, si la carpeta no existe se termina con un error y no
se crea nada (`config add` admite `--create`).

## Qué hace al instalar

1. Descarga el archivo a una carpeta temporal junto al destino y comprueba su
   suma MD5 con la que publica GameBanana.
2. Rechaza archivos con rutas peligrosas (`..`, rutas absolutas, enlaces). En
   `mods/` rechaza además los que contienen un `.exe` (eso es un juego completo).
3. Quita carpetas intermedias sobrantes (`Mod/`, `mods/Mod/`) para que el
   contenido quede en `mods/<nombre>/`.
4. Guarda `.fnf-mod-fetch.json` en la carpeta del mod para reconocerlo después.

## Limitaciones

- Motores: Psych, V-Slice y Codename. No incluye la carpeta `addons/` de
  Codename.
- Archivos `.zip`, `.rar` y `.7z` alojados en GameBanana. Para `.rar` y `.7z`
  hace falta `unrar`, `unar` o 7-Zip en el sistema. Los enlaces a Google Drive
  o MEGA se descargan a mano desde la página del mod.
- No añade los juegos completos a Steam ni a Lutris: explica cómo hacerlo.
- No incluye el modo online de Psych Online.

## Desarrollo

```sh
uv sync
uv run pytest
uv run fnf-mod-fetch
./scripts/build.sh      # genera dist/fnf-mod-fetch.pyz y dist/fnf-mod-fetch
```

Las versiones se publican creando una etiqueta `vX.Y.Z` que coincida con
`fnf_mod_fetch/__init__.py`; GitHub Actions genera y sube los archivos.

La documentación de requisitos y diseño está en [`docs/`](docs/).

## Licencia

MIT. No está afiliado a GameBanana ni a los autores de Friday Night Funkin' o
Psych Engine.
