"""Construcción de una base de datos SQLite a partir de un fichero de EDRDG (JMdict o JMnedict)."""

import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from kotoba import __version__
from kotoba.build import jmdict, jmnedict
from kotoba.build.download import Manifest
from kotoba.build.sources import JMDICT, JMNEDICT, Source
from kotoba.core import schema
from kotoba.core.kana import normalize_reading

_PROGRESS_EVERY = 10_000

# Cada fuente aporta un lector que produce los mismos objetos `Entry`.
_READERS = {JMDICT.key: jmdict, JMNEDICT.key: jmnedict}


@dataclass(frozen=True)
class BuildStats:
    entries: int
    kanji_forms: int
    readings: int
    senses: int
    glosses: int
    seconds: float


def _join(codes: Iterable[str]) -> str:
    return " ".join(codes)


def _json(values) -> str:
    return json.dumps(list(values), ensure_ascii=False)


def _loan_source_json(sources: Iterable[jmdict.LoanSource]) -> str:
    return json.dumps(
        [
            {"language": source.language, "text": source.text, "wasei": source.wasei, "type": source.type}
            for source in sources
        ],
        ensure_ascii=False,
    )


def build_database(
    database_path: Path,
    source_path: Path,
    *,
    source: Source = JMDICT,
    manifest: Manifest | None = None,
    languages: Iterable[str] | None = None,
    progress: Callable[[int], None] | None = None,
) -> BuildStats:
    """Crea `database_path` con el contenido de `source_path`, un fichero de la fuente `source`.

    La base se construye en un fichero temporal vecino y solo reemplaza a la anterior al terminar sin
    errores: una construcción fallida no deja una base a medias. `manifest` (de `download.fetch`)
    aporta la procedencia del fichero, y `languages` limita las glosas a esos códigos ISO 639-2.
    """
    started = time.perf_counter()
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = database_path.with_name(database_path.name + ".part")
    temporary.unlink(missing_ok=True)
    wanted = sorted(set(languages)) if languages is not None else None

    reader = _READERS[source.key]
    header = reader.read_header(source_path)
    connection = sqlite3.connect(temporary)
    try:
        connection.execute("PRAGMA journal_mode = OFF")
        connection.execute("PRAGMA synchronous = OFF")
        connection.execute("PRAGMA temp_store = MEMORY")
        connection.executescript(schema.SCHEMA)
        connection.executemany(
            "INSERT INTO tag (code, description) VALUES (?, ?)", sorted(header.tags.items())
        )

        counts = {"entries": 0, "kanji": 0, "readings": 0, "senses": 0, "glosses": 0}
        sense_id = 0
        with connection:
            for entry in reader.read_entries(source_path, header, languages=wanted):
                connection.execute(
                    "INSERT INTO entry (id, common, pos) VALUES (?, ?, ?)",
                    (entry.id, int(entry.common), _join(entry.pos)),
                )
                connection.executemany(
                    "INSERT INTO kanji (entry_id, position, text, info, priority, common)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (entry.id, position, item.text, _join(item.info), _join(item.priority), int(item.common))
                        for position, item in enumerate(entry.kanji)
                    ],
                )
                connection.executemany(
                    "INSERT INTO reading (entry_id, position, text, norm, no_kanji, restrictions,"
                    " info, priority, common) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            entry.id,
                            position,
                            item.text,
                            normalize_reading(item.text),
                            int(item.no_kanji),
                            _json(item.restrictions),
                            _join(item.info),
                            _join(item.priority),
                            int(item.common),
                        )
                        for position, item in enumerate(entry.readings)
                    ],
                )
                language_counts: dict[str, int] = {}
                for position, sense in enumerate(entry.senses):
                    sense_id += 1
                    language_position = language_counts.get(sense.language, 0)
                    language_counts[sense.language] = language_position + 1
                    connection.execute(
                        "INSERT INTO sense (id, entry_id, position, language_position, language, pos,"
                        " field, misc, dialect, notes, restrict_kanji, restrict_reading, xrefs,"
                        " antonyms, loan_sources)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            sense_id,
                            entry.id,
                            position,
                            language_position,
                            sense.language,
                            _join(sense.pos),
                            _join(sense.field),
                            _join(sense.misc),
                            _join(sense.dialect),
                            _json(sense.notes),
                            _json(sense.restrict_kanji),
                            _json(sense.restrict_reading),
                            _json(sense.xrefs),
                            _json(sense.antonyms),
                            _loan_source_json(sense.loan_sources),
                        ),
                    )
                    connection.executemany(
                        "INSERT INTO gloss (sense_id, position, language, text, type)"
                        " VALUES (?, ?, ?, ?, ?)",
                        [
                            (sense_id, index, gloss.language, gloss.text, gloss.type)
                            for index, gloss in enumerate(sense.glosses)
                        ],
                    )
                    counts["glosses"] += len(sense.glosses)
                counts["entries"] += 1
                counts["kanji"] += len(entry.kanji)
                counts["readings"] += len(entry.readings)
                counts["senses"] += len(entry.senses)
                if progress is not None and counts["entries"] % _PROGRESS_EVERY == 0:
                    progress(counts["entries"])

            connection.execute("INSERT INTO gloss_fts(gloss_fts) VALUES ('rebuild')")
            meta = {
                "schema_version": str(schema.SCHEMA_VERSION),
                "kotoba_version": __version__,
                "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "languages": ",".join(wanted) if wanted is not None else "all",
                "entry_count": str(counts["entries"]),
                "attribution": source.attribution,
            }
            if source.key != JMDICT.key:
                # Las bases de palabras anteriores no tienen esta clave y se leen como `jmdict`.
                meta["source"] = source.key
            if header.created is not None:
                meta[f"{source.key}_created"] = header.created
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
            connection.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", sorted(meta.items()))
        if progress is not None:
            progress(counts["entries"])
        connection.close()
        os.replace(temporary, database_path)
    except BaseException:
        connection.close()
        temporary.unlink(missing_ok=True)
        raise

    return BuildStats(
        entries=counts["entries"],
        kanji_forms=counts["kanji"],
        readings=counts["readings"],
        senses=counts["senses"],
        glosses=counts["glosses"],
        seconds=time.perf_counter() - started,
    )
