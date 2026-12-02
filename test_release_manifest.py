import json
import tempfile
import unittest
from pathlib import Path

from release_fixture import create
from release_manifest import prepare
from upstream import digest


class ManifestTest(unittest.TestCase):
    def test_manifest_describes_exact_uploaded_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            create(root)
            tag = prepare(root, "ptjworks/resume-jobs-data", "jobs-test-")
            manifest = json.loads((root / "latest.json").read_text())
            archive = root / "jobs.db.gz"
            self.assertTrue(manifest["download_url"].endswith(f"/{tag}/jobs.db.gz"))
            self.assertEqual(manifest["sha256"], digest(archive))
            self.assertEqual(manifest["size_bytes"], archive.stat().st_size)
            archive.write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "不一致"):
                prepare(root, "ptjworks/resume-jobs-data", "jobs-test-")
