"""Lector en streaming del fichero JMnedict de EDRDG (nombres propios japoneses).

JMnedict comparte con JMdict el encabezado (fecha de generación y entidades) y los elementos de forma
escrita (`k_ele`) y lectura (`r_ele`), pero sus significados son distintos: cada `trans` agrupa uno o
varios tipos de nombre (`name_type`: apellido, topónimo, nombre de pila...), referencias cruzadas y las
traducciones (`trans_det`). Para que el resto de Kotoba trate los nombres como las palabras, el lector
produce los mismos objetos que JMdict: cada `trans` es un `Sense`, sus tipos de nombre ocupan el lugar de
las categorías gramaticales (`Sense.pos`) y cada `trans_det` es una `Gloss`.

En el fichero de noviembre de 2026 ningún `trans_det` lleva `xml:lang` (todo es inglés), y los campos
`ke_inf`, `re_inf`, `re_restr` y `xref` que la DTD permite no aparecen, pero se leen igualmente.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from pathlib import Path

from kotoba.build import xmlsource
from kotoba.build.jmdict import (
    DEFAULT_LANGUAGE,
    Entry,
    Gloss,
    KanjiElement,
    ReadingElement,
    Sense,
)
from kotoba.build.xmlsource import XML_LANG, Header, SourceFormatError

_CREATED_PATTERN = re.compile(r"<!--\s*JMnedict created:\s*(\d{4}-\d{2}-\d{2})\s*-->")


class JMnedictFormatError(SourceFormatError):
    """El fichero no tiene la estructura esperada de JMnedict."""


def read_header(path: Path) -> Header:
    """Lee la fecha de generación y las declaraciones de entidad (los tipos de nombre)."""
    return xmlsource.read_header(path, "JMnedict", _CREATED_PATTERN, JMnedictFormatError)


def _sense_from_element(
    element: ET.Element, code_by_description: dict[str, str], languages: frozenset[str] | None
) -> Sense | None:
    glosses = []
    for detail in element.findall("trans_det"):
        text = (detail.text or "").strip()
        language = detail.get(XML_LANG, DEFAULT_LANGUAGE)
        if text and (languages is None or language in languages):
            glosses.append(Gloss(text=text, language=language, type=None))
    if not glosses:
        return None
    return Sense(
        glosses=tuple(glosses),
        pos=xmlsource.codes(element, "name_type", code_by_description),
        field=(),
        misc=(),
        dialect=(),
        notes=(),
        restrict_kanji=(),
        restrict_reading=(),
        xrefs=tuple(xmlsource.texts(element, "xref")),
        antonyms=(),
        loan_sources=(),
    )


def _entry_from_element(
    element: ET.Element, code_by_description: dict[str, str], languages: frozenset[str] | None
) -> Entry:
    sequence = element.findtext("ent_seq")
    if sequence is None or not sequence.strip().isdigit():
        raise JMnedictFormatError("entrada sin <ent_seq> numérico")
    kanji = tuple(
        KanjiElement(
            text=(item.findtext("keb") or "").strip(),
            info=xmlsource.codes(item, "ke_inf", code_by_description),
            priority=tuple(xmlsource.texts(item, "ke_pri")),
        )
        for item in element.findall("k_ele")
    )
    readings = tuple(
        ReadingElement(
            text=(item.findtext("reb") or "").strip(),
            no_kanji=False,
            restrictions=tuple(xmlsource.texts(item, "re_restr")),
            info=xmlsource.codes(item, "re_inf", code_by_description),
            priority=tuple(xmlsource.texts(item, "re_pri")),
        )
        for item in element.findall("r_ele")
    )
    # Igual que en JMdict, el tipo de la entrada es la unión de los de todas sus traducciones, también
    # de las que el filtro de idiomas descarta.
    all_types: list[str] = []
    for item in element.findall("trans"):
        for code in xmlsource.codes(item, "name_type", code_by_description):
            if code not in all_types:
                all_types.append(code)
    senses = tuple(
        sense
        for sense in (
            _sense_from_element(item, code_by_description, languages) for item in element.findall("trans")
        )
        if sense is not None
    )
    return Entry(id=int(sequence), kanji=kanji, readings=readings, senses=senses, pos=tuple(all_types))


def read_entries(
    path: Path, header: Header, languages: Iterable[str] | None = None
) -> Iterator[Entry]:
    """Produce las entradas de JMnedict en el orden del fichero.

    `languages` limita las traducciones a esos códigos ISO 639-2; las traducciones que se quedan sin
    texto se omiten. Con None se conservan todas.
    """
    code_by_description = {description: code for code, description in header.tags.items()}
    wanted = frozenset(languages) if languages is not None else None
    for element in xmlsource.iter_elements(path, "entry", JMnedictFormatError):
        yield _entry_from_element(element, code_by_description, wanted)
