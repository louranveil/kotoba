"""Consulta de la base de datos de Kotoba, de solo lectura.

`Dictionary.lookup` decide la estrategia según la escritura de la consulta:

- Con kana o kanji: coincidencia exacta con una forma escrita o una lectura (el katakana y el hiragana
  se tratan igual) y, si sobra sitio, palabras que empiezan por la consulta.
- Con escritura latina: búsqueda de texto completo en las glosas, sin distinguir tildes ni mayúsculas.

Los resultados se ordenan por tipo de coincidencia, luego las palabras comunes y después por número de
entrada, de modo que el orden es estable entre ejecuciones.
"""

import json
import re
import sqlite3
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from kotoba.core import schema
from kotoba.core.kana import is_japanese, normalize_reading
from kotoba.core.model import (
    GlossView,
    KanjiForm,
    ReadingForm,
    SenseView,
    Word,
)

_WORD_PATTERN = re.compile(r"\w+", re.UNICODE)
_MAX_CODE_POINT = "\U0010ffff"

# La licencia de EDRDG exige actualizar los datos con regularidad; un servidor debe hacerlo al menos
# una vez al mes. Pasado este plazo, los adaptadores avisan de que conviene ejecutar `kotoba build --refresh`.
STALE_AFTER_DAYS = 30


class DatabaseError(Exception):
    """La base de datos no existe, no es de Kotoba o tiene un esquema incompatible."""


def _split(value: str) -> tuple[str, ...]:
    return tuple(value.split()) if value else ()


