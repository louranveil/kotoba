"""Esquema de la base de datos SQLite de Kotoba.

Convenciones:

- Las listas de códigos cortos (`pos`, `field`, `misc`, `dialect`, `info`, `priority`) se guardan como
  texto separado por espacios, vacío si no hay ninguno. Los códigos de JMdict no contienen espacios.
- Los datos poco consultados (referencias cruzadas, antónimos, fuentes de préstamo, restricciones) se
  guardan como una lista JSON.
- `sense.position` ordena los sentidos de una entrada y `sense.language_position` los ordena dentro de
  su idioma: JMdict añade los sentidos de cada idioma como un bloque aparte, así que la posición
  absoluta de un sentido español depende de cuántos sentidos ingleses haya, y la posición dentro del
  idioma es la que permite decir "es la primera acepción".
- `reading.norm` es la lectura en hiragana de ancho completo (ver `kotoba.core.kana.normalize_reading`);
  las búsquedas por lectura comparan contra esa columna para que katakana e hiragana coincidan.
- `entry.common` y los `common` de cada forma siguen las prioridades que EDRDG marca con "(P)".
- `gloss_fts` es un índice FTS5 de contenido externo sobre `gloss.text` que ignora tildes, de modo que
  "senal" encuentra "señal".
"""

SCHEMA_VERSION = 1

TABLES = ("meta", "tag", "entry", "kanji", "reading", "sense", "gloss")

SCHEMA = """
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE tag (
    code        TEXT PRIMARY KEY,
    description TEXT NOT NULL
);

CREATE TABLE entry (
    id     INTEGER PRIMARY KEY,
    common INTEGER NOT NULL,
    pos    TEXT NOT NULL
);

CREATE TABLE kanji (
    entry_id INTEGER NOT NULL REFERENCES entry(id),
    position INTEGER NOT NULL,
    text     TEXT NOT NULL,
    info     TEXT NOT NULL,
    priority TEXT NOT NULL,
    common   INTEGER NOT NULL,
    PRIMARY KEY (entry_id, position)
);
CREATE INDEX kanji_text ON kanji(text);

CREATE TABLE reading (
    entry_id     INTEGER NOT NULL REFERENCES entry(id),
    position     INTEGER NOT NULL,
    text         TEXT NOT NULL,
    norm         TEXT NOT NULL,
    no_kanji     INTEGER NOT NULL,
    restrictions TEXT NOT NULL,
    info         TEXT NOT NULL,
    priority     TEXT NOT NULL,
    common       INTEGER NOT NULL,
    PRIMARY KEY (entry_id, position)
);
CREATE INDEX reading_norm ON reading(norm);

CREATE TABLE sense (
    id               INTEGER PRIMARY KEY,
    entry_id         INTEGER NOT NULL REFERENCES entry(id),
    position         INTEGER NOT NULL,
    language_position INTEGER NOT NULL,
    language         TEXT NOT NULL,
    pos              TEXT NOT NULL,
    field            TEXT NOT NULL,
    misc             TEXT NOT NULL,
    dialect          TEXT NOT NULL,
    notes            TEXT NOT NULL,
    restrict_kanji   TEXT NOT NULL,
    restrict_reading TEXT NOT NULL,
    xrefs            TEXT NOT NULL,
    antonyms         TEXT NOT NULL,
    loan_sources     TEXT NOT NULL
);
CREATE INDEX sense_entry ON sense(entry_id, position);

CREATE TABLE gloss (
    id       INTEGER PRIMARY KEY,
    sense_id INTEGER NOT NULL REFERENCES sense(id),
    position INTEGER NOT NULL,
    language TEXT NOT NULL,
    text     TEXT NOT NULL,
    type     TEXT
);
CREATE INDEX gloss_sense ON gloss(sense_id, position);

CREATE VIRTUAL TABLE gloss_fts USING fts5(
    text,
    content = 'gloss',
    content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);
"""
