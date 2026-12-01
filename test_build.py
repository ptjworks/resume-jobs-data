import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timezone

from build import SEARCH, build_database, source_link


class CatalogTest(unittest.TestCase):
    def test_filtering_and_offline_aging(self):
        stamp = "2026-12-01T12:00:00Z"
        boundary = "2026-11-24T12:00:00Z"
        with closing(sqlite3.connect(":memory:")) as src, closing(sqlite3.connect(":memory:")) as dest:
            src.executescript("""
              CREATE TABLE source_run(source_id,ts,status);
              CREATE TABLE company(id,name);
              INSERT INTO company VALUES(1,'公司');
              CREATE TABLE job(id,source_id,company_id,title,cities,recruit_type,grad_year,
                               degree_min,url,publish_at,apply_end,last_seen,miss_count,closed_at,source_job_id);
            """)
            catalog = {}
            cases = [
                # id, channel, deadline, closed, observation, latest success, enabled
                ("today","campus","2026-12-01",None,stamp,stamp,True),
                ("edge","intern",None,None,boundary,boundary,True),
                ("old","intern",None,None,"2026-11-20T12:00:00Z",stamp,True),
                ("missed","campus",None,None,boundary,stamp,True),
                ("disabled","campus",None,None,stamp,stamp,False),
                ("unknown","campus",None,None,stamp,stamp,None),
                ("closed","campus",None,stamp,stamp,stamp,True),
                ("expired","intern","2026-11-30",None,stamp,stamp,True),
                ("social","social",None,None,stamp,stamp,True),
            ]
            for id_, channel, end, closed, seen, success, enabled in cases:
                if enabled is not None:
                    catalog[id_] = {"enabled":enabled,"record_kind":"position","source_kind":"official"}
                src.execute("INSERT INTO source_run VALUES(?,?,'ok')",(id_,success))
                src.execute("INSERT INTO job VALUES(?,?,1,'岗位','[]',?,NULL,NULL,?,NULL,?,?,0,?,NULL)",
                            (id_,id_,channel,"https://example.com/jobs/1",end,seen,closed))
            src.execute("""INSERT INTO job VALUES(
                'beisen-legacy-kunlunxin:151258500','beisen-legacy-kunlunxin',1,'大模型推理工程实习生(J105856)',
                '[]','campus',NULL,NULL,'https://kunlunxin.zhiye.com/zpdetail/151258500',NULL,NULL,?,0,NULL,'151258500')
            """, (stamp,))
            posting_id = "22af15e9-82c2-4599-857f-a698be40a364"
            catalog["baidu"] = {"enabled": True, "record_kind": "position", "source_kind": "official"}
            src.execute("INSERT INTO source_run VALUES('baidu',?,'ok')", (stamp,))
            src.execute("""INSERT INTO job VALUES(
                ?,'baidu',1,'大模型推理工程实习生（J105856）',
                '[]','intern',NULL,NULL,?,NULL,NULL,?,0,NULL,?)
            """, (f"baidu:{posting_id}", f"https://talent.baidu.com/jobs/detail/{posting_id}?recruitType=INTERN",
                  stamp, posting_id))
            build_database(src,dest,catalog,datetime.fromisoformat(stamp.replace("Z","+00:00")))
            def states(date, clock):
                return dict(dest.execute(f"SELECT id,availability FROM ({SEARCH})",
                                         {"as_of":clock,"today":date}))
            self.assertEqual(states("2026-12-01",stamp),{
                "today":"recent","edge":"recent","old":"unconfirmed","missed":"unconfirmed",
                "disabled":"unconfirmed","unknown":"unconfirmed", f"baidu:{posting_id}":"recent"})
            baidu_job = dest.execute("SELECT url, recruit_type FROM jobs WHERE id=?", (f"baidu:{posting_id}",)).fetchone()
            self.assertEqual(baidu_job, (f"https://talent.baidu.com/jobs/detail/INTERN/{posting_id}", "intern"))
            tomorrow = states("2026-12-02","2026-12-02T12:00:00Z")
            self.assertNotIn("today",tomorrow)
            self.assertEqual(tomorrow["edge"],"unconfirmed")

    def test_baidu_details_use_official_route_and_preserve_posting_id(self):
        posting = "0016a3f3-f5d4-4930-b23b-a58b5dc093a8"
        base = "https://talent.baidu.com/jobs/detail"
        for channel, category in (("intern", "INTERN"), ("campus", "GRADUATE")):
            expected = f"{base}/{category}/{posting}"
            legacy = f"{base}/{posting}?recruitType={category}"
            for candidate in (legacy, expected):
                with self.subTest(url=candidate):
                    self.assertEqual(source_link("baidu", {}, candidate, channel, posting),
                                     (expected, "source_page"))
        with self.assertRaises(ValueError):
            source_link("baidu", {}, legacy, "intern", posting)
        with self.assertRaises(ValueError):
            source_link("baidu", {}, expected, "campus", "11111111-1111-1111-1111-111111111111")
        self.assertEqual(source_link("other", {}, legacy, "campus")[0], legacy)

    def test_kunlunxin_branded_link(self):
        source = "beisen-legacy-kunlunxin"
        old = "https://kunlunxin.zhiye.com/zpdetail/151272408"
        expected = "https://kunlunxin.zhiye.com/xiangqing?jobId=151272408"
        for url in (old, expected):
            self.assertEqual(source_link(source, {}, url, "intern", "151272408")[0], expected)
        self.assertEqual(source_link("other", {}, old, "campus", "151272408")[0], old)
        self.assertEqual(source_link(source, {}, old, "campus", "999")[0], old)

    def test_link_semantics(self):
        self.assertEqual(source_link("school",{"record_kind":"recruitment_notice"},
                         "https://example.com/article","campus")[1],"source_notice")
        self.assertEqual(source_link("jsonportal-cec",{},"https://campus.cec.com.cn/position/9","campus"),
                         ("https://campus.cec.com.cn/position?positionType=0","project_listing"))
        with self.assertRaises(ValueError):
            source_link("invalid",{},"file:///tmp/page","intern")
