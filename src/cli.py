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
from kotoba.build.sources import JMDICT, JMNEDICT, SOURCES, Source
from kotoba.build.xmlsource import SourceFormatError
from kotoba.core.dictionary import Dictionary
from kotoba.core.model import SenseView, Word
from kotoba.core.sourcedb import STALE_AFTER_DAYS, DatabaseError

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
        help="qué construir: words (JMdict), names (JMnedict) o all; por defecto, todo, o solo lo que "
        "tenga un fichero indicado con --jmdict-file o --jmnedict-file",
    )
    build.add_argument(
        "--languages",
        metavar="CÓDIGOS",
        help="códigos ISO 639-2 separados por comas que se conservan en las palabras, por ejemplo eng,spa "
        "(por defecto: todos)",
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

    lookup = commands.add_parser("lookup", help="busca una palabra o un nombre propio por kanji, lectura o significado")
    _add_data_dir(lookup)
    lookup.add_argument("query", help="kanji, kana o una palabra en inglés o español")
    lookup.add_argument(
        "--source",
        choices=list(_SOURCE_BY_TOPIC),
        default="words",
        help="dónde buscar: words (palabras, por defecto) o names (nombres propios)",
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


def _selected_sources(args: argparse.Namespace) -> list[Source]:
    files = {JMDICT.key: args.jmdict_file, JMNEDICT.key: args.jmnedict_file}
    if args.source == "all":
        return list(SOURCES.values())
    if args.source is None:
        # Si se indica un fichero local, se construye solo lo que tiene fichero, sin tocar la red.
        chosen = [source for source in SOURCES.values() if files[source.key] is not None]
        return chosen or list(SOURCES.values())
    chosen = [_SOURCE_BY_TOPIC[args.source]]
    for source in SOURCES.values():
        if files[source.key] is not None and source not in chosen:
            raise UsageError(f"el fichero de {source.label} no se usa con --source {args.source}")
    return chosen


def _command_build(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    def progress(count: int) -> None:
        if count % _PROGRESS_STEP == 0:
            print(f"  {count} entradas", file=err, flush=True)

    files = {JMDICT.key: args.jmdict_file, JMNEDICT.key: args.jmnedict_file}
    data_dir = paths.resolve_data_dir(args.data_dir)
    for source in _selected_sources(args):
        pipeline.build_dictionary(
            data_dir,
            source=source,
            refresh=args.refresh,
            force=args.force,
            languages=_languages(args.languages),
            source_file=files[source.key],
            log=lambda message: print(message, file=out, flush=True),
            progress=progress,
        )
    return EXIT_OK


def _command_lookup(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    source = _SOURCE_BY_TOPIC[args.source]
    database = paths.database_path(paths.resolve_data_dir(args.data_dir), source)
    with Dictionary(database) as dictionary:
        words = dictionary.lookup(args.query, languages=_languages(args.lang), limit=args.limit)
        age = dictionary.source_age_days(_today())
        stale = dictionary.is_stale(_today())
    if stale and age is not None:
        print(f"kotoba: aviso: {_stale_message(age, source)}", file=err)
    if args.json:
        print(json.dumps([dataclasses.asdict(word) for word in words], ensure_ascii=False, indent=2), file=out)
    elif words:
        print("\n\n".join(format_word(word) for word in words), file=out)
    if not words:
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
    with Dictionary(database) as dictionary:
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
