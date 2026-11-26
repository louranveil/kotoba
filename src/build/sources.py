"""Fuentes de datos que Kotoba descarga y la atribución que debe acompañarlas."""

# EDRDG sirve el mismo fichero desde ftp.edrdg.org, pero ese host presenta un certificado a nombre de
# otro dominio; www.edrdg.org lo sirve con un certificado válido y las mismas cabeceras.
JMDICT_URL = "https://www.edrdg.org/pub/Nihongo/JMdict.gz"

JMDICT_PROJECT_URL = "https://www.edrdg.org/wiki/JMdict-EDICT_Dictionary_Project.html"
EDRDG_LICENCE_URL = "https://www.edrdg.org/edrdg/licence.html"

# La licencia de EDRDG pide reconocer el uso y la procedencia de los ficheros. Esta frase se guarda en
# la tabla `meta` de cada base construida y la muestran los adaptadores.
ATTRIBUTION = (
    "Esta base de datos se ha construido con el fichero de diccionario JMdict, propiedad del Electronic "
    "Dictionary Research and Development Group (EDRDG) y usado conforme a la licencia del Grupo "
    f"({EDRDG_LICENCE_URL}), Creative Commons Attribution-ShareAlike 4.0. "
    f"Página del proyecto: {JMDICT_PROJECT_URL}. "
    "Las traducciones a idiomas distintos del inglés están cubiertas por un copyright independiente que "
    "pertenece a sus compiladores."
)
