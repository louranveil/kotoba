"""Flujo completo de `kotoba build`: descargar JMdict y construir la base de datos local.

Este módulo reúne la lógica para que cualquier adaptador (CLI, MCP, API) la reutilice sin duplicarla.
"""

import hashlib
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from kotoba import paths
from kotoba.build import database, download
from kotoba.build.sources import JMDICT_URL
from kotoba.core import schema

Log = Callable[[str], None]


@dataclass(frozen=True)
class BuildResult:
    database: Path
    rebuilt: bool
    downloaded: bool
    stats: database.BuildStats | None
    manifest: download.Manifest


def local_manifest(path: Path) -> download.Manifest:
    """Manifiesto de un fichero que ya estaba en disco, con su SHA-256 y su tamaño reales."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return download.Manifest(
        url=Path(path).resolve().as_uri(),
        filename=Path(path).name,
        sha256=digest.hexdigest(),
        size=size,
        last_modified=None,
        etag=None,
        downloaded_at=now,
        checked_at=now,
    )


def _languages_label(languages: Iterable[str] | None) -> str:
    return ",".join(sorted(set(languages))) if languages is not None else "all"


def is_current(database_path: Path, manifest: download.Manifest, languages: Iterable[str] | None) -> bool:
    """Indica si la base ya existe y se construyó con este mismo fichero, idiomas y esquema."""
    if not database_path.is_file():
        return False
    try:
        connection = sqlite3.connect(f"{database_path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.DatabaseError:
        return False
    try:
        meta = dict(connection.execute("SELECT key, value FROM meta"))
    except sqlite3.DatabaseError:
        return False
    finally:
        connection.close()
    return (
        meta.get("schema_version") == str(schema.SCHEMA_VERSION)
        and meta.get("jmdict_sha256") == manifest.sha256
        and meta.get("languages") == _languages_label(languages)
    )


def build_dictionary(
    data_dir: Path,
    *,
    refresh: bool = False,
    force: bool = False,
    languages: Iterable[str] | None = None,
    jmdict_file: Path | None = None,
    log: Log = lambda message: None,
    progress: Callable[[int], None] | None = None,
) -> BuildResult:
    """Deja en `data_dir` una base de datos actualizada.

    - Sin `refresh`, se reutiliza el JMdict ya descargado y solo se descarga la primera vez.
    - Con `refresh`, se pregunta a EDRDG si el fichero cambió y solo se descarga si es así.
    - Si la base ya corresponde al mismo fichero e idiomas, no se reconstruye salvo con `force`.
    - `jmdict_file` usa un fichero local en lugar de descargar (sin red).
    """
    languages = sorted(set(languages)) if languages is not None else None
    database_path = paths.database_path(data_dir)

    if jmdict_file is not None:
        source = Path(jmdict_file)
        manifest = local_manifest(source)
        downloaded = False
        log(f"Using local file {source}")
    else:
        result = download.fetch(JMDICT_URL, paths.downloads_dir(data_dir), refresh=refresh)
        source, manifest, downloaded = result.path, result.manifest, result.changed
        if downloaded:
            log(f"Downloaded {JMDICT_URL} ({manifest.size / 1e6:.1f} MB)")
        elif refresh:
            log("JMdict has not changed on the server")
        else:
            log(f"Using the downloaded file {source.name} (use --refresh to check for updates)")

    if not force and is_current(database_path, manifest, languages):
        log("The database is already up to date")
        return BuildResult(database_path, rebuilt=False, downloaded=downloaded, stats=None, manifest=manifest)

    log("Building the database...")
    stats = database.build_database(
        database_path, source, manifest=manifest, languages=languages, progress=progress
    )
    log(
        f"Built {database_path}: {stats.entries} entries, {stats.senses} senses, "
        f"{stats.glosses} glosses in {stats.seconds:.0f} s"
    )
    return BuildResult(database_path, rebuilt=True, downloaded=downloaded, stats=stats, manifest=manifest)
