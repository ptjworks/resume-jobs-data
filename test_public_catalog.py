import gzip
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from build import SCHEMA
from public_catalog import FIELDS, SOCIAL_SCHEMA_VERSION, check_public_schema, export, project
from release_fixture import create
from release_manifest import prepare


class PublicCatalogTest(unittest.TestCase):
    def test_projects_confirmed_records_from_multiple_sources(self):
        with closing(sqlite3.connect(":memory:")) as internal, closing(sqlite3.connect(":memory:")) as public:
            internal.executescript(SCHEMA)
            internal.executemany("INSERT INTO sources VALUES (?, 'official','position',1,'2026-12-01T17:00:00Z')",
                                 [("approved",), ("other",)])
            for id_, source, missed, link in [
                ("included", "approved", 0, "source_page"),
                ("stale", "approved", 1, "source_page"),
                ("announcement", "approved", 0, "source_notice"),
                ("other-source", "other", 0, "source_page"),
            ]:
                internal.execute("""INSERT INTO jobs VALUES (
                    ?,?,'演示公司',?,'["北京"]','intern',2027,'本科','https://example.com/1',
                    ?,'2026-12-01',NULL,'2026-12-01T17:00:00Z',?
                )""", (id_, source, id_, link, missed))
            self.assertEqual(project(internal, public, "2026-12-02"), 2)
            check_public_schema(public)
            self.assertEqual(tuple(row[1] for row in public.execute("PRAGMA table_xinfo(jobs)")), FIELDS)
            self.assertEqual(public.execute("SELECT title, last_seen FROM jobs ORDER BY title").fetchall(),
                             [("included", "2026-12-02"), ("other-source", "2026-12-02")])

    def test_only_the_new_public_schema_exports_social_jobs(self):
        with closing(sqlite3.connect(":memory:")) as internal, \
             closing(sqlite3.connect(":memory:")) as legacy, \
             closing(sqlite3.connect(":memory:")) as expanded:
            internal.executescript(SCHEMA)
            internal.execute("INSERT INTO sources VALUES ('s','official','position',1,'2026-12-01T17:00:00Z')")
            for title, category, missed, link in [
                ("intern", "intern", 0, "source_page"),
                ("social", "social", 0, "source_page"),
                ("missed social", "social", 1, "source_page"),
                ("social notice", "social", 0, "source_notice"),
            ]:
                internal.execute("""INSERT INTO jobs VALUES (
                    ?,'s','公司',?,'[]',?,NULL,NULL,'https://example.com/1',
                    ?,NULL,NULL,'2026-12-01T17:00:00Z',?
                )""", (title, title, category, link, missed))
            self.assertEqual(project(internal, legacy, "2026-12-02"), 1)
            self.assertEqual(project(internal, expanded, "2026-12-02", SOCIAL_SCHEMA_VERSION), 2)
            self.assertEqual(expanded.execute("SELECT recruit_type FROM jobs ORDER BY recruit_type").fetchall(),
                             [("intern",), ("social",)])
            check_public_schema(expanded, SOCIAL_SCHEMA_VERSION)
            expanded.execute("PRAGMA user_version=2")
            with self.assertRaisesRegex(ValueError, "不支持的招聘类型"):
                check_public_schema(expanded)

    def test_release_preparation_requires_public_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture"
            create(fixture)
            with self.assertRaises(ValueError):
                prepare(fixture, "ptjworks/resume-jobs-data", "jobs-")
            candidate = root / "public"
            export(fixture, candidate)
            tag = prepare(candidate, "ptjworks/resume-jobs-data", "jobs-")
            manifest = json.loads((candidate / "latest.json").read_text())
            self.assertEqual(manifest["schema_version"], 2)
            self.assertTrue(manifest["download_url"].endswith(f"/{tag}/jobs.db.gz"))
            self.assertNotIn(b"source_id", gzip.decompress((candidate / "jobs.db.gz").read_bytes()))
            expanded = root / "expanded"
            export(fixture, expanded, SOCIAL_SCHEMA_VERSION)
            prepare(expanded, "ptjworks/resume-jobs-data", "jobs-")
            self.assertEqual(json.loads((expanded / "latest.json").read_text())["schema_version"],
                             SOCIAL_SCHEMA_VERSION)
