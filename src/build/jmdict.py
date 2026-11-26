"""Lector en streaming del fichero JMdict de EDRDG.

JMdict declara en su DTD interno unas 270 entidades (`&n;`, `&vs;`, `&uk;`...) y el analizador XML
las expande al leer, de modo que `<pos>&n;</pos>` llega como "noun (common) (futsuumeishi)". Para
guardar y comparar los códigos cortos (`n`), se leen las declaraciones de entidad del DTD y se
invierte la correspondencia descripción -> código. Los valores de las entidades son únicos.

El fichero completo pesa unos 120 MB descomprimido, así que las entradas se producen una a una y no se
construye el árbol entero en memoria.
"""

import gzip
import re
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
DEFAULT_LANGUAGE = "eng"

# Códigos de prioridad que EDRDG marca con "(P)" en EDICT: se consideran palabras comunes.
COMMON_PRIORITIES = frozenset({"news1", "ichi1", "spec1", "spec2", "gai1"})

_HEADER_LIMIT = 8 * 1024 * 1024
_ROOT_TAG = b"<JMdict>"
_CREATED_PATTERN = re.compile(r"<!--\s*JMdict created:\s*(\d{4}-\d{2}-\d{2})\s*-->")


class JMdictFormatError(Exception):
    """El fichero no tiene la estructura esperada de JMdict."""


@dataclass(frozen=True)
class Header:
    """Datos del encabezado: fecha de generación y tabla de etiquetas (código -> descripción)."""

    created: str | None
    tags: dict[str, str]


@dataclass(frozen=True)
class KanjiElement:
    text: str
    info: tuple[str, ...]
    priority: tuple[str, ...]

    @property
    def common(self) -> bool:
        return bool(COMMON_PRIORITIES.intersection(self.priority))


@dataclass(frozen=True)
class ReadingElement:
    text: str
    no_kanji: bool
    restrictions: tuple[str, ...]
    info: tuple[str, ...]
    priority: tuple[str, ...]

    @property
    def common(self) -> bool:
        return bool(COMMON_PRIORITIES.intersection(self.priority))


@dataclass(frozen=True)
class Gloss:
    text: str
    language: str
    type: str | None


@dataclass(frozen=True)
class LoanSource:
    language: str
    text: str
    wasei: bool
    type: str | None


@dataclass(frozen=True)
class Sense:
    glosses: tuple[Gloss, ...]
    pos: tuple[str, ...]
    field: tuple[str, ...]
    misc: tuple[str, ...]
    dialect: tuple[str, ...]
    notes: tuple[str, ...]
    restrict_kanji: tuple[str, ...]
    restrict_reading: tuple[str, ...]
    xrefs: tuple[str, ...]
    antonyms: tuple[str, ...]
    loan_sources: tuple[LoanSource, ...]

    @property
    def language(self) -> str:
        return self.glosses[0].language if self.glosses else DEFAULT_LANGUAGE


@dataclass(frozen=True)
class Entry:
    id: int
    kanji: tuple[KanjiElement, ...]
    readings: tuple[ReadingElement, ...]
    senses: tuple[Sense, ...]
    pos: tuple[str, ...]
    """Unión de las categorías gramaticales de todos los sentidos, calculada antes de filtrar idiomas."""

    @property
    def common(self) -> bool:
        return any(element.common for element in self.kanji) or any(
            element.common for element in self.readings
        )


def _open(path: Path) -> BinaryIO:
    with open(path, "rb") as probe:
        is_gzip = probe.read(2) == b"\x1f\x8b"
    return gzip.open(path, "rb") if is_gzip else open(path, "rb")


def read_header(path: Path) -> Header:
    """Lee la fecha de generación y las declaraciones de entidad del DTD interno."""
    prefix = bytearray()
    with _open(path) as handle:
        while _ROOT_TAG not in prefix:
            chunk = handle.read(64 * 1024)
            if not chunk:
                raise JMdictFormatError(f"{path}: no se encontró el elemento raíz <JMdict>")
            prefix += chunk
            if len(prefix) > _HEADER_LIMIT:
                raise JMdictFormatError(f"{path}: cabecera de más de {_HEADER_LIMIT} bytes")
    head = bytes(prefix).split(_ROOT_TAG, 1)[0]

    tags: dict[str, str] = {}

    def entity_declaration(name, is_parameter, value, base, system_id, public_id, notation):
        if not is_parameter and value is not None:
            tags[name] = value

    parser = expat.ParserCreate()
    parser.EntityDeclHandler = entity_declaration
    try:
        parser.Parse(head + _ROOT_TAG + b"</JMdict>", True)
    except expat.ExpatError as error:
        raise JMdictFormatError(f"{path}: DTD no válida ({error})") from error

    match = _CREATED_PATTERN.search(head.decode("utf-8", errors="replace"))
    return Header(created=match.group(1) if match else None, tags=tags)


