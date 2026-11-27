"""Consultas FTS5 a partir del texto que escribe el usuario, comunes a todas las bases."""

import re

_WORD_PATTERN = re.compile(r"\w+", re.UNICODE)


def match_variants(query: str) -> list[str]:
    """Expresiones `MATCH` de la más estricta a la menos, sin repetir; vacío si no hay palabras.

    Son la frase exacta, todas las palabras en cualquier orden y la última palabra como prefijo
    ("explo" encuentra "explode"). Quien busca prueba cada una por orden y se queda con la primera que
    devuelve resultados. Las palabras van entre comillas, de modo que ningún carácter de la consulta se
    interpreta como operador de FTS5.
    """
    tokens = _WORD_PATTERN.findall(query)
    if not tokens:
        return []
    phrase = '"' + " ".join(tokens) + '"'
    conjunction = " AND ".join(f'"{token}"' for token in tokens)
    prefix = " AND ".join([f'"{token}"' for token in tokens[:-1]] + [f'"{tokens[-1]}"*'])
    return list(dict.fromkeys((phrase, conjunction, prefix)))
