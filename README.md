# fnf-mod-fetch

Busca, descarga e instala mods de Friday Night Funkin' desde
[GameBanana](https://gamebanana.com/games/8694) en la carpeta `mods/` de
Psych Engine o Psych Online, desde la terminal.

Surge porque el descargador integrado de Psych Online falla en Linux
(`Invalid char 0 at position 0`) aunque la API de GameBanana funciona.

## Descarga

En la página de [Releases](https://github.com/SrSpooderman/fnf-mod-fetch/releases)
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

También se puede instalar con `pipx install git+https://github.com/SrSpooderman/fnf-mod-fetch`
o `uv tool install git+https://github.com/SrSpooderman/fnf-mod-fetch`.

## Uso

Sin argumentos se abre la interfaz interactiva. La primera vez pide la ruta de
la carpeta `mods/` del juego (la que está junto al ejecutable).

| Tecla | Acción |
|-------|--------|
| `/` | Buscar |
| `↑` `↓` | Moverse por los resultados |
| `Enter` | Instalar el mod (o elegir archivo si tiene varios) |
| `←` `→` | Página anterior / siguiente |
| `o` | Abrir la página del mod en el navegador |
| `m` | Cambiar la carpeta de mods |
| `Supr` | En la pestaña Instalados, eliminar el mod |
| `q` | Salir |

En la lista, `✓` marca los mods instalados y `[EXE]` los que son juegos
completos (por ejemplo, Vs. Sonic.exe): esos no se instalan como mod, se
descargan desde su página y se ejecutan aparte.

Después de instalar, activa el mod en el menú **Mods** del juego.

### Órdenes para scripts

```sh
fnf-mod-fetch search sonic --page 2
fnf-mod-fetch files 123456
fnf-mod-fetch install 123456 --file 1
fnf-mod-fetch list
fnf-mod-fetch remove "Nombre del mod"
```

### Carpeta de mods

Se toma, por este orden, de `--mods-dir RUTA`, de la variable `FNF_MODS_DIR`
o de `~/.config/fnf-mod-fetch/config.toml`:

```toml
mods_dir = "/ruta/al/juego/mods"
```

## Qué hace al instalar

1. Descarga el archivo a una carpeta temporal dentro de `mods/` y comprueba su
   suma MD5 con la que publica GameBanana.
2. Rechaza zips con rutas peligrosas (`..`, rutas absolutas, enlaces) o que
   contienen un `.exe`.
3. Quita carpetas intermedias sobrantes (`Mod/`, `mods/Mod/`) para que el
   contenido quede en `mods/<nombre>/`.
4. Guarda `.fnf-mod-fetch.json` en la carpeta del mod para reconocerlo después.

## Limitaciones

- Solo archivos `.zip` alojados en GameBanana. Los `.rar`, `.7z` y los enlaces
  a Google Drive o MEGA se descargan a mano desde la página del mod.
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
