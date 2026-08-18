from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import updater


class UpdaterTests(unittest.TestCase):
    def test_updater_filename_from_github_release_is_recognized(self):
        with TemporaryDirectory() as temporary_directory:
            app_dir = Path(temporary_directory)
            github_name = app_dir / "SM.AutoLab.Updater.exe"
            github_name.touch()

            found = next(
                (
                    app_dir / name
                    for name in updater.UPDATER_FILENAMES
                    if (app_dir / name).exists()
                ),
                None,
            )

        self.assertEqual(found, github_name)

    def test_find_update_selects_executable_matching_release_version(self):
        release = {
            "tag_name": "v2.69",
            "assets": [
                {"name": "SM AutoLab Updater.exe", "browser_download_url": "updater"},
                {"name": "SM AutoLab v2.68.exe", "browser_download_url": "old"},
                {"name": "SM AutoLab v2.69.exe", "browser_download_url": "new"},
            ],
        }

        with (
            patch.object(updater, "fetch_latest_release", return_value=release),
            patch.object(updater, "current_version", return_value="2.68"),
        ):
            update = updater.find_update()

        self.assertIsNotNone(update)
        self.assertEqual(update["version"], "2.69")
        self.assertEqual(update["download_url"], "new")

    def test_find_update_returns_none_when_installed_version_is_current(self):
        release = {"tag_name": "v2.69", "assets": []}

        with (
            patch.object(updater, "fetch_latest_release", return_value=release),
            patch.object(updater, "current_version", return_value="2.69"),
        ):
            self.assertIsNone(updater.find_update())

    def test_find_update_does_not_guess_between_ambiguous_executables(self):
        release = {
            "tag_name": "v2.69",
            "html_url": "https://example.invalid/release",
            "assets": [
                {"name": "SM AutoLab v2.67.exe", "browser_download_url": "a"},
                {"name": "SM AutoLab v2.68.exe", "browser_download_url": "b"},
            ],
        }

        with (
            patch.object(updater, "fetch_latest_release", return_value=release),
            patch.object(updater, "current_version", return_value="2.68"),
        ):
            update = updater.find_update()

        self.assertIsNotNone(update)
        self.assertEqual(update["download_url"], "")
        self.assertIn("nenhum corresponde", update["error"])


if __name__ == "__main__":
    unittest.main()