def _texts(element: ET.Element, tag: str) -> list[str]:
    return [(child.text or "").strip() for child in element.findall(tag) if (child.text or "").strip()]


def _codes(element: ET.Element, tag: str, codes: dict[str, str]) -> tuple[str, ...]:
    return tuple(codes.get(text, text) for text in _texts(element, tag))


def _sense_from_element(
    element: ET.Element, codes: dict[str, str], languages: frozenset[str] | None
) -> Sense | None:
    glosses = []
    for gloss in element.findall("gloss"):
        text = (gloss.text or "").strip()
        language = gloss.get(XML_LANG, DEFAULT_LANGUAGE)
        if text and (languages is None or language in languages):
            glosses.append(Gloss(text=text, language=language, type=gloss.get("g_type")))
    if not glosses:
        return None
    loan_sources = tuple(
        LoanSource(
            language=source.get(XML_LANG, DEFAULT_LANGUAGE),
            text=(source.text or "").strip(),
            wasei=source.get("ls_wasei") == "y",
            type=source.get("ls_type"),
        )
        for source in element.findall("lsource")
    )
    return Sense(
        glosses=tuple(glosses),
        pos=_codes(element, "pos", codes),
        field=_codes(element, "field", codes),
        misc=_codes(element, "misc", codes),
        dialect=_codes(element, "dial", codes),
        notes=tuple(_texts(element, "s_inf")),
        restrict_kanji=tuple(_texts(element, "stagk")),
        restrict_reading=tuple(_texts(element, "stagr")),
        xrefs=tuple(_texts(element, "xref")),
        antonyms=tuple(_texts(element, "ant")),
        loan_sources=loan_sources,
    )


def _entry_from_element(
    element: ET.Element, codes: dict[str, str], languages: frozenset[str] | None
) -> Entry:
    sequence = element.findtext("ent_seq")
    if sequence is None or not sequence.strip().isdigit():
        raise JMdictFormatError("entrada sin <ent_seq> numérico")
    kanji = tuple(
        KanjiElement(
            text=(item.findtext("keb") or "").strip(),
            info=_codes(item, "ke_inf", codes),
            priority=tuple(_texts(item, "ke_pri")),
        )
        for item in element.findall("k_ele")
    )
    readings = tuple(
        ReadingElement(
            text=(item.findtext("reb") or "").strip(),
            no_kanji=item.find("re_nokanji") is not None,
            restrictions=tuple(_texts(item, "re_restr")),
            info=_codes(item, "re_inf", codes),
            priority=tuple(_texts(item, "re_pri")),
        )
        for item in element.findall("r_ele")
    )
    # La unión de categorías gramaticales se toma de todos los sentidos, también de los que el
    # filtro de idiomas descarta: el `pos` solo figura en los sentidos ingleses.
    all_pos: list[str] = []
    for sense in element.findall("sense"):
        for code in _codes(sense, "pos", codes):
            if code not in all_pos:
                all_pos.append(code)
    senses = tuple(
        sense
        for sense in (
            _sense_from_element(item, codes, languages) for item in element.findall("sense")
        )
        if sense is not None
    )
    return Entry(
        id=int(sequence), kanji=kanji, readings=readings, senses=senses, pos=tuple(all_pos)
    )


def read_entries(
    path: Path, header: Header, languages: Iterable[str] | None = None
) -> Iterator[Entry]:
    """Produce las entradas de JMdict en el orden del fichero.

    `languages` limita las glosas a esos códigos ISO 639-2 (por ejemplo `{"eng", "spa"}`); los sentidos
    que se quedan sin glosas se omiten. Con None se conservan todos los idiomas.
    """
    codes = {description: code for code, description in header.tags.items()}
    wanted = frozenset(languages) if languages is not None else None
    root = None
    with _open(path) as handle:
        try:
            for event, element in ET.iterparse(handle, events=("start", "end")):
                if event == "start":
                    if root is None:
                        root = element
                    continue
                if element.tag == "entry":
                    yield _entry_from_element(element, codes, wanted)
                    element.clear()
                    root.clear()
        except ET.ParseError as error:
            raise JMdictFormatError(f"{path}: XML no válido ({error})") from error
