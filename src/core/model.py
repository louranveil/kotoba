"""Tipos de resultado de las consultas, pensados para serializarse sin depender de SQLite."""

from dataclasses import dataclass


@dataclass(frozen=True)
class KanjiForm:
    text: str
    info: tuple[str, ...]
    priority: tuple[str, ...]
    common: bool


@dataclass(frozen=True)
class ReadingForm:
    text: str
    no_kanji: bool
    restrictions: tuple[str, ...]
    info: tuple[str, ...]
    priority: tuple[str, ...]
    common: bool


@dataclass(frozen=True)
class GlossView:
    text: str
    type: str | None


@dataclass(frozen=True)
class SenseView:
    language: str
    glosses: tuple[GlossView, ...]
    pos: tuple[str, ...]
    field: tuple[str, ...]
    misc: tuple[str, ...]
    dialect: tuple[str, ...]
    notes: tuple[str, ...]
    restrict_kanji: tuple[str, ...]
    restrict_reading: tuple[str, ...]
    xrefs: tuple[str, ...]
    antonyms: tuple[str, ...]
    loan_sources: tuple[dict, ...]


@dataclass(frozen=True)
class Word:
    """Una entrada del diccionario con sus formas escritas, lecturas y sentidos."""

    id: int
    common: bool
    pos: tuple[str, ...]
    kanji: tuple[KanjiForm, ...]
    readings: tuple[ReadingForm, ...]
    senses: tuple[SenseView, ...]

    @property
    def headword(self) -> str:
        """La forma principal: el primer kanji, o la primera lectura si no hay kanji."""
        if self.kanji:
            return self.kanji[0].text
        return self.readings[0].text if self.readings else ""


@dataclass(frozen=True)
class KanjiReading:
    type: str
    """`ja_on`, `ja_kun`, `pinyin`, `korean_r`, `korean_h` o `vietnam`."""
    text: str
    """Tal como la escribe KANJIDIC2: en las lecturas kun, `.` separa el okurigana y `-` marca afijos."""


@dataclass(frozen=True)
class KanjiMeaning:
    language: str
    text: str


@dataclass(frozen=True)
class KanjiCharacter:
    """La ficha de un kanji: trazos, radical, nivel, lecturas y significados."""

    literal: str
    ucs: str
    radical: int
    grade: int | None
    stroke_count: int
    stroke_miscounts: tuple[int, ...]
    frequency: int | None
    jlpt: int | None
    radical_names: tuple[str, ...]
    other_radicals: tuple[dict, ...]
    codepoints: tuple[dict, ...]
    variants: tuple[dict, ...]
    dictionary_refs: tuple[dict, ...]
    query_codes: tuple[dict, ...]
    readings: tuple[KanjiReading, ...]
    nanori: tuple[str, ...]
    meanings: tuple[KanjiMeaning, ...]

    def readings_of(self, *types: str) -> tuple[str, ...]:
        """Lecturas de esos tipos (`ja_on`, `ja_kun`...) en el orden de KANJIDIC2."""
        return tuple(reading.text for reading in self.readings if reading.type in types)
