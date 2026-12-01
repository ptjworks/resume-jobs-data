import json
import sqlite3
import unittest
from contextlib import closing

from build import SCHEMA, SEARCH
from quality import normalize_catalog


class QualityTest(unittest.TestCase):
    def test_repeated_detail_ids_and_source_wide_redirects(self):
        stamp = "2026-12-01T12:00:00Z"
        catalog = {
            "employer": {"enabled": True, "adapter": "beisen"},
            "mirror": {"enabled": False, "adapter": "beisen"},
        }
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO sources VALUES(?,'official','position',?,?)", [
                ("employer", True, stamp), ("mirror", False, stamp),
                ("beisen-legacy-kunlunxin", True, stamp), ("beisen-kunlunxin1", True, stamp),
            ])

            def add(id_, source, url, title="岗位（J12345）", city="北京", deadline=None):
                db.execute("""INSERT INTO jobs VALUES(
                    ?,?,'公司',?,?,'intern',NULL,'本科',?,'source_page','2026-11-30',?,?,0
                )""", (id_, source, title, json.dumps([city]), url, deadline, stamp))

            def route(host, id_):
                return f"https://{host}/intern/detail?jobAdId=11111111-2222-3333-4444-{id_:012}"

            add("mirror1", "mirror", route("mirror.zhiye.com", 1))
            add("official1", "employer", route("official.zhiye.com", 1), "岗位(J12345)")
            add("different_job_id", "employer", route("official.zhiye.com", 2))
            add("location_conflict", "mirror", route("mirror.zhiye.com", 1), city="上海")
            add("deadline_conflict", "mirror", route("mirror.zhiye.com", 1), deadline="2026-12-02")
            add("same_url", "mirror", route("official.zhiye.com", 2))
            add("old_route", "beisen-legacy-kunlunxin", "https://kunlunxin.zhiye.com/zpdetail/111")
            add("new_route", "beisen-legacy-kunlunxin", "https://kunlunxin.zhiye.com/xiangqing?jobId=222",
                "没有对应记录的岗位")
            add("independent", "beisen-kunlunxin1", route("kunlunxin1.zhiye.com", 9))

            report = normalize_catalog(db, SEARCH, {"as_of": stamp, "today": "2026-12-01"}, catalog)
            self.assertEqual(report["quarantined_redirects_by_source"], {"beisen-legacy-kunlunxin": 2})
            self.assertEqual(report["deduplicated_by_source"], {"mirror": 2})
            self.assertEqual(report["detail_identity_conflicts"], 1)
            self.assertEqual({row[0] for row in db.execute("SELECT id FROM jobs")}, {
                "official1", "different_job_id", "location_conflict", "deadline_conflict", "independent",
            })
