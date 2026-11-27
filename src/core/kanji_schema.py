"""Esquema de la base de datos SQLite de kanji (KANJIDIC2).

Convenciones:

- Cada carácter es una fila de `character` con su kanji como clave. `stroke_count` es el recuento correcto
  y `stroke_miscounts` (lista JSON) los recuentos erróneos frecuentes que KANJIDIC2 añade a continuación.
- `radical` es el número del radical clásico (1 a 214). Los demás radicales (`nelson_c`), los códigos de
  otros juegos de caracteres, las variantes, las referencias a diccionarios y los códigos de consulta se
  guardan como listas JSON, porque se consultan poco y sirven sobre todo para mostrar la ficha.
- `frequency` es el puesto del kanji entre los 2.500 más usados en la prensa (1 es el más frecuente), y
  `jlpt` el nivel del examen anterior a 2010 (de 4, el más fácil, a 1). Ambos pueden faltar.
- `reading.type` es `ja_on`, `ja_kun`, `pinyin`, `korean_r`, `korean_h` o `vietnam`. En las lecturas
  japonesas, `norm` es la lectura en hiragana sin las marcas de KANJIDIC2 (`.` separa la parte que
  se escribe con kana, `-` indica prefijo o sufijo), de modo que `た.べる` se busca como `たべる`; en el
  resto de tipos es el texto en minúsculas. `nanori.norm` es la lectura en hiragana.
- `group_index` es el grupo de lecturas y significados (`rmgroup`) al que pertenece cada fila. En el
  fichero actual cada carácter tiene como máximo uno. No se guardan `on_type` ni `r_status` de las
  lecturas, que ningún carácter usa.
- `meaning.language` usa códigos ISO 639-2 (`eng`, `spa`, `fre`, `por`), como las demás bases.
- `meaning_fts` es un índice FTS5 de contenido externo sobre `meaning.text` que ignora tildes.
"""

SCHEMA_VERSION = 1

TABLES = ("meta", "character", "reading", "nanori", "meaning")

SCHEMA = """
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE character (
    literal          TEXT PRIMARY KEY,
    ucs              TEXT NOT NULL,
    radical          INTEGER NOT NULL,
    grade            INTEGER,
    stroke_count     INTEGER NOT NULL,
    stroke_miscounts TEXT NOT NULL,
    frequency        INTEGER,
    jlpt             INTEGER,
    radical_names    TEXT NOT NULL,
    other_radicals   TEXT NOT NULL,
    codepoints       TEXT NOT NULL,
    variants         TEXT NOT NULL,
    dictionary_refs  TEXT NOT NULL,
    query_codes      TEXT NOT NULL
);

CREATE TABLE reading (
    literal     TEXT NOT NULL REFERENCES character(literal),
    group_index INTEGER NOT NULL,
    position    INTEGER NOT NULL,
    type        TEXT NOT NULL,
    text        TEXT NOT NULL,
    norm        TEXT NOT NULL,
    PRIMARY KEY (literal, position)
);
CREATE INDEX reading_norm ON reading(norm);

CREATE TABLE nanori (
    literal  TEXT NOT NULL REFERENCES character(literal),
    position INTEGER NOT NULL,
    text     TEXT NOT NULL,
    norm     TEXT NOT NULL,
    PRIMARY KEY (literal, position)
);
CREATE INDEX nanori_norm ON nanori(norm);

CREATE TABLE meaning (
    id          INTEGER PRIMARY KEY,
    literal     TEXT NOT NULL REFERENCES character(literal),
    group_index INTEGER NOT NULL,
    position    INTEGER NOT NULL,
    language    TEXT NOT NULL,
    text        TEXT NOT NULL
);
CREATE INDEX meaning_literal ON meaning(literal, position);

CREATE VIRTUAL TABLE meaning_fts USING fts5(
    text,
    content = 'meaning',
    content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);
"""