class Dictionary:
    """Acceso de solo lectura a una base construida con `kotoba build`."""

    def __init__(self, path: Path):
        path = Path(path)
        if not path.is_file():
            raise DatabaseError(f"no se encuentra la base de datos: {path} (ejecuta antes `kotoba build`)")
        self._connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            self._meta = dict(self._connection.execute("SELECT key, value FROM meta"))
        except sqlite3.DatabaseError as error:
            self._connection.close()
            raise DatabaseError(f"{path} no es una base de datos de Kotoba ({error})") from error
        version = self._meta.get("schema_version")
        if version != str(schema.SCHEMA_VERSION):
            self._connection.close()
            raise DatabaseError(
                f"{path} tiene la versión de esquema {version} y este Kotoba espera la {schema.SCHEMA_VERSION};"
                " reconstrúyela con `kotoba build`"
            )
        self._tags: dict[str, str] | None = None

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "Dictionary":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    @property
    def meta(self) -> dict[str, str]:
        """Procedencia de los datos: fechas, hash del fichero fuente, idiomas y atribución."""
        return dict(self._meta)

    @property
    def source_key(self) -> str:
        """Fuente de la base: `jmdict` (palabras) o `jmnedict` (nombres propios)."""
        return self._meta.get("source", "jmdict")

    @property
    def tags(self) -> dict[str, str]:
        """Descripción de cada código de etiqueta (`uk` -> "word usually written using kana alone")."""
        if self._tags is None:
            self._tags = dict(self._connection.execute("SELECT code, description FROM tag"))
        return dict(self._tags)

    def source_age_days(self, today: date | None = None) -> int | None:
        """Días desde la fecha de generación del fichero fuente, o None si la base no la registra."""
        created = self._meta.get(f"{self.source_key}_created")
        if not created:
            return None
        try:
            created_date = date.fromisoformat(created)
        except ValueError:
            return None
        # EDRDG fecha sus ficheros en UTC: en zonas horarias por detrás de UTC la fecha puede ser de "mañana".
        return max(0, ((today or date.today()) - created_date).days)

    def is_stale(self, today: date | None = None) -> bool:
        """Indica si los datos tienen más de `STALE_AFTER_DAYS` días."""
        age = self.source_age_days(today)
        return age is not None and age > STALE_AFTER_DAYS

    def get(self, entry_id: int, languages: Iterable[str] | None = None) -> Word | None:
        """Devuelve la entrada con ese número de JMdict, o None si no existe."""
        words = self._words([entry_id], self._language_list(languages))
        return words[0] if words else None

    def lookup(
        self, query: str, *, languages: Iterable[str] | None = None, limit: int = 20
    ) -> list[Word]:
        """Busca palabras por forma escrita, lectura o glosa."""
        query = query.strip()
        if not query or limit <= 0:
            return []
        wanted = self._language_list(languages)
        if is_japanese(query):
            ids = self._search_japanese(query, limit)
        else:
            ids = self._search_glosses(query, wanted, limit)
        return self._words(ids, wanted)

    @staticmethod
    def _language_list(languages: Iterable[str] | None) -> list[str] | None:
        return sorted(set(languages)) if languages is not None else None

    def _search_japanese(self, query: str, limit: int) -> list[int]:
        reading = normalize_reading(query)
        rows = self._connection.execute(
            """
            WITH hits(entry_id, rank, length) AS (
                SELECT entry_id, 0, length(text) FROM kanji WHERE text = :query
                UNION ALL
                SELECT entry_id, 0, length(text) FROM reading WHERE norm = :reading
                UNION ALL
                SELECT entry_id, 1, length(text) FROM kanji
                    WHERE text > :query AND text < :query_end
                UNION ALL
                SELECT entry_id, 1, length(text) FROM reading
                    WHERE norm > :reading AND norm < :reading_end
            )
            SELECT hits.entry_id
            FROM hits JOIN entry ON entry.id = hits.entry_id
            GROUP BY hits.entry_id
            ORDER BY MIN(hits.rank), entry.common DESC, MIN(hits.length), hits.entry_id
            LIMIT :limit
            """,
            {
                "query": query,
                "query_end": query + _MAX_CODE_POINT,
                "reading": reading,
                "reading_end": reading + _MAX_CODE_POINT,
                "limit": limit,
            },
        )
        return [entry_id for (entry_id,) in rows]

    def _search_glosses(self, query: str, languages: list[str] | None, limit: int) -> list[int]:
        tokens = _WORD_PATTERN.findall(query)
        if not tokens:
            return []
        # De más a menos estricta: la frase exacta, todas las palabras en cualquier orden y, solo si
        # nada coincide, la última palabra como prefijo ("explo" encuentra "explode").
        phrase = '"' + " ".join(tokens) + '"'
        conjunction = " AND ".join(f'"{token}"' for token in tokens)
        prefix = " AND ".join([f'"{token}"' for token in tokens[:-1]] + [f'"{tokens[-1]}"*'])
        wanted = query.casefold()
        for match in dict.fromkeys((phrase, conjunction, prefix)):
            ids = self._gloss_hits(match, wanted, languages, limit)
            if ids:
                return ids
        return []

    def _gloss_hits(
        self, match: str, wanted: str, languages: list[str] | None, limit: int
    ) -> list[int]:
        language_clause = ""
        parameters: dict[str, object] = {"match": match, "wanted": wanted, "limit": limit}
        if languages is not None:
            placeholders = ", ".join(f":language{index}" for index in range(len(languages)))
            language_clause = f"AND gloss.language IN ({placeholders})"
            parameters.update({f"language{index}": code for index, code in enumerate(languages)})
        # `bm25` solo funciona en la fila de FTS, no dentro de una agregación: se calcula en una
        # subconsulta materializada (SQLite 3.35 o posterior) y se agrupa fuera de ella.
        rows = self._connection.execute(
            f"""
            WITH matches AS MATERIALIZED (
                SELECT rowid AS gloss_id, bm25(gloss_fts) AS score
                FROM gloss_fts WHERE gloss_fts MATCH :match
            )
            SELECT sense.entry_id
            FROM matches
            JOIN gloss ON gloss.id = matches.gloss_id
            JOIN sense ON sense.id = gloss.sense_id
            JOIN entry ON entry.id = sense.entry_id
            WHERE 1 {language_clause}
            GROUP BY sense.entry_id
            ORDER BY
                MAX(lower(gloss.text) = :wanted OR lower(gloss.text) = 'to ' || :wanted) DESC,
                MIN(CASE WHEN lower(gloss.text) = :wanted OR lower(gloss.text) = 'to ' || :wanted
                         THEN sense.language_position END),
                entry.common DESC,
                MIN(matches.score),
                sense.entry_id
            LIMIT :limit
            """,
            parameters,
        )
        return [entry_id for (entry_id,) in rows]

    def _words(self, entry_ids: list[int], languages: list[str] | None) -> list[Word]:
        return [word for entry_id in entry_ids if (word := self._word(entry_id, languages))]

    def _word(self, entry_id: int, languages: list[str] | None) -> Word | None:
        connection = self._connection
        row = connection.execute(
            "SELECT common, pos FROM entry WHERE id = ?", (entry_id,)
        ).fetchone()
        if row is None:
            return None
        common, pos = row
        kanji = tuple(
            KanjiForm(text=text, info=_split(info), priority=_split(priority), common=bool(is_common))
            for text, info, priority, is_common in connection.execute(
                "SELECT text, info, priority, common FROM kanji WHERE entry_id = ? ORDER BY position",
                (entry_id,),
            )
        )
        readings = tuple(
            ReadingForm(
                text=text,
                no_kanji=bool(no_kanji),
                restrictions=tuple(json.loads(restrictions)),
                info=_split(info),
                priority=_split(priority),
                common=bool(is_common),
            )
            for text, no_kanji, restrictions, info, priority, is_common in connection.execute(
                "SELECT text, no_kanji, restrictions, info, priority, common FROM reading"
                " WHERE entry_id = ? ORDER BY position",
                (entry_id,),
            )
        )
        senses = []
        for sense in connection.execute(
            "SELECT id, language, pos, field, misc, dialect, notes, restrict_kanji, restrict_reading,"
            " xrefs, antonyms, loan_sources FROM sense WHERE entry_id = ? ORDER BY position",
            (entry_id,),
        ).fetchall():
            (sense_id, language, *rest) = sense
            if languages is not None and language not in languages:
                continue
            glosses = tuple(
                GlossView(text=text, type=gloss_type)
                for text, gloss_type in connection.execute(
                    "SELECT text, type FROM gloss WHERE sense_id = ? ORDER BY position", (sense_id,)
                )
            )
            pos_codes, field, misc, dialect, notes, stagk, stagr, xrefs, antonyms, loans = rest
            senses.append(
                SenseView(
                    language=language,
                    glosses=glosses,
                    pos=_split(pos_codes),
                    field=_split(field),
                    misc=_split(misc),
                    dialect=_split(dialect),
                    notes=tuple(json.loads(notes)),
                    restrict_kanji=tuple(json.loads(stagk)),
                    restrict_reading=tuple(json.loads(stagr)),
                    xrefs=tuple(json.loads(xrefs)),
                    antonyms=tuple(json.loads(antonyms)),
                    loan_sources=tuple(json.loads(loans)),
                )
            )
        return Word(
            id=entry_id,
            common=bool(common),
            pos=_split(pos),
            kanji=kanji,
            readings=readings,
            senses=tuple(senses),
        )
