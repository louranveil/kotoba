import hashlib
import sqlite3
import unittest
from unittest import mock

from kotoba import paths
from kotoba.build import download, pipeline
from kotoba.build.sources import JMDICT, JMDICT_URL, JMNEDICT, JMNEDICT_URL, KANJIDIC2, KANJIDIC2_URL
from kotoba.build.sqlitebuild import BuildStats
from kotoba.core.dictionary import Dictionary
from kotoba.core.kanji_dictionary import KanjiDictionary
from support import TemporaryDirectoryTestCase


class LocalManifestTest(TemporaryDirectoryTestCase):
    def test_describes_the_real_content_of_the_file(self):
        path = self.directory / "file.bin"
        path.write_bytes(b"hello kotoba")
        manifest = pipeline.local_manifest(path)
        self.assertEqual(manifest.sha256, hashlib.sha256(b"hello kotoba").hexdigest())
        self.assertEqual(manifest.size, 12)
        self.assertEqual(manifest.filename, "file.bin")
        self.assertTrue(manifest.url.startswith("file:"))
        self.assertIsNone(manifest.etag)


class BuildFromLocalFileTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.source = self.mini_jmdict_gz()
        self.data_dir = self.directory / "data"

    def build(self, **options):
        messages = []
        result = pipeline.build_dictionary(
            self.data_dir, source_file=self.source, log=messages.append, **options
        )
        return result, messages

    def test_builds_the_database_inside_the_data_directory(self):
        result, _ = self.build()
        self.assertTrue(result.rebuilt)
        self.assertFalse(result.downloaded)
        self.assertEqual(result.database, paths.database_path(self.data_dir))
        with Dictionary(result.database) as dictionary:
            self.assertEqual([word.id for word in dictionary.lookup("言葉")], [1000001])

    def test_records_the_hash_of_the_local_file(self):
        result, _ = self.build()
        with Dictionary(result.database) as dictionary:
            self.assertEqual(dictionary.meta["jmdict_sha256"], result.manifest.sha256)

    def test_second_build_with_the_same_file_is_skipped(self):
        self.build()
        result, messages = self.build()
        self.assertFalse(result.rebuilt)
        self.assertIsNone(result.stats)
        self.assertIn("La base de datos de palabras ya está al día", messages)

    def test_force_rebuilds_even_when_up_to_date(self):
        self.build()
        result, _ = self.build(force=True)
        self.assertTrue(result.rebuilt)

    def test_a_different_language_selection_triggers_a_rebuild(self):
        self.build()
        result, _ = self.build(languages=["spa"])
        self.assertTrue(result.rebuilt)
        again, _ = self.build(languages=["spa"])
        self.assertFalse(again.rebuilt)

    def test_a_changed_source_file_triggers_a_rebuild(self):
        self.build()
        other = self.directory / "other.xml"
        other.write_text(
            "<?xml version='1.0'?><!DOCTYPE JMdict []><JMdict></JMdict>", encoding="utf-8"
        )
        self.source = other
        result, _ = self.build()
        self.assertTrue(result.rebuilt)
        with Dictionary(result.database) as dictionary:
            self.assertEqual(dictionary.meta["entry_count"], "0")

    def test_a_corrupt_database_is_rebuilt(self):
        database_file = paths.database_path(self.data_dir)
        database_file.parent.mkdir(parents=True)
        database_file.write_text("garbage" * 50, encoding="utf-8")
        result, _ = self.build()
        self.assertTrue(result.rebuilt)

    def test_log_messages_report_the_steps(self):
        _, messages = self.build()
        self.assertTrue(any("Usando el fichero local" in message for message in messages))
        self.assertTrue(any(message.startswith("Construida ") for message in messages))

    def test_progress_callback_is_forwarded(self):
        seen = []
        pipeline.build_dictionary(
            self.data_dir, source_file=self.source, progress=seen.append
        )
        self.assertEqual(seen[-1], 5)


class BuildWithDownloadTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.source = self.mini_jmdict_gz()
        self.manifest = pipeline.local_manifest(self.source)
        self.data_dir = self.directory / "data"

    def fetch_result(self, changed):
        return download.Download(path=self.source, manifest=self.manifest, changed=changed)

    def build(self, fetched, **options):
        messages = []
        with mock.patch("kotoba.build.download.fetch", return_value=fetched) as fetch:
            result = pipeline.build_dictionary(self.data_dir, log=messages.append, **options)
        return result, messages, fetch

    def test_downloads_the_official_url_into_the_downloads_directory(self):
        result, messages, fetch = self.build(self.fetch_result(changed=True))
        fetch.assert_called_once_with(JMDICT_URL, paths.downloads_dir(self.data_dir), refresh=False)
        self.assertTrue(result.downloaded)
        self.assertTrue(result.rebuilt)
        self.assertTrue(any(message.startswith("Descargado") for message in messages))

    def test_cached_file_is_reported_with_a_hint_about_refresh(self):
        _, messages, _ = self.build(self.fetch_result(changed=False))
        self.assertTrue(any("--refresh" in message for message in messages))

    def test_refresh_is_forwarded_and_an_unchanged_server_file_is_reported(self):
        self.build(self.fetch_result(changed=True))
        result, messages, fetch = self.build(self.fetch_result(changed=False), refresh=True)
        fetch.assert_called_once_with(JMDICT_URL, paths.downloads_dir(self.data_dir), refresh=True)
        self.assertFalse(result.downloaded)
        self.assertFalse(result.rebuilt)
        self.assertIn("JMdict no ha cambiado en el servidor", messages)

    def test_download_errors_propagate_and_no_database_is_written(self):
        with mock.patch(
            "kotoba.build.download.fetch", side_effect=download.DownloadError("offline")
        ):
            with self.assertRaises(download.DownloadError):
                pipeline.build_dictionary(self.data_dir)
        self.assertFalse(paths.database_path(self.data_dir).exists())



class NamesSourceTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.data_dir = self.directory / "data"
        self.source_file = self.mini_jmnedict_gz()

    def build(self, **options):
        messages = []
        result = pipeline.build_dictionary(
            self.data_dir, source=JMNEDICT, source_file=self.source_file, log=messages.append, **options
        )
        return result, messages

    def test_the_database_is_named_after_the_source_and_leaves_the_words_one_alone(self):
        result, messages = self.build()
        self.assertEqual(result.database, self.data_dir / "names.sqlite")
        self.assertEqual(result.stats.entries, 4)
        self.assertFalse(paths.database_path(self.data_dir).exists())
        self.assertIn("Construyendo la base de datos de nombres propios...", messages)

    def test_records_the_hash_under_the_source_prefix(self):
        result, _ = self.build()
        with Dictionary(result.database) as dictionary:
            self.assertEqual(dictionary.meta["jmnedict_sha256"], result.manifest.sha256)

    def test_second_build_with_the_same_file_is_skipped(self):
        self.build()
        result, messages = self.build()
        self.assertFalse(result.rebuilt)
        self.assertIn("La base de datos de nombres propios ya está al día", messages)

    def test_languages_are_ignored_because_names_have_none_to_filter(self):
        result, _ = self.build(languages=["spa"])
        with Dictionary(result.database) as dictionary:
            self.assertEqual(dictionary.meta["languages"], "all")
            self.assertEqual(len(dictionary.lookup("山田")), 2)
        self.assertFalse(self.build(languages=["spa"])[0].rebuilt)

    def test_downloads_its_own_file(self):
        fetch = mock.Mock(
            return_value=download.Download(
                path=self.source_file, manifest=pipeline.local_manifest(self.source_file), changed=True
            )
        )
        with mock.patch("kotoba.build.pipeline.download.fetch", fetch):
            result = pipeline.build_dictionary(self.data_dir, source=JMNEDICT)
        fetch.assert_called_once_with(JMNEDICT_URL, paths.downloads_dir(self.data_dir), refresh=False)
        self.assertTrue(result.downloaded)


class KanjiSourceTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.data_dir = self.directory / "data"
        self.source_file = self.mini_kanjidic2_gz()

    def build(self, **options):
        messages = []
        result = pipeline.build_dictionary(
            self.data_dir, source=KANJIDIC2, source_file=self.source_file, log=messages.append, **options
        )
        return result, messages

    def test_builds_kanji_sqlite_and_describes_the_content_in_kanji_terms(self):
        result, messages = self.build()
        self.assertEqual(result.database, self.data_dir / "kanji.sqlite")
        self.assertEqual(result.stats.entries, 4)
        self.assertIn("Construyendo la base de datos de kanji...", messages)
        self.assertTrue(any("4 kanji, 10 lecturas, 15 significados" in message for message in messages))
        self.assertFalse(paths.database_path(self.data_dir).exists())

    def test_records_the_hash_and_opens_with_the_kanji_dictionary(self):
        result, _ = self.build()
        with KanjiDictionary(result.database) as dictionary:
            self.assertEqual(dictionary.meta["kanjidic2_sha256"], result.manifest.sha256)
            self.assertEqual([item.literal for item in dictionary.lookup("食")], ["食"])

    def test_second_build_with_the_same_file_is_skipped_and_force_rebuilds(self):
        self.build()
        result, messages = self.build()
        self.assertFalse(result.rebuilt)
        self.assertIn("La base de datos de kanji ya está al día", messages)
        self.assertTrue(self.build(force=True)[0].rebuilt)

    def test_languages_are_applied_to_the_meanings_and_trigger_a_rebuild(self):
        self.build()
        result, _ = self.build(languages=["spa"])
        self.assertTrue(result.rebuilt)
        self.assertEqual(result.stats.glosses, 6)
        self.assertFalse(self.build(languages=["spa"])[0].rebuilt)

    def test_a_database_with_another_schema_version_is_rebuilt(self):
        result, _ = self.build()
        connection = sqlite3.connect(result.database)
        connection.execute("UPDATE meta SET value = '0' WHERE key = 'schema_version'")
        connection.commit()
        connection.close()
        self.assertTrue(self.build()[0].rebuilt)

    def test_downloads_its_own_file(self):
        fetch = mock.Mock(
            return_value=download.Download(
                path=self.source_file, manifest=pipeline.local_manifest(self.source_file), changed=True
            )
        )
        with mock.patch("kotoba.build.pipeline.download.fetch", fetch):
            result = pipeline.build_dictionary(self.data_dir, source=KANJIDIC2)
        fetch.assert_called_once_with(KANJIDIC2_URL, paths.downloads_dir(self.data_dir), refresh=False)
        self.assertTrue(result.downloaded)


class DescribeStatsTest(unittest.TestCase):
    def test_words_and_names_use_entries_senses_and_glosses(self):
        stats = BuildStats(entries=3, kanji_forms=2, readings=4, senses=5, glosses=6, seconds=0.0)
        self.assertEqual(pipeline.describe_stats(JMDICT, stats), "3 entradas, 5 sentidos, 6 glosas")
        self.assertEqual(pipeline.describe_stats(JMNEDICT, stats), "3 entradas, 5 sentidos, 6 glosas")

    def test_kanji_use_their_own_words(self):
        stats = BuildStats(entries=3, kanji_forms=0, readings=4, senses=5, glosses=6, seconds=0.0)
        self.assertEqual(pipeline.describe_stats(KANJIDIC2, stats), "3 kanji, 4 lecturas, 6 significados")


if __name__ == "__main__":
    unittest.main()
