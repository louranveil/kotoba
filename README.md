# Kotoba 言葉

An offline Japanese dictionary built on the open data of the [Electronic Dictionary Research and Development Group](https://www.edrdg.org/) (EDRDG), the same sources that power [Jisho.org](https://jisho.org/about).

Kotoba downloads the dictionary files on your machine, builds a local SQLite database from them, and answers lookups by kanji, kana, or meaning, with no network access and no web scraping. It is a Python library with a command-line interface; other front ends (an MCP server, an API, a web page) can be added on top of the same core.

> **Status: alpha.** Word lookup with JMdict works. Names, kanji, radicals, text segmentation, and the MCP server are planned; see the [roadmap](#roadmap).

## Why

- **Offline and reproducible.** The database is built from files published by EDRDG, and it records the SHA-256 of the file it came from.
- **Multilingual glosses.** The full JMdict carries English glosses and also Spanish, German, French, Russian, Hungarian, Dutch, Swedish, and Slovenian ones for part of the entries (about 68,000 Spanish glosses in the November 2026 file). EDRDG matches the non-English glosses to the Japanese headwords automatically, without aligning senses, so they are less reliable than the English ones: check them before relying on them.
- **Small core.** Python 3.11 or later and the standard library only; there are no runtime dependencies.
- **Generic.** Nothing in Kotoba is tied to a project; it was written to help translate Japanese games, but it is a general dictionary tool.

## Install

Kotoba is not on PyPI yet. From a clone of this repository:

```text
pip install .
```

This installs the `kotoba` command and the `kotoba` Python package.

## Quick start

Download JMdict (about 22 MB) and build the database (a minute or less, depending on the machine):

```text
kotoba build
```

Look things up by kanji, kana (hiragana and katakana are interchangeable), or meaning:

```text
$ kotoba lookup 魔法使い --limit 1 --lang spa,eng
魔法使い 【まほうつかい】 [common]
  forms: 魔法使い, 魔法遣い (rK), 魔法使 (sK), 魔法つかい (sK), まほう使い (sK)
  eng 1. (n) magician; wizard; sorcerer; witch; mage
  spa 1. mago; hechicero; brujo

$ kotoba lookup "to eat" --limit 2 --lang eng
喫する 【きっする】 [common]
  eng 1. (vs-s, vt) to eat; to drink; to smoke; to take
  eng 2. (vs-s, vt) to suffer (e.g. defeat); to receive a blow

召し上がる 【めしあがる】 [common]
  forms: 召し上がる, 召しあがる (sK), 召上がる (sK), 召し上る (sK)
  eng 1. (v5r, vt) [hon] to eat; to drink
```

The bracketed codes are JMdict tags: `n` noun, `vt` transitive verb, `hon` honorific, `sK` search-only kanji form, `rK` rarely used kanji form. `kotoba info` prints the attribution, and the full tag descriptions are stored in the database (`tag` table).

Useful options:

| Command | Option | Meaning |
|---|---|---|
| `build` | `--languages eng,spa` | Keep only these [ISO 639-2](https://www.loc.gov/standards/iso639-2/) gloss languages; the database shrinks from about 200 MB to about 100 MB. |
| `build` | `--refresh` | Ask EDRDG whether JMdict changed and download it only if so. |
| `build` | `--force` | Rebuild even if the database is already up to date. |
| `build` | `--jmdict-file FILE` | Build from a local JMdict file (plain or `.gz`) instead of downloading. |
| `lookup` | `--lang spa,eng` | Languages to search and show. |
| `lookup` | `--limit N` | Maximum number of results (default 10). |
| `lookup` | `--json` | Print the results as JSON. |
| all | `--data-dir DIR` | Where the downloads and the database live. |

`kotoba info` shows where the data came from, its date, and its age. `lookup` exits with code 1 when nothing is found and 2 on errors.

### Where the data lives

By default in the user data directory (`%LOCALAPPDATA%\kotoba` on Windows, `~/Library/Application Support/kotoba` on macOS, `$XDG_DATA_HOME/kotoba` or `~/.local/share/kotoba` elsewhere). Set `KOTOBA_DATA_DIR` or pass `--data-dir` to use another folder. The downloaded files and the database are never part of this repository.

### Keeping the data current

The EDRDG licence requires software that uses its files to provide a way to update them regularly. Run `kotoba build --refresh` at least once a month; `kotoba lookup` and `kotoba info` print a warning when the data is more than 30 days old.

## How lookups work

- A query with kana or kanji matches an exact written form or reading first, then words that start with it. Katakana and hiragana are folded together, so `パン` and `ぱん` are the same query.
- A query in Latin letters searches the glosses (case and accent insensitive, so `senal` finds `señal`): exact phrase, then all the words, then the last word as a prefix.
- Results are ordered by match type, then by how early the matching meaning appears, then common words first.

Romaji input (`kotoba` as a query for 言葉) is not supported yet.

## Python API

```python
from kotoba import paths
from kotoba.core.dictionary import Dictionary

with Dictionary(paths.database_path(paths.resolve_data_dir())) as dictionary:
    for word in dictionary.lookup("言葉", languages={"spa"}):
        print(word.headword, [reading.text for reading in word.readings])
        for sense in word.senses:
            print(" ", sense.language, [gloss.text for gloss in sense.glosses])
```

The API is not stable before version 1.0.

## Data and licences

Kotoba's code is released under the [MIT License](LICENSE). It does not include any dictionary data: the files are downloaded from EDRDG on your machine.

This software uses the JMdict dictionary file, the property of the Electronic Dictionary Research and Development Group, used in conformance with the Group's [licence](https://www.edrdg.org/edrdg/licence.html) (Creative Commons Attribution-ShareAlike 4.0). The translations into languages other than English are covered by separate copyright held by their compilers. See [NOTICE](NOTICE) for the full attribution.

A database built by Kotoba is a derived work under CC BY-SA 4.0, so databases are not distributed with the code, and each one records the attribution in its `meta` table.

## Development

```text
pip install -e .
python -m unittest discover -s tests
```

The tests need no network access: they use a small hand-written JMdict sample in `tests/data/` and a local HTTP server. The source files sit directly in `src/` and are installed as the package `kotoba`:

| Path | Purpose |
|---|---|
| `src/build/` | Download with cache and manifest, JMdict reader, database builder, and the `build` pipeline. |
| `src/core/` | Database schema, lookups, kana helpers, and result types, independent of any front end. |
| `src/cli.py` | The command-line adapter. |
| `src/paths.py` | Location of the local data. |

## Roadmap

1. JMnedict (proper names), KANJIDIC2 (kanji readings and meanings), and RADKFILE/KRADFILE (kanji by radicals).
2. Text segmentation with MeCab, so a whole line of Japanese text can be split into words and looked up.
3. An MCP server exposing the lookups to AI assistants.
4. Example sentences from Tatoeba.
5. Optionally, stroke order from KanjiVG, then an HTTP API or a web page.
