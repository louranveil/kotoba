import os
import unittest
from pathlib import Path
from unittest import mock

from kotoba import paths
from kotoba.build.sources import JMDICT, JMNEDICT

HOME = Path("/home/someone")


class DefaultDataDirTest(unittest.TestCase):
    def test_environment_variable_wins_on_every_platform(self):
        for platform in ("win32", "darwin", "linux"):
            result = paths.default_data_dir(
                {paths.ENV_DATA_DIR: "/custom/place"}, platform=platform, home=HOME
            )
            self.assertEqual(result, Path("/custom/place"), platform)

    def test_empty_environment_variable_is_ignored(self):
        result = paths.default_data_dir({paths.ENV_DATA_DIR: ""}, platform="linux", home=HOME)
        self.assertEqual(result, HOME / ".local" / "share" / "kotoba")

    def test_windows_uses_local_app_data(self):
        result = paths.default_data_dir({"LOCALAPPDATA": "C:/Users/x/AppData/Local"}, "win32", HOME)
        self.assertEqual(result, Path("C:/Users/x/AppData/Local") / "kotoba")

    def test_windows_without_local_app_data_falls_back_to_the_home_directory(self):
        result = paths.default_data_dir({}, "win32", HOME)
        self.assertEqual(result, HOME / "AppData" / "Local" / "kotoba")

    def test_macos_uses_application_support(self):
        result = paths.default_data_dir({}, "darwin", HOME)
        self.assertEqual(result, HOME / "Library" / "Application Support" / "kotoba")

    def test_linux_honours_xdg_data_home(self):
        result = paths.default_data_dir({"XDG_DATA_HOME": "/xdg"}, "linux", HOME)
        self.assertEqual(result, Path("/xdg") / "kotoba")

    def test_linux_defaults_to_local_share(self):
        result = paths.default_data_dir({}, "linux", HOME)
        self.assertEqual(result, HOME / ".local" / "share" / "kotoba")

    def test_user_directory_in_the_override_is_expanded(self):
        result = paths.default_data_dir({paths.ENV_DATA_DIR: "~/kotoba-data"}, "linux", HOME)
        self.assertEqual(result, Path("~/kotoba-data").expanduser())


class ResolveDataDirTest(unittest.TestCase):
    def test_explicit_argument_wins_over_the_environment(self):
        with mock.patch.dict(os.environ, {paths.ENV_DATA_DIR: "/from/env"}):
            self.assertEqual(paths.resolve_data_dir("/explicit"), Path("/explicit"))

    def test_without_an_argument_the_default_is_used(self):
        with mock.patch.dict(os.environ, {paths.ENV_DATA_DIR: "/from/env"}):
            self.assertEqual(paths.resolve_data_dir(None), Path("/from/env"))


class LayoutTest(unittest.TestCase):
    def test_downloads_and_database_live_inside_the_data_directory(self):
        base = Path("/data")
        self.assertEqual(paths.downloads_dir(base), base / "downloads")
        self.assertEqual(paths.database_path(base), base / "kotoba.sqlite")

    def test_each_source_has_its_own_database_file(self):
        base = Path("/data")
        self.assertEqual(paths.database_path(base, JMDICT), base / "kotoba.sqlite")
        self.assertEqual(paths.database_path(base, JMNEDICT), base / "names.sqlite")


if __name__ == "__main__":
    unittest.main()
