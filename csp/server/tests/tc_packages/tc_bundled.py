import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from packages.bundled import STATE_FILE, install_bundled_packages
from packages.package import Package
from utils.sys import SysUtils

PDSC = (
    Path(__file__).resolve().parents[4] / "csp_hal_sp28038" / "csp_hal_sp28038.csppdsc"
)


class BundledPackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        patcher = patch.object(
            SysUtils, "packages_folder", return_value=str(self.root / "packages")
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def archive(self, readme: str) -> Path:
        path = self.bundle / "csp_hal_sp28038-latest.csppack"
        with zipfile.ZipFile(path, "w") as package:
            package.write(PDSC, PDSC.name)
            package.writestr("README.md", readme)
        return path

    def test_installs_once_per_archive_content(self):
        self.archive("first")
        self.assertEqual(
            install_bundled_packages(self.bundle), ["csp_hal_sp28038-latest"]
        )
        self.assertIn("csp_hal_sp28038", Package().index().items("hal"))
        installed = (
            self.root / "packages" / "hal" / "starpower" / "csp_hal_sp28038" / "latest"
        )
        self.assertEqual((installed / "README.md").read_text(), "first")
        state = json.loads((self.root / "packages" / STATE_FILE).read_text())
        self.assertIn("csp_hal_sp28038-latest.csppack", state)

        self.assertEqual(
            install_bundled_packages(self.bundle), []
        )  # unchanged: skipped

        self.archive("second")  # a newer application ships a newer archive
        self.assertEqual(
            install_bundled_packages(self.bundle), ["csp_hal_sp28038-latest"]
        )
        self.assertEqual((installed / "README.md").read_text(), "second")

    def test_missing_folder_and_broken_archive(self):
        self.assertEqual(install_bundled_packages(self.root / "missing"), [])
        (self.bundle / "broken.csppack").write_bytes(b"not a zip")
        self.assertEqual(install_bundled_packages(self.bundle), [])
        self.assertFalse((self.root / "packages" / STATE_FILE).exists())


if __name__ == "__main__":
    unittest.main()
