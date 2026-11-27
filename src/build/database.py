"""Construcción de una base de datos SQLite a partir de un fichero de EDRDG (JMdict o JMnedict)."""

import json
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from kotoba.build import jmdict, jmnedict
from kotoba.build.download import Manifest
from kotoba.build.sources import JMDICT, JMNEDICT, Source
from kotoba.build.sqlitebuild import BuildStats, create_database, source_meta, write_meta
from kotoba.core import schema
from kotoba.core.kana import normalize_reading

_PROGRESS_EVERY = 10_000

# Cada fuente aporta un lector que produce los mismos objetos `Entry`.
_READERS = {JMDICT.key: jmdict, JMNEDICT.key: jmnedict}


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
    wanted = sorted(set(languages)) if languages is not None else None

    reader = _READERS[source.key]
    header = reader.read_header(source_path)
    with create_database(database_path) as connection:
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
            write_meta(
                connection,
                source_meta(
                    source,
                    schema_version=schema.SCHEMA_VERSION,
                    languages=wanted,
                    entry_count=counts["entries"],
                    created=header.created,
                    manifest=manifest,
                ),
            )
        if progress is not None:
            progress(counts["entries"])

    return BuildStats(
        entries=counts["entries"],
        kanji_forms=counts["kanji"],
        readings=counts["readings"],
        senses=counts["senses"],
        glosses=counts["glosses"],
        seconds=time.perf_counter() - started,
    )
