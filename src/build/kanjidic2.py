"""Lector en streaming del fichero KANJIDIC2 de EDRDG (información de unos 13.000 kanji).

A diferencia de JMdict y JMnedict, KANJIDIC2 no declara entidades en su DTD, la cabecera
(`file_version`, `database_version`, `date_of_creation`) está dentro del elemento raíz y cada
`character` describe un kanji, no una palabra: su código Unicode y los de otros juegos de caracteres,
el radical, el número de trazos, el grado escolar, la frecuencia, el nivel JLPT, las referencias a
diccionarios de kanji, los códigos de consulta (SKIP, cuatro esquinas...), las lecturas (japonesas, chinas,
coreanas y vietnamitas) y los significados en inglés, francés, español y portugués.

Los significados sin `m_lang` son ingleses. KANJIDIC2 usa códigos ISO 639-1 (`es`) y el resto de Kotoba
ISO 639-2 (`spa`, como JMdict), de modo que los idiomas se convierten con `LANGUAGE_CODES` para que
`--lang spa,eng` funcione igual en todas las fuentes.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from kotoba.build import xmlsource
from kotoba.build.xmlsource import SourceFormatError

DEFAULT_LANGUAGE = "eng"
LANGUAGE_CODES = {"en": "eng", "fr": "fre", "es": "spa", "pt": "por"}

_CREATED_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Kanjidic2FormatError(SourceFormatError):
    """El fichero no tiene la estructura esperada de KANJIDIC2."""


@dataclass(frozen=True)
class Kanjidic2Header:
    created: str | None
    file_version: str | None
    database_version: str | None


@dataclass(frozen=True)
class Reference:
    """Número del kanji en un diccionario o curso (`nelson_c`, `heisig`, `moro`...)."""

    type: str
    value: str
    volume: str | None
    page: str | None


@dataclass(frozen=True)
class QueryCode:
    """Código de consulta (`skip`, `four_corner`, `sh_desc`, `deroo`); `misclassification` es el motivo
    por el que un código SKIP no sigue la regla (`posn`, `stroke_count`, `stroke_and_posn`, `parts`)."""

    type: str
    value: str
    misclassification: str | None


@dataclass(frozen=True)
class Reading:
    type: str
    """`ja_on`, `ja_kun`, `pinyin`, `korean_r`, `korean_h` o `vietnam`."""
    text: str
    on_type: str | None
    status: str | None
    group: int


@dataclass(frozen=True)
class Meaning:
    language: str
    text: str
    group: int


@dataclass(frozen=True)
class Character:
    literal: str
    codepoints: tuple[tuple[str, str], ...]
    radicals: tuple[tuple[str, int], ...]
    grade: int | None
    stroke_counts: tuple[int, ...]
    """El primero es el recuento correcto; los demás son errores frecuentes."""
    variants: tuple[tuple[str, str], ...]
    frequency: int | None
    radical_names: tuple[str, ...]
    jlpt: int | None
    references: tuple[Reference, ...]
    query_codes: tuple[QueryCode, ...]
    readings: tuple[Reading, ...]
    meanings: tuple[Meaning, ...]
    nanori: tuple[str, ...]

    @property
    def ucs(self) -> str:
        return next((value for kind, value in self.codepoints if kind == "ucs"), "")

    @property
    def classical_radical(self) -> int:
        return next(value for kind, value in self.radicals if kind == "classical")


def read_header(path: Path) -> Kanjidic2Header:
    """Lee la fecha de creación y las versiones del fichero y de la base."""
    with closing(xmlsource.iter_elements(path, "header", Kanjidic2FormatError)) as headers:
        header = next(headers, None)
        if header is None:
            raise Kanjidic2FormatError(f"{path}: no se encontró el elemento <header>")
        created = (header.findtext("date_of_creation") or "").strip()
        return Kanjidic2Header(
            created=created if _CREATED_PATTERN.match(created) else None,
            file_version=(header.findtext("file_version") or "").strip() or None,
            database_version=(header.findtext("database_version") or "").strip() or None,
        )


def _integer(element: ET.Element, what: str) -> int:
    text = (element.text or "").strip()
    if not text.lstrip("-").isdigit():
        raise Kanjidic2FormatError(f"{what} no numérico: {text!r}")
    return int(text)


def _optional_integer(parent: ET.Element, tag: str) -> int | None:
    child = parent.find(tag)
    return _integer(child, tag) if child is not None else None


def _character_from_element(element: ET.Element, languages: frozenset[str] | None) -> Character:
    literal = (element.findtext("literal") or "").strip()
    if not literal:
        raise Kanjidic2FormatError("carácter sin <literal>")
    misc = element.find("misc")
    if misc is None:
        raise Kanjidic2FormatError(f"{literal}: carácter sin <misc>")
    stroke_counts = tuple(_integer(item, "stroke_count") for item in misc.findall("stroke_count"))
    if not stroke_counts:
        raise Kanjidic2FormatError(f"{literal}: carácter sin <stroke_count>")
    radicals = tuple(
        (item.get("rad_type", ""), _integer(item, "rad_value")) for item in element.findall("radical/rad_value")
    )
    if not any(kind == "classical" for kind, _ in radicals):
        raise Kanjidic2FormatError(f"{literal}: carácter sin radical clásico")
    readings: list[Reading] = []
    meanings: list[Meaning] = []
    for group, item in enumerate(element.findall("reading_meaning/rmgroup")):
        for reading in item.findall("reading"):
            text = (reading.text or "").strip()
            if text:
                readings.append(
                    Reading(
                        type=reading.get("r_type", ""),
                        text=text,
                        on_type=reading.get("on_type"),
                        status=reading.get("r_status"),
                        group=group,
                    )
                )
        for meaning in item.findall("meaning"):
            text = (meaning.text or "").strip()
            language = LANGUAGE_CODES.get(meaning.get("m_lang", "en"), meaning.get("m_lang", "en"))
            if text and (languages is None or language in languages):
                meanings.append(Meaning(language=language, text=text, group=group))
    return Character(
        literal=literal,
        codepoints=tuple((item.get("cp_type", ""), (item.text or "").strip()) for item in element.findall("codepoint/cp_value")),
        radicals=radicals,
        grade=_optional_integer(misc, "grade"),
        stroke_counts=stroke_counts,
        variants=tuple((item.get("var_type", ""), (item.text or "").strip()) for item in misc.findall("variant")),
        frequency=_optional_integer(misc, "freq"),
        radical_names=tuple(xmlsource.texts(misc, "rad_name")),
        jlpt=_optional_integer(misc, "jlpt"),
        references=tuple(
            Reference(
                type=item.get("dr_type", ""),
                value=(item.text or "").strip(),
                volume=item.get("m_vol"),
                page=item.get("m_page"),
            )
            for item in element.findall("dic_number/dic_ref")
        ),
        query_codes=tuple(
            QueryCode(
                type=item.get("qc_type", ""),
                value=(item.text or "").strip(),
                misclassification=item.get("skip_misclass"),
            )
            for item in element.findall("query_code/q_code")
        ),
        readings=tuple(readings),
        meanings=tuple(meanings),
        nanori=tuple(xmlsource.texts(element, "reading_meaning/nanori")),
    )


def read_characters(path: Path, languages: Iterable[str] | None = None) -> Iterator[Character]:
    """Produce los caracteres de KANJIDIC2 en el orden del fichero.

    `languages` limita los significados a esos códigos ISO 639-2 (`eng`, `spa`, `fre`, `por`); los
    caracteres se conservan aunque se queden sin significados. Con None se conservan todos.
    """
    wanted = frozenset(languages) if languages is not None else None
    for element in xmlsource.iter_elements(path, "character", Kanjidic2FormatError):
        yield _character_from_element(element, wanted)
