import gzip
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from build import SCHEMA
from public_catalog import FIELDS, check_public_schema, export, project
from release_fixture import create
from release_manifest import prepare


class PublicCatalogTest(unittest.TestCase):
    def test_projects_only_confirmed_records_from_selected_sources(self):
        with closing(sqlite3.connect(":memory:")) as internal, closing(sqlite3.connect(":memory:")) as public:
            internal.executescript(SCHEMA)
            internal.executemany("INSERT INTO sources VALUES (?, 'official','position',1,'2026-12-01T17:00:00Z')",
                                 [("approved",), ("other",)])
            for id_, source, missed, link in [
                ("included", "approved", 0, "source_page"),
                ("stale", "approved", 1, "source_page"),
                ("announcement", "approved", 0, "source_notice"),
                ("unapproved", "other", 0, "source_page"),
            ]:
                internal.execute("""INSERT INTO jobs VALUES (
                    ?,?,'演示公司',?,'["北京"]','intern',2027,'本科','https://example.com/1',
                    ?,'2026-12-01',NULL,'2026-12-01T17:00:00Z',?
                )""", (id_, source, id_, link, missed))
            self.assertEqual(project(internal, public, ("approved",), "2026-12-02"), 1)
            check_public_schema(public)
            self.assertEqual(tuple(row[1] for row in public.execute("PRAGMA table_xinfo(jobs)")), FIELDS)
            self.assertEqual(public.execute("SELECT title, last_seen FROM jobs").fetchall(),
                             [("included", "2026-12-02")])

    def test_release_preparation_requires_public_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture"
            create(fixture)
            with self.assertRaises(ValueError):
                prepare(fixture, "ptjworks/resume-jobs-data", "jobs-")
            sources = root / "sources.json"
            sources.write_text("{}")
            with self.assertRaisesRegex(ValueError, "来源"):
                export(fixture, root / "public", sources)
            sources.write_text(json.dumps({"fixture": "Synthetic test fixture"}))
            candidate = root / "public"
            export(fixture, candidate, sources)
            tag = prepare(candidate, "ptjworks/resume-jobs-data", "jobs-")
            manifest = json.loads((candidate / "latest.json").read_text())
            self.assertEqual(manifest["schema_version"], 2)
            self.assertTrue(manifest["download_url"].endswith(f"/{tag}/jobs.db.gz"))
            self.assertNotIn(b"source_id", gzip.decompress((candidate / "jobs.db.gz").read_bytes()))
