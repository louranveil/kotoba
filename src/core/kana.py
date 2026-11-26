"""Utilidades de escritura japonesa: detección de scripts y normalización de kana.

La búsqueda por lectura debe encontrar una palabra tanto si se escribe en hiragana como en katakana,
y tanto con caracteres de ancho completo como de medio ancho. Por eso todo texto que se compara con
una lectura pasa antes por `normalize_reading`.
"""

import unicodedata

# Distancia entre un carácter hiragana y su katakana equivalente (U+3041 -> U+30A1).
_KATAKANA_OFFSET = 0x60
_KATAKANA_FIRST = 0x30A1  # ァ
_KATAKANA_LAST = 0x30F6  # ヶ
_ITERATION_KATAKANA = {0x30FD: 0x309D, 0x30FE: 0x309E}  # ヽ ヾ -> ゝ ゞ

_KANA_RANGES = (
    (0x3040, 0x309F),  # hiragana
    (0x30A0, 0x30FF),  # katakana
    (0x31F0, 0x31FF),  # extensiones fonéticas del katakana
    (0xFF66, 0xFF9F),  # katakana de medio ancho
)
_KANJI_RANGES = (
    (0x3400, 0x4DBF),  # extensión A
    (0x4E00, 0x9FFF),  # ideogramas unificados
    (0xF900, 0xFAFF),  # compatibilidad
    (0x20000, 0x2FA1F),  # extensiones B en adelante y compatibilidad
)
_KANJI_EXTRA = (0x3005, 0x3006, 0x3007)  # 々 〆 〇


def _in_ranges(code: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(low <= code <= high for low, high in ranges)


def is_kana_char(char: str) -> bool:
    """Indica si el carácter es hiragana o katakana (incluye la marca de vocal larga ー)."""
    return _in_ranges(ord(char), _KANA_RANGES)


def is_kanji_char(char: str) -> bool:
    """Indica si el carácter es un ideograma han."""
    code = ord(char)
    return code in _KANJI_EXTRA or _in_ranges(code, _KANJI_RANGES)


def has_kana(text: str) -> bool:
    return any(is_kana_char(char) for char in text)


def has_kanji(text: str) -> bool:
    return any(is_kanji_char(char) for char in text)


def is_japanese(text: str) -> bool:
    """Indica si el texto contiene algún carácter japonés (kana o kanji)."""
    return has_kana(text) or has_kanji(text)


def to_hiragana(text: str) -> str:
    """Convierte el katakana de ancho completo a hiragana; el resto de caracteres no cambia.

    La marca de vocal larga ー no se toca: existe igual en ambos silabarios.
    """
    converted = []
    for char in text:
        code = ord(char)
        if _KATAKANA_FIRST <= code <= _KATAKANA_LAST:
            converted.append(chr(code - _KATAKANA_OFFSET))
        elif code in _ITERATION_KATAKANA:
            converted.append(chr(_ITERATION_KATAKANA[code]))
        else:
            converted.append(char)
    return "".join(converted)


def normalize_reading(text: str) -> str:
    """Forma canónica para comparar lecturas: ancho completo (NFKC) y todo en hiragana."""
    return to_hiragana(unicodedata.normalize("NFKC", text)).strip()
