"""Lector en streaming del fichero JMdict de EDRDG.

JMdict declara en su DTD interno unas 270 entidades (`&n;`, `&vs;`, `&uk;`...) y el analizador XML
las expande al leer, de modo que `<pos>&n;</pos>` llega como "noun (common) (futsuumeishi)". Para
guardar y comparar los códigos cortos (`n`), se leen las declaraciones de entidad del DTD y se
invierte la correspondencia descripción -> código. Los valores de las entidades son únicos.

El fichero completo pesa unos 120 MB descomprimido, así que las entradas se producen una a una y no se
construye el árbol entero en memoria.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from kotoba.build import xmlsource
from kotoba.build.xmlsource import XML_LANG, Header, SourceFormatError

DEFAULT_LANGUAGE = "eng"

# Códigos de prioridad que EDRDG marca con "(P)" en EDICT: se consideran palabras comunes.
COMMON_PRIORITIES = frozenset({"news1", "ichi1", "spec1", "spec2", "gai1"})

_CREATED_PATTERN = re.compile(r"<!--\s*JMdict created:\s*(\d{4}-\d{2}-\d{2})\s*-->")


class JMdictFormatError(SourceFormatError):
    """El fichero no tiene la estructura esperada de JMdict."""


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


def read_header(path: Path) -> Header:
    """Lee la fecha de generación y las declaraciones de entidad del DTD interno."""
    return xmlsource.read_header(path, "JMdict", _CREATED_PATTERN, JMdictFormatError)


_texts = xmlsource.texts
_codes = xmlsource.codes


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
    code_by_description = {description: code for code, description in header.tags.items()}
    wanted = frozenset(languages) if languages is not None else None
    for element in xmlsource.iter_elements(path, "entry", JMdictFormatError):
        yield _entry_from_element(element, code_by_description, wanted)
