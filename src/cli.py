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
from kotoba.build import download, jmdict, pipeline
from kotoba.core.dictionary import STALE_AFTER_DAYS, DatabaseError, Dictionary
from kotoba.core.model import SenseView, Word

EXIT_OK = 0
EXIT_NO_RESULTS = 1
EXIT_ERROR = 2

_PROGRESS_STEP = 50_000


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
        line += f" (see {', '.join(sense.xrefs)})"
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
        title += " [common]"
    lines = [title]
    if len(word.kanji) > 1:
        forms = ", ".join(
            f"{form.text} ({' '.join(form.info)})" if form.info else form.text for form in word.kanji
        )
        lines.append(f"  forms: {forms}")
    if word.pos and not any(sense.pos for sense in word.senses):
        # JMdict anota la categoría gramatical solo en los sentidos ingleses: si el filtro de idiomas
        # los oculta, se muestra la de la entrada para no perderla.
        lines.append(f"  ({', '.join(word.pos)})")
    counters: dict[str, int] = {}
    for sense in word.senses:
        counters[sense.language] = counters.get(sense.language, 0) + 1
        lines.append(format_sense(sense, counters[sense.language]))
    if not word.senses:
        lines.append("  (no glosses in the selected languages)")
    return "\n".join(lines)


def _add_data_dir(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data-dir",
        metavar="DIR",
        help=f"folder for the downloaded files and the database (default: ${paths.ENV_DATA_DIR} "
        "or the user data directory)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kotoba",
        description="Offline Japanese dictionary built on the open EDRDG data.",
    )
    parser.add_argument("--version", action="version", version=f"kotoba {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="download JMdict and build the local database")
    _add_data_dir(build)
    build.add_argument(
        "--refresh",
        action="store_true",
        help="check EDRDG for a newer JMdict (EDRDG requires regular updates)",
    )
    build.add_argument("--force", action="store_true", help="rebuild even if the database is up to date")
    build.add_argument(
        "--languages",
        metavar="CODES",
        help="comma-separated ISO 639-2 codes to keep, for example eng,spa (default: all)",
    )
    build.add_argument(
        "--jmdict-file",
        metavar="FILE",
        type=Path,
        help="build from this JMdict file (plain or .gz) instead of downloading",
    )

    lookup = commands.add_parser("lookup", help="look up a word by kanji, reading or meaning")
    _add_data_dir(lookup)
    lookup.add_argument("query", help="kanji, kana, or an English or Spanish word")
    lookup.add_argument("--lang", metavar="CODES", help="comma-separated languages to search and show")
    lookup.add_argument("--limit", type=int, default=10, help="maximum number of results (default: 10)")
    lookup.add_argument("--json", action="store_true", help="print the results as JSON")

    info = commands.add_parser("info", help="show where the data comes from and how old it is")
    _add_data_dir(info)
    return parser


def _stale_message(age: int) -> str:
    return (
        f"the data is {age} days old (EDRDG requires updates at least every {STALE_AFTER_DAYS} days); "
        "run `kotoba build --refresh`"
    )


def _command_build(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    def progress(count: int) -> None:
        if count % _PROGRESS_STEP == 0:
            print(f"  {count} entries", file=err, flush=True)

    pipeline.build_dictionary(
        paths.resolve_data_dir(args.data_dir),
        refresh=args.refresh,
        force=args.force,
        languages=_languages(args.languages),
        jmdict_file=args.jmdict_file,
        log=lambda message: print(message, file=out, flush=True),
        progress=progress,
    )
    return EXIT_OK


def _command_lookup(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    database = paths.database_path(paths.resolve_data_dir(args.data_dir))
    with Dictionary(database) as dictionary:
        words = dictionary.lookup(args.query, languages=_languages(args.lang), limit=args.limit)
        age = dictionary.source_age_days(_today())
        stale = dictionary.is_stale(_today())
    if stale and age is not None:
        print(f"kotoba: warning: {_stale_message(age)}", file=err)
    if args.json:
        print(json.dumps([dataclasses.asdict(word) for word in words], ensure_ascii=False, indent=2), file=out)
    elif words:
        print("\n\n".join(format_word(word) for word in words), file=out)
    if not words:
        print(f"kotoba: no results for {args.query!r}", file=err)
        return EXIT_NO_RESULTS
    return EXIT_OK


def _command_info(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    database = paths.database_path(paths.resolve_data_dir(args.data_dir))
    with Dictionary(database) as dictionary:
        meta = dictionary.meta
        age = dictionary.source_age_days(_today())
        stale = dictionary.is_stale(_today())
    print(f"Database:       {database}", file=out)
    print(f"Entries:        {meta.get('entry_count', '?')}", file=out)
    created = meta.get("jmdict_created", "unknown")
    print(f"JMdict created: {created}" + (f" ({age} days ago)" if age is not None else ""), file=out)
    print(f"Languages:      {meta.get('languages', '?')}", file=out)
    print(f"Built:          {meta.get('built_at', '?')} with kotoba {meta.get('kotoba_version', '?')}", file=out)
    if "jmdict_url" in meta:
        print(f"Source:         {meta['jmdict_url']}", file=out)
        print(f"Source SHA-256: {meta.get('jmdict_sha256', '?')}", file=out)
    print(f"Attribution:    {meta.get('attribution', '')}", file=out)
    if stale and age is not None:
        print(f"kotoba: warning: {_stale_message(age)}", file=err)
    return EXIT_OK


_COMMANDS = {"build": _command_build, "lookup": _command_lookup, "info": _command_info}


def main(argv: Sequence[str] | None = None) -> int:
    out, err = sys.stdout, sys.stderr
    _ensure_utf8(out)
    _ensure_utf8(err)
    args = build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args, out, err)
    except (DatabaseError, download.DownloadError, jmdict.JMdictFormatError, OSError) as error:
        print(f"kotoba: error: {error}", file=err)
        return EXIT_ERROR
