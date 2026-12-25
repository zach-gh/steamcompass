"""PB-1 checks only invented settings and temporary directories."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from steamcompass.config import ConfigError, Settings
from tools.check_private_beta import check


class LayoutTest(TestCase):
    def test_empty_private_layout(self):
        with TemporaryDirectory() as folder:
            self.exercise(Path(folder))

    def exercise(self, tmp_path):
        data, keys, copies = (tmp_path / name for name in ("data", "keys", "copies"))
        for path in (data, keys, copies):
            path.mkdir(mode=0o700)
        settings = Settings(
            runtime_mode="production",
            canonical_origin="https://compass.example.test",
            trusted_proxy="127.0.0.1",
            storage_countries="Canada",
            database_path=data / "library.sqlite3",
            credential_directory=keys,
            backup_directory=copies,
        )
        check(settings)
        for change in (
            {"steam_enabled": True},
            {"trusted_proxy": "192.0.2.1"},
            {"backend_bind": "0.0.0.0"},
            {"storage_countries": ""},
            {"backup_directory": keys},
            {"database_path": data / ".." / "library.sqlite3"},
            {"itad_key_file": keys / "external"},
        ):
            with self.assertRaises(ConfigError):
                check(replace(settings, **change))
        link = tmp_path / "link"
        link.symlink_to(keys)
        with self.assertRaises(OSError):
            check(replace(settings, credential_directory=link))
        keys.chmod(0o750)
        with self.assertRaises(ConfigError):
            check(settings)
        keys.chmod(0o700)
        for root in (data, keys, copies):
            self.assertEqual(list(root.iterdir()), [])
        (data / "library.sqlite3").touch()
        with self.assertRaises(ConfigError):
            check(settings)
