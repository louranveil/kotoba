"""Consulta de la base de kanji de Kotoba (KANJIDIC2), de solo lectura.

`KanjiDictionary.lookup` decide la estrategia según la escritura de la consulta:

- Con kanji: la ficha de cada kanji distinto de la consulta, en el orden en que aparecen.
- Con kana: los kanji que tienen esa lectura (on, kun o nanori; el hiragana y el katakana se tratan
  igual y se ignoran las marcas de KANJIDIC2).
- Con escritura latina: búsqueda de texto completo en los significados, sin distinguir tildes ni
  mayúsculas.

Los kanji se ordenan por frecuencia (los más usados primero), luego por grado escolar, número de trazos y
carácter, de modo que el orden es estable entre ejecuciones.
"""

import json
from collections.abc import Iterable
from pathlib import Path

from kotoba.core import kanji_schema
from kotoba.core.ftsquery import match_variants
from kotoba.core.kana import has_kana, is_japanese, is_kanji_char, normalize_reading
from kotoba.core.model import KanjiCharacter, KanjiMeaning, KanjiReading
from kotoba.core.sourcedb import SourceDatabase

_ORDER = (
    "character.frequency IS NULL, character.frequency, character.grade IS NULL, character.grade,"
    " character.stroke_count, character.literal"
)


class KanjiDictionary(SourceDatabase):
    """Acceso de solo lectura a una base de kanji construida con `kotoba build --source kanji`."""

    default_source_key = "kanjidic2"

    def __init__(self, path: Path):
        super().__init__(path, kanji_schema.SCHEMA_VERSION)

    def get(self, literal: str, languages: Iterable[str] | None = None) -> KanjiCharacter | None:
        """Devuelve la ficha de ese kanji, o None si KANJIDIC2 no lo incluye."""
        return self._character(literal, self._language_list(languages))

    def lookup(
        self, query: str, *, languages: Iterable[str] | None = None, limit: int = 20
    ) -> list[KanjiCharacter]:
        """Busca kanji por carácter, lectura o significado."""
        query = query.strip()
        if not query or limit <= 0:
            return []
        wanted = self._language_list(languages)
        if is_japanese(query):
            literals = self._search_japanese(query, limit)
        else:
            literals = self._search_meanings(query, wanted, limit)
        return [item for literal in literals if (item := self._character(literal, wanted))]

    @staticmethod
    def _language_list(languages: Iterable[str] | None) -> list[str] | None:
        return sorted(set(languages)) if languages is not None else None

    def _search_japanese(self, query: str, limit: int) -> list[str]:
        characters = list(dict.fromkeys(char for char in query if is_kanji_char(char)))
        if characters:
            found = self._existing(characters)
            return [char for char in characters if char in found][:limit]
        if not has_kana(query):
            return []
        rows = self._connection.execute(
            f"""
            SELECT character.literal FROM character
            WHERE character.literal IN (
                SELECT literal FROM reading WHERE norm = :reading AND type IN ('ja_on', 'ja_kun')
                UNION
                SELECT literal FROM nanori WHERE norm = :reading
            )
            ORDER BY {_ORDER}
            LIMIT :limit
            """,
            {"reading": normalize_reading(query), "limit": limit},
        )
        return [literal for (literal,) in rows]

    def _existing(self, characters: list[str]) -> set[str]:
        marks = ", ".join("?" * len(characters))
        rows = self._connection.execute(
            f"SELECT literal FROM character WHERE literal IN ({marks})", characters
        )
        return {literal for (literal,) in rows}

    def _search_meanings(self, query: str, languages: list[str] | None, limit: int) -> list[str]:
        wanted = query.casefold()
        # De más a menos estricta; solo si nada coincide se prueba la siguiente.
        for match in match_variants(query):
            literals = self._meaning_hits(match, wanted, languages, limit)
            if literals:
                return literals
        return []

    def _meaning_hits(
        self, match: str, wanted: str, languages: list[str] | None, limit: int
    ) -> list[str]:
        language_clause = ""
        parameters: dict[str, object] = {"match": match, "wanted": wanted, "limit": limit}
        if languages is not None:
            placeholders = ", ".join(f":language{index}" for index in range(len(languages)))
            language_clause = f"AND meaning.language IN ({placeholders})"
            parameters.update({f"language{index}": code for index, code in enumerate(languages)})
        # `bm25` solo funciona en la fila de FTS, no dentro de una agregación: se calcula en una
        # subconsulta materializada (SQLite 3.35 o posterior) y se agrupa fuera de ella.
        rows = self._connection.execute(
            f"""
            WITH matches AS MATERIALIZED (
                SELECT rowid AS meaning_id, bm25(meaning_fts) AS score
                FROM meaning_fts WHERE meaning_fts MATCH :match
            )
            SELECT character.literal
            FROM matches
            JOIN meaning ON meaning.id = matches.meaning_id
            JOIN character ON character.literal = meaning.literal
            WHERE 1 {language_clause}
            GROUP BY character.literal
            ORDER BY
                MAX(lower(meaning.text) = :wanted) DESC,
                {_ORDER},
                MIN(matches.score)
            LIMIT :limit
            """,
            parameters,
        )
        return [literal for (literal,) in rows]

    def _character(self, literal: str, languages: list[str] | None) -> KanjiCharacter | None:
        connection = self._connection
        row = connection.execute(
            "SELECT ucs, radical, grade, stroke_count, stroke_miscounts, frequency, jlpt, radical_names,"
            " other_radicals, codepoints, variants, dictionary_refs, query_codes"
            " FROM character WHERE literal = ?",
            (literal,),
        ).fetchone()
        if row is None:
            return None
        (ucs, radical, grade, strokes, miscounts, frequency, jlpt, *lists) = row
        names, others, codepoints, variants, references, codes = (
            tuple(json.loads(value)) for value in lists
        )
        readings = tuple(
            KanjiReading(type=reading_type, text=text)
            for reading_type, text in connection.execute(
                "SELECT type, text FROM reading WHERE literal = ? ORDER BY position", (literal,)
            )
        )
        nanori = tuple(
            text
            for (text,) in connection.execute(
                "SELECT text FROM nanori WHERE literal = ? ORDER BY position", (literal,)
            )
        )
        meanings = tuple(
            KanjiMeaning(language=language, text=text)
            for language, text in connection.execute(
                "SELECT language, text FROM meaning WHERE literal = ? ORDER BY position", (literal,)
            )
            if languages is None or language in languages
        )
        return KanjiCharacter(
            literal=literal,
            ucs=ucs,
            radical=radical,
            grade=grade,
            stroke_count=strokes,
            stroke_miscounts=tuple(json.loads(miscounts)),
            frequency=frequency,
            jlpt=jlpt,
            radical_names=names,
            other_radicals=others,
            codepoints=codepoints,
            variants=variants,
            dictionary_refs=references,
            query_codes=codes,
            readings=readings,
            nanori=nanori,
            meanings=meanings,
        )
