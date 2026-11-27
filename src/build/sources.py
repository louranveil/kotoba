"""Fuentes de datos que Kotoba descarga y la atribución que debe acompañarlas."""

from dataclasses import dataclass

# EDRDG sirve el mismo fichero desde ftp.edrdg.org, pero ese host presenta un certificado a nombre de
# otro dominio; www.edrdg.org lo sirve con un certificado válido y las mismas cabeceras.
JMDICT_URL = "https://www.edrdg.org/pub/Nihongo/JMdict.gz"
JMNEDICT_URL = "https://www.edrdg.org/pub/Nihongo/JMnedict.xml.gz"
KANJIDIC2_URL = "https://www.edrdg.org/kanjidic/kanjidic2.xml.gz"

JMDICT_PROJECT_URL = "https://www.edrdg.org/wiki/JMdict-EDICT_Dictionary_Project.html"
JMNEDICT_PROJECT_URL = "https://www.edrdg.org/enamdict/enamdict_doc.html"
KANJIDIC2_PROJECT_URL = "https://www.edrdg.org/wiki/KANJIDIC_Project.html"
EDRDG_LICENCE_URL = "https://www.edrdg.org/edrdg/licence.html"


@dataclass(frozen=True)
class Source:
    """Un fichero de EDRDG que se convierte en una base de datos propia."""

    key: str
    """Identificador estable: prefija las claves de `meta` y se guarda en la base (`jmdict`)."""
    topic: str
    """Nombre con el que los usuarios eligen la fuente en la línea de comandos (`words`)."""
    subject: str
    """Qué contiene la base, en español, para los mensajes (`palabras`)."""
    multilingual: bool
    """Si el fichero trae glosas en varios idiomas y tiene sentido filtrarlas."""
    label: str
    """Nombre del fichero tal como lo escribe EDRDG, para los mensajes (`JMdict`)."""
    url: str
    project_url: str
    database_name: str
    """Nombre del fichero SQLite dentro de la carpeta de datos."""
    attribution: str
    """Frase que se guarda en la tabla `meta` y muestran los adaptadores."""


def _attribution(
    description: str, project_url: str, *, other_languages: bool, third_parties: str = ""
) -> str:
    # La licencia de EDRDG pide reconocer el uso y la procedencia de los ficheros.
    text = (
        f"Esta base de datos se ha construido con {description}, propiedad del Electronic "
        "Dictionary Research and Development Group (EDRDG) y usado conforme a la licencia del Grupo "
        f"({EDRDG_LICENCE_URL}), Creative Commons Attribution-ShareAlike 4.0. "
        f"Página del proyecto: {project_url}."
    )
    if other_languages:
        text += (
            " Las traducciones a idiomas distintos del inglés están cubiertas por un copyright "
            "independiente que pertenece a sus compiladores."
        )
    if third_parties:
        text += f" Incluye material cuyo copyright conservan sus autores: {third_parties}."
    return text


JMDICT = Source(
    key="jmdict",
    topic="words",
    subject="palabras",
    multilingual=True,
    label="JMdict",
    url=JMDICT_URL,
    project_url=JMDICT_PROJECT_URL,
    database_name="kotoba.sqlite",
    attribution=_attribution(
        "el fichero de diccionario JMdict", JMDICT_PROJECT_URL, other_languages=True
    ),
)

JMNEDICT = Source(
    key="jmnedict",
    topic="names",
    subject="nombres propios",
    multilingual=False,
    label="JMnedict",
    url=JMNEDICT_URL,
    project_url=JMNEDICT_PROJECT_URL,
    database_name="names.sqlite",
    attribution=_attribution(
        "el fichero de nombres propios JMnedict", JMNEDICT_PROJECT_URL, other_languages=False
    ),
)

# El apartado 8 de la licencia de EDRDG lista a quienes conservan el copyright de parte del contenido de
# KANJIDIC2 y exige respetarlo.
KANJIDIC2 = Source(
    key="kanjidic2",
    topic="kanji",
    subject="kanji",
    multilingual=True,
    label="KANJIDIC2",
    url=KANJIDIC2_URL,
    project_url=KANJIDIC2_PROJECT_URL,
    database_name="kanji.sqlite",
    attribution=_attribution(
        "el fichero de kanji KANJIDIC2",
        KANJIDIC2_PROJECT_URL,
        other_languages=False,
        third_parties=(
            "los códigos SKIP (Jack Halpern, con licencia Creative Commons Attribution-NonCommercial-"
            "ShareAlike 4.0: solo para uso no comercial), la información pinyin (Christian Wittern y "
            "Koichi Yasuoka), los códigos de cuatro esquinas y la información de Morohashi (Urs App), "
            "los descriptores de Mark Spahn y Wolfgang Hadamitzky, las lecturas coreanas (Charles "
            "Muller), los códigos De Roo (Joseph De Roo), los significados en español (compilados por "
            "Francisco Gutierrez y aportados por Gabriel Sanroman) y los significados en francés "
            "(Alain Thierion)"
        ),
    ),
)

# Las fuentes que `kotoba build` construye y `kotoba info` describe.
SOURCES = {source.key: source for source in (JMDICT, JMNEDICT, KANJIDIC2)}
