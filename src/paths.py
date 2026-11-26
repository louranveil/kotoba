"""Ubicación de los datos locales de Kotoba (ficheros descargados y base de datos).

La carpeta de datos se elige, por orden de prioridad, con un argumento explícito, con la variable de
entorno `KOTOBA_DATA_DIR` o con el directorio de datos de usuario de cada sistema. Queda siempre fuera
del repositorio: los datos de EDRDG no se distribuyen con el código.
"""

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from kotoba.build.sources import JMDICT, Source

ENV_DATA_DIR = "KOTOBA_DATA_DIR"


def default_data_dir(
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    """Carpeta de datos por defecto. Los parámetros existen para poder probar cada sistema."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path.home() if home is None else home

    override = environ.get(ENV_DATA_DIR)
    if override:
        return Path(override).expanduser()
    if platform == "win32":
        base = Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    elif platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return base / "kotoba"


def resolve_data_dir(explicit: str | Path | None = None) -> Path:
    """Carpeta de datos efectiva: el argumento explícito si se da, y si no la de por defecto."""
    if explicit:
        return Path(explicit).expanduser()
    return default_data_dir()


def downloads_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "downloads"


def database_path(data_dir: Path, source: Source = JMDICT) -> Path:
    """Fichero SQLite de una fuente: `kotoba.sqlite` para las palabras y `names.sqlite` para los nombres."""
    return Path(data_dir) / source.database_name
