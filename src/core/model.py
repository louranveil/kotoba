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
