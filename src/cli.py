"""Interfaz de línea de comandos de Kotoba: `kotoba build`, `kotoba lookup` y `kotoba info`.

Es un adaptador fino: toda la lógica vive en `kotoba.build` y `kotoba.core`. Códigos de salida:
0 correcto, 1 la consulta no encontró nada, 2 error de uso o de datos.
"""

import argparse
import dataclasses
import json
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import TextIO

from kotoba import __version__, paths
from kotoba.build import download, pipeline
from kotoba.build.sources import KANJIDIC2, SOURCES, Source
from kotoba.build.xmlsource import SourceFormatError
from kotoba.core.dictionary import Dictionary
from kotoba.core.kanji_dictionary import KanjiDictionary
from kotoba.core.model import KanjiCharacter, SenseView, Word
from kotoba.core.sourcedb import STALE_AFTER_DAYS, DatabaseError, SourceDatabase

EXIT_OK = 0
EXIT_NO_RESULTS = 1
EXIT_ERROR = 2

_PROGRESS_STEP = 50_000

_SOURCE_BY_TOPIC = {source.topic: source for source in SOURCES.values()}


class UsageError(Exception):
    """Combinación de opciones que argparse no puede rechazar por sí solo."""


def _today() -> date:
    return date.today()


def _ensure_utf8(stream: TextIO) -> None:
    """Evita errores de codificación al escribir japonés en consolas que no usan UTF-8."""
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
    if encoding != "utf8" and hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")


def _languages(value: str | None) -> list[str] | None:
    if value is None:
        return None
    codes = [code.strip().lower() for code in value.split(",") if code.strip()]
    return codes or None


def format_sense(sense: SenseView, number: int) -> str:
    parts = []
    if sense.pos:
        parts.append(f"({', '.join(sense.pos)})")
    extra = sense.misc + sense.field + sense.dialect
    if extra:
        parts.append(f"[{', '.join(extra)}]")
    parts.append("; ".join(gloss.text for gloss in sense.glosses))
    line = f"  {sense.language} {number}. " + " ".join(parts)
    for note in sense.notes:
        line += f" -- {note}"
    if sense.xrefs:
        line += f" (véase {', '.join(sense.xrefs)})"
    if sense.antonyms:
        line += f" (ant. {', '.join(sense.antonyms)})"
    return line


def format_word(word: Word) -> str:
    """Texto legible de una entrada: formas, lecturas y sentidos numerados por idioma."""
    title = word.headword
    if word.kanji:
        readings = "、".join(reading.text for reading in word.readings)
        title += f" 【{readings}】"
    if word.common:
        title += " [común]"
    lines = [title]
    if len(word.kanji) > 1:
        forms = ", ".join(
            f"{form.text} ({' '.join(form.info)})" if form.info else form.text for form in word.kanji
        )
        lines.append(f"  formas: {forms}")
    if word.pos and not any(sense.pos for sense in word.senses):
        # JMdict anota la categoría gramatical solo en los sentidos ingleses: si el filtro de idiomas
        # los oculta, se muestra la de la entrada para no perderla.
        lines.append(f"  ({', '.join(word.pos)})")
    counters: dict[str, int] = {}
    for sense in word.senses:
        counters[sense.language] = counters.get(sense.language, 0) + 1
        lines.append(format_sense(sense, counters[sense.language]))
    if not word.senses:
        lines.append("  (sin glosas en los idiomas seleccionados)")
    return "\n".join(lines)


def format_kanji(item: KanjiCharacter) -> str:
    """Texto legible de la ficha de un kanji: datos, lecturas japonesas y significados por idioma."""
    strokes = f"trazos {item.stroke_count}"
    if item.stroke_miscounts:
        strokes += f" (a veces contados {', '.join(str(count) for count in item.stroke_miscounts)})"
    radical = f"radical {item.radical}"
    if item.radical_names:
        radical += f" ({'、'.join(item.radical_names)})"
    facts = [strokes, radical]
    if item.grade is not None:
        facts.append(f"grado {item.grade}")
    if item.jlpt is not None:
        facts.append(f"JLPT {item.jlpt}")
    if item.frequency is not None:
        facts.append(f"frecuencia {item.frequency}")
    facts.append(f"U+{item.ucs.upper()}")
    lines = [item.literal, f"  {', '.join(facts)}"]
    for label, types in (("on", ("ja_on",)), ("kun", ("ja_kun",))):
        if readings := item.readings_of(*types):
            lines.append(f"  {label}: {'、'.join(readings)}")
    if item.nanori:
        lines.append(f"  nanori: {'、'.join(item.nanori)}")
    meanings: dict[str, list[str]] = {}
    for meaning in item.meanings:
        meanings.setdefault(meaning.language, []).append(meaning.text)
    for language, texts in meanings.items():
        lines.append(f"  {language}: {'; '.join(texts)}")
    if not meanings:
        lines.append("  (sin significados en los idiomas seleccionados)")
    return "\n".join(lines)


