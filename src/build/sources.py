"""Fuentes de datos que Kotoba descarga y la atribución que debe acompañarlas."""

# EDRDG sirve el mismo fichero desde ftp.edrdg.org, pero ese host presenta un certificado a nombre de
# otro dominio; www.edrdg.org lo sirve con un certificado válido y las mismas cabeceras.
JMDICT_URL = "https://www.edrdg.org/pub/Nihongo/JMdict.gz"

JMDICT_PROJECT_URL = "https://www.edrdg.org/wiki/JMdict-EDICT_Dictionary_Project.html"
EDRDG_LICENCE_URL = "https://www.edrdg.org/edrdg/licence.html"

# La licencia de EDRDG pide reconocer el uso y la procedencia de los ficheros. Esta frase se guarda en
# la tabla `meta` de cada base construida y la muestran los adaptadores.
ATTRIBUTION = (
    "This database was built from the JMdict dictionary file, the property of the Electronic Dictionary "
    "Research and Development Group (EDRDG), used in conformance with the Group's licence "
    f"({EDRDG_LICENCE_URL}), Creative Commons Attribution-ShareAlike 4.0. "
    f"Project page: {JMDICT_PROJECT_URL}. "
    "Translations in languages other than English are covered by separate copyright held by their "
    "compilers."
)
