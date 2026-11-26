"""Utilidades comunes para leer los ficheros XML de EDRDG (JMdict, JMnedict, KANJIDIC2).

Los tres ficheros declaran en su DTD interno entidades (`&n;`, `&surname;`...) cuyo valor es la descripción
de un código corto. El analizador XML las expande al leer, así que se leen las declaraciones y se invierte
la correspondencia descripción -> código (los valores de las entidades son únicos). Los ficheros pesan
cientos de megabytes descomprimidos, por lo que los elementos se producen uno a uno y no se construye el
árbol entero en memoria.
"""

import gzip
import re
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

_HEADER_LIMIT = 8 * 1024 * 1024


class SourceFormatError(Exception):
    """El fichero no tiene la estructura esperada de su formato."""


@dataclass(frozen=True)
class Header:
    """Datos del encabezado: fecha de generación y tabla de etiquetas (código -> descripción)."""

    created: str | None
    tags: dict[str, str]


def open_source(path: Path) -> BinaryIO:
    """Abre el fichero, descomprimiéndolo si es gzip (se decide por los bytes, no por la extensión)."""
    with open(path, "rb") as probe:
        is_gzip = probe.read(2) == b"\x1f\x8b"
    return gzip.open(path, "rb") if is_gzip else open(path, "rb")


def read_header(
    path: Path, root: str, created_pattern: re.Pattern[str], error: type[SourceFormatError]
) -> Header:
    """Lee la fecha de generación y las declaraciones de entidad del DTD interno.

    `root` es el nombre del elemento raíz (`JMdict`), `created_pattern` localiza la fecha en el texto
    anterior a la raíz y `error` es la excepción que se lanza si el fichero no es válido.
    """
    root_tag = f"<{root}>".encode()
    prefix = bytearray()
    with open_source(path) as handle:
        while root_tag not in prefix:
            chunk = handle.read(64 * 1024)
            if not chunk:
                raise error(f"{path}: no se encontró el elemento raíz <{root}>")
            prefix += chunk
            if len(prefix) > _HEADER_LIMIT:
                raise error(f"{path}: cabecera de más de {_HEADER_LIMIT} bytes")
    head = bytes(prefix).split(root_tag, 1)[0]

    tags: dict[str, str] = {}

    def entity_declaration(name, is_parameter, value, base, system_id, public_id, notation):
        if not is_parameter and value is not None:
            tags[name] = value

    parser = expat.ParserCreate()
    parser.EntityDeclHandler = entity_declaration
    try:
        parser.Parse(head + root_tag + f"</{root}>".encode(), True)
    except expat.ExpatError as exception:
        raise error(f"{path}: DTD no válida ({exception})") from exception

    match = created_pattern.search(head.decode("utf-8", errors="replace"))
    return Header(created=match.group(1) if match else None, tags=tags)


def iter_elements(path: Path, tag: str, error: type[SourceFormatError]) -> Iterator[ET.Element]:
    """Produce cada elemento `tag` completo y libera la memoria del anterior antes de seguir."""
    root = None
    with open_source(path) as handle:
        try:
            for event, element in ET.iterparse(handle, events=("start", "end")):
                if event == "start":
                    if root is None:
                        root = element
                    continue
                if element.tag == tag:
                    yield element
                    element.clear()
                    root.clear()
        except ET.ParseError as exception:
            raise error(f"{path}: XML no válido ({exception})") from exception


def texts(element: ET.Element, tag: str) -> list[str]:
    """Textos no vacíos de los hijos `tag`, sin espacios sobrantes."""
    return [(child.text or "").strip() for child in element.findall(tag) if (child.text or "").strip()]


def codes(element: ET.Element, tag: str, code_by_description: dict[str, str]) -> tuple[str, ...]:
    """Como `texts`, pero cambia cada descripción expandida por su código corto cuando se conoce."""
    return tuple(code_by_description.get(text, text) for text in texts(element, tag))
