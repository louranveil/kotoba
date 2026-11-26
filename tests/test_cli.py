import contextlib
import dataclasses
import io
import json
import unittest
from datetime import date
from unittest import mock

from kotoba import __version__, cli
from kotoba.build import download, pipeline
from kotoba.build.sources import JMDICT_URL, JMNEDICT_URL
from kotoba.core.model import GlossView, KanjiForm, ReadingForm, SenseView, Word
from support import TemporaryDirectoryTestCase


def run(*argv):
    """Ejecuta la CLI y devuelve (código de salida, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def sense(language="eng", glosses=("word",), **fields):
    defaults = dict(
        pos=(), field=(), misc=(), dialect=(), notes=(), restrict_kanji=(), restrict_reading=(),
        xrefs=(), antonyms=(), loan_sources=(),
    )
    defaults.update(fields)
    return SenseView(language=language, glosses=tuple(GlossView(g, None) for g in glosses), **defaults)


def word(senses=(), kanji=(), readings=("ことば",), common=False):
    return Word(
        id=1,
        common=common,
        pos=(),
        kanji=tuple(KanjiForm(text, info, (), False) for text, info in kanji),
        readings=tuple(ReadingForm(text, False, (), (), (), False) for text in readings),
        senses=tuple(senses),
    )


class FormatWordTest(unittest.TestCase):
    def test_word_with_kanji_shows_the_readings_and_the_common_mark(self):
        text = cli.format_word(word([sense()], kanji=[("言葉", ())], common=True))
        self.assertEqual(text.splitlines()[0], "言葉 【ことば】 [común]")

    def test_kana_only_word_shows_just_the_reading(self):
        text = cli.format_word(word([sense()], readings=("パン",)))
        self.assertEqual(text.splitlines()[0], "パン")

    def test_several_kanji_forms_are_listed_with_their_codes(self):
        text = cli.format_word(word([sense()], kanji=[("言葉", ()), ("詞", ("iK",))]))
        self.assertIn("  formas: 言葉, 詞 (iK)", text.splitlines())

    def test_senses_are_numbered_within_each_language(self):
        senses = [
            sense("eng", ("one",)),
            sense("eng", ("two",)),
            sense("spa", ("uno",)),
        ]
        lines = cli.format_word(word(senses)).splitlines()
        self.assertEqual(lines[1:], ["  eng 1. one", "  eng 2. two", "  spa 1. uno"])

    def test_tags_notes_and_references_are_shown(self):
        entry = sense(
            glosses=("to eat", "to live on"),
            pos=("v1", "vt"),
            misc=("uk",),
            field=("food",),
            notes=("also used for medicine",),
            xrefs=("食う・1",),
            antonyms=("飲む・1",),
        )
        line = cli.format_word(word([entry])).splitlines()[1]
        self.assertEqual(
            line,
            "  eng 1. (v1, vt) [uk, food] to eat; to live on -- also used for medicine"
            " (véase 食う・1) (ant. 飲む・1)",
        )

    def test_entry_pos_is_shown_when_no_visible_sense_has_one(self):
        entry = word([sense("spa", ("palabra",))])
        entry = dataclasses.replace(entry, pos=("n",))
        self.assertEqual(
            cli.format_word(entry).splitlines(), ["ことば", "  (n)", "  spa 1. palabra"]
        )

    def test_entry_pos_is_not_repeated_when_a_sense_shows_it(self):
        entry = dataclasses.replace(word([sense(pos=("n",))]), pos=("n",))
        self.assertEqual(cli.format_word(entry).count("(n)"), 1)

    def test_word_without_senses_says_so(self):
        text = cli.format_word(word([]))
        self.assertIn("(sin glosas en los idiomas seleccionados)", text)


class CommandTestCase(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.data_dir = self.directory / "data"
        self.source = self.mini_jmdict_gz()

    def build(self, *extra):
        return run(
            "build", "--data-dir", str(self.data_dir), "--jmdict-file", str(self.source), *extra
        )

    def lookup(self, query, *extra):
        return run("lookup", "--data-dir", str(self.data_dir), query, *extra)


class BuildCommandTest(CommandTestCase):
    def test_builds_and_reports_the_steps(self):
        code, out, err = self.build()
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("Construyendo la base de datos de palabras...", out)
        self.assertIn("5 entradas", out)

    def test_second_build_says_it_is_up_to_date(self):
        self.build()
        code, out, _ = self.build()
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("ya está al día", out)

    def test_messages_are_flushed_as_they_are_printed(self):
        class CountingStream(io.StringIO):
            flushes = 0

            def flush(self):
                type(self).flushes += 1
                super().flush()

        out = CountingStream()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            cli.main(
                ["build", "--data-dir", str(self.data_dir), "--jmdict-file", str(self.source)]
            )
        self.assertGreaterEqual(CountingStream.flushes, 3)  # una vez por cada mensaje

    def test_force_rebuilds(self):
        self.build()
        _, out, _ = self.build("--force")
        self.assertIn("Construyendo la base de datos de palabras...", out)

    def test_languages_option_is_applied(self):
        self.build("--languages", "spa, ENG")
        _, out, _ = run("info", "--data-dir", str(self.data_dir))
        self.assertIn("Idiomas:        eng,spa", out)

    def test_missing_local_file_is_reported_as_an_error(self):
        code, _, err = run(
            "build", "--data-dir", str(self.data_dir), "--jmdict-file", str(self.directory / "no.gz")
        )
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("kotoba: error:", err)
        self.assertIn("no.gz", err)

    def test_download_errors_are_reported_without_a_traceback(self):
        with mock.patch("kotoba.build.download.fetch", side_effect=download.DownloadError("offline")):
            code, _, err = run("build", "--data-dir", str(self.data_dir))
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertEqual(err.strip(), "kotoba: error: offline")

    def test_invalid_jmdict_is_reported_as_an_error(self):
        broken = self.directory / "broken.xml"
        broken.write_text("<other/>", encoding="utf-8")
        code, _, err = run(
            "build", "--data-dir", str(self.data_dir), "--jmdict-file", str(broken)
        )
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("kotoba: error:", err)


class LookupCommandTest(CommandTestCase):
    def setUp(self):
        super().setUp()
        self.build()

    def test_prints_the_entry(self):
        code, out, _ = self.lookup("言葉")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("言葉 【ことば】 [común]", out)
        self.assertIn("eng 1. (n) word; words; language", out)
        self.assertIn("spa 1. palabra; lengua", out)

    def test_language_option_limits_the_senses_shown(self):
        _, out, _ = self.lookup("言葉", "--lang", "spa")
        self.assertIn("spa 1. palabra", out)
        self.assertNotIn("eng 1.", out)

    def test_searching_by_meaning(self):
        code, out, _ = self.lookup("bread")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("パン", out)

    def test_json_output_is_valid_and_keeps_japanese(self):
        code, out, _ = self.lookup("言葉", "--json")
        self.assertEqual(code, cli.EXIT_OK)
        data = json.loads(out)
        self.assertEqual(data[0]["id"], 1000001)
        self.assertEqual(data[0]["kanji"][0]["text"], "言葉")
        self.assertIn("言葉", out)  # sin escapes \uXXXX

    def test_json_output_for_no_results_is_an_empty_list(self):
        code, out, err = self.lookup("存在しない", "--json")
        self.assertEqual(code, cli.EXIT_NO_RESULTS)
        self.assertEqual(json.loads(out), [])

    def test_no_results_exit_with_code_one_and_a_message_on_stderr(self):
        code, out, err = self.lookup("存在しない")
        self.assertEqual(code, cli.EXIT_NO_RESULTS)
        self.assertEqual(out, "")
        self.assertIn("sin resultados", err)

    def test_limit_option(self):
        _, out, _ = self.lookup("あ", "--limit", "1")
        self.assertLessEqual(out.count("【"), 1)

    def test_missing_database_suggests_building_it(self):
        code, _, err = run("lookup", "--data-dir", str(self.directory / "empty"), "言葉")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("kotoba build", err)

    def test_stale_data_prints_a_warning_on_stderr_only(self):
        with mock.patch("kotoba.cli._today", return_value=date(2027, 1, 30)):
            code, out, err = self.lookup("言葉")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("aviso", err)
        self.assertIn("kotoba build --refresh", err)
        self.assertNotIn("aviso", out)

    def test_fresh_data_prints_no_warning(self):
        with mock.patch("kotoba.cli._today", return_value=date(2026, 11, 27)):
            _, _, err = self.lookup("言葉")
        self.assertEqual(err, "")


class InfoCommandTest(CommandTestCase):
    def setUp(self):
        super().setUp()
        self.build()

    def test_shows_provenance_and_attribution(self):
        with mock.patch("kotoba.cli._today", return_value=date(2026, 11, 28)):
            code, out, err = run("info", "--data-dir", str(self.data_dir))
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("Entradas:       5", out)
        self.assertIn("Fichero creado: 2026-11-26 (hace 2 días)", out)
        self.assertIn("SHA-256 fuente: ", out)
        self.assertIn("Electronic Dictionary Research and Development Group", out)
        self.assertEqual(err, "")

    def test_warns_when_the_data_is_stale(self):
        with mock.patch("kotoba.cli._today", return_value=date(2027, 3, 1)):
            _, _, err = run("info", "--data-dir", str(self.data_dir))
        self.assertIn("aviso", err)

    def test_missing_database_is_an_error(self):
        code, _, err = run("info", "--data-dir", str(self.directory / "empty"))
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("kotoba build", err)


class NamesCommandTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.data_dir = self.directory / "data"
        self.words = self.mini_jmdict_gz()
        self.names = self.mini_jmnedict_gz()

    def build(self, *extra):
        return run("build", "--data-dir", str(self.data_dir), *extra)

    def build_both(self):
        return self.build("--jmdict-file", str(self.words), "--jmnedict-file", str(self.names))

    def test_a_names_file_builds_only_the_names_database(self):
        code, out, _ = self.build("--jmnedict-file", str(self.names))
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("Construyendo la base de datos de nombres propios...", out)
        self.assertNotIn("palabras", out)
        self.assertTrue((self.data_dir / "names.sqlite").is_file())
        self.assertFalse((self.data_dir / "kotoba.sqlite").exists())

    def test_two_files_build_both_databases(self):
        code, out, _ = self.build_both()
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("de palabras", out)
        self.assertIn("de nombres propios", out)
        self.assertTrue((self.data_dir / "kotoba.sqlite").is_file())
        self.assertTrue((self.data_dir / "names.sqlite").is_file())

    def test_source_names_with_the_words_file_is_a_usage_error(self):
        code, _, err = self.build("--source", "names", "--jmdict-file", str(self.words))
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("kotoba: error: el fichero de JMdict no se usa con --source names", err)
        self.assertFalse(self.data_dir.exists())

    def test_the_source_names_with_its_file_is_accepted(self):
        code, _, _ = self.build("--source", "names", "--jmnedict-file", str(self.names))
        self.assertEqual(code, cli.EXIT_OK)

    def test_all_without_files_downloads_both_sources(self):
        fetched = []

        def fake_fetch(url, directory, *, refresh):
            fetched.append(url)
            path = self.names if "JMnedict" in url else self.words
            return download.Download(
                path=path, manifest=pipeline.local_manifest(path), changed=True
            )

        with mock.patch("kotoba.build.pipeline.download.fetch", fake_fetch):
            code, _, _ = self.build()
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(fetched, [JMDICT_URL, JMNEDICT_URL])

    def test_lookup_in_names_shows_the_name_types(self):
        self.build_both()
        code, out, _ = run("lookup", "--data-dir", str(self.data_dir), "山田", "--source", "names")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(out.splitlines()[0], "山田 【やまだ】 [común]")
        self.assertIn("  eng 1. (place) Yamada (city in Iwate); Yamada (town in Kagawa)", out.splitlines())
        self.assertIn("  eng 1. (surname) Yamada", out.splitlines())

    def test_lookup_defaults_to_words_and_does_not_see_names(self):
        self.build_both()
        code, _, err = run("lookup", "--data-dir", str(self.data_dir), "山田")
        self.assertEqual(code, cli.EXIT_NO_RESULTS)
        self.assertIn("sin resultados", err)

    def test_lookup_in_names_without_the_database_asks_for_a_build(self):
        self.build("--jmdict-file", str(self.words))
        code, _, err = run("lookup", "--data-dir", str(self.data_dir), "山田", "--source", "names")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("names.sqlite", err)
        self.assertIn("kotoba build", err)

    def test_info_describes_each_existing_database(self):
        self.build_both()
        with mock.patch("kotoba.cli._today", return_value=date(2026, 11, 28)):
            code, out, err = run("info", "--data-dir", str(self.data_dir))
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("Contenido:      palabras (JMdict)", out)
        self.assertIn("Contenido:      nombres propios (JMnedict)", out)
        self.assertEqual(out.count("Fichero creado: 2026-11-26 (hace 2 días)"), 2)
        self.assertEqual(out.count("Idiomas:"), 1)
        self.assertIn("Esta base de datos se ha construido con el fichero de nombres propios", out)
        self.assertEqual(err, "")

    def test_info_with_only_the_names_database_works(self):
        self.build("--jmnedict-file", str(self.names))
        code, out, _ = run("info", "--data-dir", str(self.data_dir))
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("nombres propios (JMnedict)", out)
        self.assertNotIn("(JMdict)", out)

    def test_each_stale_database_gets_its_own_warning(self):
        self.build_both()
        with mock.patch("kotoba.cli._today", return_value=date(2027, 3, 1)):
            _, _, err = run("info", "--data-dir", str(self.data_dir))
        self.assertIn("los datos de JMdict tienen", err)
        self.assertIn("los datos de JMnedict tienen", err)


class ArgumentsTest(unittest.TestCase):
    def test_no_command_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                cli.main([])
        self.assertEqual(raised.exception.code, 2)

    def test_version_flag(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
            cli.main(["--version"])
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), f"kotoba {__version__}")

    def test_help_is_written_in_spanish(self):
        for command, phrase in [
            ([], "Diccionario de japonés sin conexión"),
            (["build"], "reconstruye aunque la base de datos ya esté al día"),
            (["build"], "construye los nombres desde este fichero JMnedict"),
            (["lookup"], "número máximo de resultados"),
            (["lookup"], "names (nombres propios)"),
            (["info"], "carpeta de los ficheros descargados"),
        ]:
            with self.subTest(command=command):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
                    cli.main([*command, "--help"])
                self.assertEqual(raised.exception.code, 0)
                self.assertIn(phrase, " ".join(out.getvalue().split()))

    def test_languages_parsing(self):
        self.assertIsNone(cli._languages(None))
        self.assertIsNone(cli._languages(" , "))
        self.assertEqual(cli._languages("Spa, eng"), ["spa", "eng"])


class Utf8OutputTest(unittest.TestCase):
    def test_a_non_utf8_stream_is_reconfigured_so_japanese_can_be_written(self):
        stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with self.assertRaises(UnicodeEncodeError):
            stream.write("言葉")
            stream.flush()
        stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        cli._ensure_utf8(stream)
        stream.write("言葉")
        stream.flush()
        self.assertEqual(stream.buffer.getvalue(), "言葉".encode("utf-8"))

    def test_a_utf8_stream_is_left_alone(self):
        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch.object(stream, "reconfigure") as reconfigure:
            cli._ensure_utf8(stream)
        reconfigure.assert_not_called()


if __name__ == "__main__":
    unittest.main()
