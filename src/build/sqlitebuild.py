"""Piezas comunes de la construcción de las bases de datos SQLite de Kotoba.

Todas las fuentes se construyen igual: en un fichero temporal vecino que solo reemplaza a la base anterior
cuando termina sin errores, y con una tabla `meta` que guarda la procedencia de los datos.
"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from kotoba import __version__
from kotoba.build.download import Manifest
from kotoba.build.sources import JMDICT, Source


@dataclass(frozen=True)
class BuildStats:
    """Qué contiene la base construida. Cada fuente da su sentido a los contadores:

    - JMdict y JMnedict: entradas, formas escritas (`kanji_forms`), lecturas, sentidos y glosas.
    - KANJIDIC2: caracteres (`entries`), lecturas, grupos de lecturas y significados (`senses` y `glosses`).
    """

    entries: int
    kanji_forms: int
    readings: int
    senses: int
    glosses: int
    seconds: float


@contextmanager
def create_database(database_path: Path) -> Iterator[sqlite3.Connection]:
    """Abre una conexión sobre un fichero temporal y lo mueve a `database_path` al salir sin errores.

    Una construcción fallida no deja una base a medias ni destruye la anterior.
    """
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = database_path.with_name(database_path.name + ".part")
    temporary.unlink(missing_ok=True)
    connection = sqlite3.connect(temporary)
    try:
        connection.execute("PRAGMA journal_mode = OFF")
        connection.execute("PRAGMA synchronous = OFF")
        connection.execute("PRAGMA temp_store = MEMORY")
        yield connection
        connection.close()
        os.replace(temporary, database_path)
    except BaseException:
        connection.close()
        temporary.unlink(missing_ok=True)
        raise


def source_meta(
    source: Source,
    *,
    schema_version: int,
    languages: list[str] | None,
    entry_count: int,
    created: str | None,
    manifest: Manifest | None,
) -> dict[str, str]:
    """Contenido de la tabla `meta`: versión, procedencia del fichero y atribución de la fuente."""
    meta = {
        "schema_version": str(schema_version),
        "kotoba_version": __version__,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "languages": ",".join(languages) if languages is not None else "all",
        "entry_count": str(entry_count),
        "attribution": source.attribution,
    }
    if source.key != JMDICT.key:
        # Las bases de palabras anteriores no tienen esta clave y se leen como `jmdict`.
        meta["source"] = source.key
    if created is not None:
        meta[f"{source.key}_created"] = created
    if manifest is not None:
        meta.update(
            {
                f"{source.key}_url": manifest.url,
                f"{source.key}_sha256": manifest.sha256,
                f"{source.key}_size": str(manifest.size),
                f"{source.key}_downloaded_at": manifest.downloaded_at,
            }
        )
        if manifest.last_modified is not None:
            meta[f"{source.key}_last_modified"] = manifest.last_modified
    return meta


def write_meta(connection: sqlite3.Connection, meta: dict[str, str]) -> None:
    connection.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", sorted(meta.items()))
