"""Construcción de la base de datos SQLite de kanji a partir de KANJIDIC2."""

import json
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from kotoba.build import kanjidic2
from kotoba.build.download import Manifest
from kotoba.build.sources import KANJIDIC2, Source
from kotoba.build.sqlitebuild import BuildStats, create_database, source_meta, write_meta
from kotoba.core import kanji_schema
from kotoba.core.kana import normalize_reading

_PROGRESS_EVERY = 10_000
_JAPANESE_READINGS = frozenset({"ja_on", "ja_kun"})


def _json(values) -> str:
    return json.dumps(list(values), ensure_ascii=False)


def normalize_kanji_reading(reading_type: str, text: str) -> str:
    """Forma de búsqueda de una lectura de KANJIDIC2.

    En las lecturas japonesas se quitan las marcas (`.` separa la parte que se escribe con kana y `-`
    indica prefijo o sufijo) y se pasa a hiragana; en las demás solo se pasa a minúsculas.
    """
    if reading_type in _JAPANESE_READINGS:
        return normalize_reading(text.replace(".", "").replace("-", ""))
    return text.lower()


def build_database(
    database_path: Path,
    source_path: Path,
    *,
    source: Source = KANJIDIC2,
    manifest: Manifest | None = None,
    languages: Iterable[str] | None = None,
    progress: Callable[[int], None] | None = None,
) -> BuildStats:
    """Crea `database_path` con el contenido de `source_path`, un fichero KANJIDIC2.

    Igual que `kotoba.build.database.build_database`, la base se construye en un fichero temporal y solo
    reemplaza a la anterior al terminar sin errores. `languages` limita los significados a esos códigos
    ISO 639-2 (`eng`, `spa`, `fre`, `por`).
    """
    started = time.perf_counter()
    wanted = sorted(set(languages)) if languages is not None else None
    header = kanjidic2.read_header(source_path)
    counts = {"characters": 0, "readings": 0, "groups": 0, "meanings": 0}
    meaning_id = 0
    with create_database(database_path) as connection:
        connection.executescript(kanji_schema.SCHEMA)
        with connection:
            for item in kanjidic2.read_characters(source_path, languages=wanted):
                connection.execute(
                    "INSERT INTO character (literal, ucs, radical, grade, stroke_count, stroke_miscounts,"
                    " frequency, jlpt, radical_names, other_radicals, codepoints, variants,"
                    " dictionary_refs, query_codes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        item.literal,
                        item.ucs,
                        item.classical_radical,
                        item.grade,
                        item.stroke_counts[0],
                        _json(item.stroke_counts[1:]),
                        item.frequency,
                        item.jlpt,
                        _json(item.radical_names),
                        _json(
                            {"type": kind, "value": value}
                            for kind, value in item.radicals
                            if kind != "classical"
                        ),
                        _json({"type": kind, "value": value} for kind, value in item.codepoints),
                        _json({"type": kind, "value": value} for kind, value in item.variants),
                        _json(
                            {"type": ref.type, "value": ref.value, "volume": ref.volume, "page": ref.page}
                            for ref in item.references
                        ),
                        _json(
                            {"type": code.type, "value": code.value, "misclassification": code.misclassification}
                            for code in item.query_codes
                        ),
                    ),
                )
                connection.executemany(
                    "INSERT INTO reading (literal, group_index, position, type, text, norm)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            item.literal,
                            reading.group,
                            position,
                            reading.type,
                            reading.text,
                            normalize_kanji_reading(reading.type, reading.text),
                        )
                        for position, reading in enumerate(item.readings)
                    ],
                )
                connection.executemany(
                    "INSERT INTO nanori (literal, position, text, norm) VALUES (?, ?, ?, ?)",
                    [
                        (item.literal, position, text, normalize_reading(text))
                        for position, text in enumerate(item.nanori)
                    ],
                )
                connection.executemany(
                    "INSERT INTO meaning (id, literal, group_index, position, language, text)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (meaning_id + position + 1, item.literal, meaning.group, position, meaning.language, meaning.text)
                        for position, meaning in enumerate(item.meanings)
                    ],
                )
                meaning_id += len(item.meanings)
                counts["characters"] += 1
                counts["readings"] += len(item.readings)
                counts["meanings"] += len(item.meanings)
                counts["groups"] += len({reading.group for reading in item.readings} | {meaning.group for meaning in item.meanings})
                if progress is not None and counts["characters"] % _PROGRESS_EVERY == 0:
                    progress(counts["characters"])

            connection.execute("INSERT INTO meaning_fts(meaning_fts) VALUES ('rebuild')")
            meta = source_meta(
                source,
                schema_version=kanji_schema.SCHEMA_VERSION,
                languages=wanted,
                entry_count=counts["characters"],
                created=header.created,
                manifest=manifest,
            )
            if header.database_version is not None:
                meta[f"{source.key}_database_version"] = header.database_version
            if header.file_version is not None:
                meta[f"{source.key}_file_version"] = header.file_version
            write_meta(connection, meta)
        if progress is not None:
            progress(counts["characters"])

    return BuildStats(
        entries=counts["characters"],
        kanji_forms=0,
        readings=counts["readings"],
        senses=counts["groups"],
        glosses=counts["meanings"],
        seconds=time.perf_counter() - started,
    )