def _add_data_dir(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data-dir",
        metavar="CARPETA",
        help=f"carpeta de los ficheros descargados y de la base de datos (por defecto: ${paths.ENV_DATA_DIR} "
        "o el directorio de datos del usuario)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kotoba",
        description="Diccionario de japonés sin conexión sobre los datos abiertos de EDRDG.",
    )
    parser.add_argument("--version", action="version", version=f"kotoba {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="descarga los ficheros de EDRDG y construye las bases de datos locales")
    _add_data_dir(build)
    build.add_argument(
        "--refresh",
        action="store_true",
        help="pregunta a EDRDG si hay ficheros más recientes (EDRDG exige actualizar con regularidad)",
    )
    build.add_argument("--force", action="store_true", help="reconstruye aunque la base de datos ya esté al día")
    build.add_argument(
        "--source",
        choices=[*_SOURCE_BY_TOPIC, "all"],
        help="qué construir: words (JMdict), names (JMnedict), kanji (KANJIDIC2) o all; por defecto, todo, "
        "o solo lo que tenga un fichero indicado con --jmdict-file, --jmnedict-file o --kanjidic2-file",
    )
    build.add_argument(
        "--languages",
        metavar="CÓDIGOS",
        help="códigos ISO 639-2 separados por comas que se conservan en las palabras y en los significados "
        "de los kanji, por ejemplo eng,spa (por defecto: todos)",
    )
    build.add_argument(
        "--jmdict-file",
        metavar="FICHERO",
        type=Path,
        help="construye las palabras desde este fichero JMdict (plano o .gz) en lugar de descargarlo",
    )
    build.add_argument(
        "--jmnedict-file",
        metavar="FICHERO",
        type=Path,
        help="construye los nombres desde este fichero JMnedict (plano o .gz) en lugar de descargarlo",
    )
    build.add_argument(
        "--kanjidic2-file",
        metavar="FICHERO",
        type=Path,
        help="construye los kanji desde este fichero KANJIDIC2 (plano o .gz) en lugar de descargarlo",
    )

    lookup = commands.add_parser(
        "lookup", help="busca una palabra, un nombre propio o un kanji por escritura, lectura o significado"
    )
    _add_data_dir(lookup)
    lookup.add_argument("query", help="kanji, kana o una palabra en inglés o español")
    lookup.add_argument(
        "--source",
        choices=list(_SOURCE_BY_TOPIC),
        default="words",
        help="dónde buscar: words (palabras, por defecto), names (nombres propios) o kanji (ficha de cada "
        "kanji; con kana busca los kanji que tienen esa lectura)",
    )
    lookup.add_argument("--lang", metavar="CÓDIGOS", help="idiomas separados por comas en los que buscar y que mostrar")
    lookup.add_argument("--limit", type=int, default=10, help="número máximo de resultados (por defecto: 10)")
    lookup.add_argument("--json", action="store_true", help="imprime los resultados en JSON")

    info = commands.add_parser("info", help="muestra de dónde proceden los datos y su antigüedad")
    _add_data_dir(info)
    return parser


def _stale_message(age: int, source: Source) -> str:
    return (
        f"los datos de {source.label} tienen {age} días (EDRDG exige actualizarlos al menos cada {STALE_AFTER_DAYS} días); "
        "ejecuta `kotoba build --refresh`"
    )


def _source_file(args: argparse.Namespace, source: Source) -> Path | None:
    """Fichero local indicado para esa fuente (`--jmdict-file`, `--jmnedict-file`, `--kanjidic2-file`)."""
    return getattr(args, f"{source.key}_file")


def _selected_sources(args: argparse.Namespace) -> list[Source]:
    if args.source == "all":
        return list(SOURCES.values())
    if args.source is None:
        # Si se indica un fichero local, se construye solo lo que tiene fichero, sin tocar la red.
        chosen = [source for source in SOURCES.values() if _source_file(args, source) is not None]
        return chosen or list(SOURCES.values())
    chosen = [_SOURCE_BY_TOPIC[args.source]]
    for source in SOURCES.values():
        if _source_file(args, source) is not None and source not in chosen:
            raise UsageError(f"el fichero de {source.label} no se usa con --source {args.source}")
    return chosen


def _command_build(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    def progress(count: int) -> None:
        if count % _PROGRESS_STEP == 0:
            print(f"  {count} entradas", file=err, flush=True)

    data_dir = paths.resolve_data_dir(args.data_dir)
    for source in _selected_sources(args):
        pipeline.build_dictionary(
            data_dir,
            source=source,
            refresh=args.refresh,
            force=args.force,
            languages=_languages(args.languages),
            source_file=_source_file(args, source),
            log=lambda message: print(message, file=out, flush=True),
            progress=progress,
        )
    return EXIT_OK


def _open_database(source: Source, path: Path) -> SourceDatabase:
    """Abre la base de una fuente con la clase que sabe consultarla."""
    return KanjiDictionary(path) if source is KANJIDIC2 else Dictionary(path)


def _command_lookup(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    source = _SOURCE_BY_TOPIC[args.source]
    database = paths.database_path(paths.resolve_data_dir(args.data_dir), source)
    with _open_database(source, database) as dictionary:
        results = dictionary.lookup(args.query, languages=_languages(args.lang), limit=args.limit)
        age = dictionary.source_age_days(_today())
        stale = dictionary.is_stale(_today())
    if stale and age is not None:
        print(f"kotoba: aviso: {_stale_message(age, source)}", file=err)
    if args.json:
        print(json.dumps([dataclasses.asdict(item) for item in results], ensure_ascii=False, indent=2), file=out)
    elif results:
        format_result = format_kanji if source is KANJIDIC2 else format_word
        print("\n\n".join(format_result(item) for item in results), file=out)
    if not results:
        print(f"kotoba: sin resultados para {args.query!r}", file=err)
        return EXIT_NO_RESULTS
    return EXIT_OK


def _command_info(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    data_dir = paths.resolve_data_dir(args.data_dir)
    existing = [source for source in SOURCES.values() if paths.database_path(data_dir, source).is_file()]
    if not existing:
        # Sin ninguna base, se abre la de palabras para dar el error habitual ("ejecuta kotoba build").
        Dictionary(paths.database_path(data_dir)).close()
    for index, source in enumerate(existing):
        if index:
            print(file=out)
        _print_source_info(data_dir, source, out, err)
    return EXIT_OK


def _print_source_info(data_dir: Path, source: Source, out: TextIO, err: TextIO) -> None:
    database = paths.database_path(data_dir, source)
    with _open_database(source, database) as dictionary:
        meta = dictionary.meta
        age = dictionary.source_age_days(_today())
        stale = dictionary.is_stale(_today())
    created = meta.get(f"{source.key}_created", "desconocida")
    rows = [
        ("Base de datos:", str(database)),
        ("Contenido:", f"{source.subject} ({source.label})"),
        ("Entradas:", meta.get("entry_count", "?")),
        ("Fichero creado:", created + (f" (hace {age} días)" if age is not None else "")),
    ]
    if f"{source.key}_database_version" in meta:
        rows.append(("Versión datos:", meta[f"{source.key}_database_version"]))
    if source.multilingual:
        rows.append(("Idiomas:", meta.get("languages", "?")))
    rows.append(("Construida:", f"{meta.get('built_at', '?')} con kotoba {meta.get('kotoba_version', '?')}"))
    if f"{source.key}_url" in meta:
        rows.append(("Fuente:", meta[f"{source.key}_url"]))
        rows.append(("SHA-256 fuente:", meta.get(f"{source.key}_sha256", "?")))
    rows.append(("Atribución:", meta.get("attribution", "")))
    for label, value in rows:
        print(f"{label:<16}{value}", file=out)
    if stale and age is not None:
        print(f"kotoba: aviso: {_stale_message(age, source)}", file=err)


_COMMANDS = {"build": _command_build, "lookup": _command_lookup, "info": _command_info}


def main(argv: Sequence[str] | None = None) -> int:
    out, err = sys.stdout, sys.stderr
    _ensure_utf8(out)
    _ensure_utf8(err)
    args = build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args, out, err)
    except (DatabaseError, UsageError, download.DownloadError, SourceFormatError, OSError) as error:
        print(f"kotoba: error: {error}", file=err)
        return EXIT_ERROR
