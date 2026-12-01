"""Build an internal, read-only campus and internship discovery catalog."""
import argparse
import gzip
import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from upstream import digest, fetch

BEIJING = timezone(timedelta(hours=8))
SCHEMA = """
CREATE TABLE sources(
    source_id TEXT PRIMARY KEY, kind TEXT NOT NULL, record_kind TEXT NOT NULL,
    enabled INTEGER, last_success TEXT
);
CREATE TABLE jobs(
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(source_id),
    company TEXT NOT NULL, title TEXT NOT NULL, cities TEXT NOT NULL,
    recruit_type TEXT NOT NULL, grad_year INTEGER, degree_min TEXT,
    url TEXT NOT NULL, link_kind TEXT NOT NULL, published_on TEXT, deadline TEXT,
    last_seen TEXT, miss_count INTEGER NOT NULL
);
CREATE INDEX jobs_city ON jobs(cities);
CREATE INDEX jobs_type_seen ON jobs(recruit_type,last_seen);
CREATE INDEX jobs_company ON jobs(company);
CREATE INDEX jobs_title ON jobs(title);
"""
# Supply :as_of as a UTC ISO timestamp and :today as a Beijing calendar date.
SEARCH = """
SELECT j.*, s.kind AS source_kind,
       CASE WHEN s.enabled=1 AND j.miss_count=0
                 AND julianday(j.last_seen) >= julianday(s.last_success)
                 AND julianday(j.last_seen) BETWEEN julianday(:as_of)-7 AND julianday(:as_of)
            THEN 'recent' ELSE 'unconfirmed' END AS availability
FROM jobs j JOIN sources s USING(source_id)
WHERE j.deadline IS NULL OR j.deadline >= :today
"""


def baidu_detail_url(url, channel, posting_id):
    category = {"campus": "GRADUATE", "intern": "INTERN"}[channel]
    if not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", posting_id or ""):
        raise ValueError(f"百度岗位 ID 格式待核对: {posting_id!r}")
    base = "https://talent.baidu.com/jobs/detail"
    legacy = f"{base}/{posting_id}?recruitType={category}"
    canonical = f"{base}/{category}/{posting_id}"
    if url not in (legacy, canonical):
        raise ValueError(f"百度详情链接与已核实模板或岗位 ID 不匹配: {posting_id}")
    return canonical


def source_link(source, info, url, recruit_type, posting_id=None):
    parsed = urlsplit(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError(f"无效来源链接，来源 {source}")
    if source == "beisen-legacy-kunlunxin" and re.fullmatch(r"[0-9]+", str(posting_id)):
        if url == f"https://kunlunxin.zhiye.com/zpdetail/{posting_id}":
            url = f"https://kunlunxin.zhiye.com/xiangqing?jobId={posting_id}"
    if source == "baidu":
        url = baidu_detail_url(url, recruit_type, posting_id)
    if source == "jsonportal-cec" and recruit_type == "campus":
        if re.fullmatch(r"https://campus\.cec\.com\.cn/position/\d+", url):
            url = "https://campus.cec.com.cn/position?positionType=0"
    if info.get("adapter") == "netease" or re.fullmatch(r"https://campus\.cec\.com\.cn/position\?positionType=[01]", url):
        return url, "project_listing"
    if info.get("record_kind") == "recruitment_notice":
        return url, "source_notice"
    return url, "source_page"


def build_database(src, dest, catalog, as_of):
    today = as_of.astimezone(BEIJING).date().isoformat()
    src.row_factory = sqlite3.Row
    dest.execute("PRAGMA foreign_keys=ON")
    dest.executescript(SCHEMA)
    successes = dict(src.execute("SELECT source_id, MAX(ts) FROM source_run WHERE status='ok' GROUP BY source_id"))
    ids = [row[0] for row in src.execute("SELECT DISTINCT source_id FROM job ORDER BY source_id")]
    for source in ids:
        info = catalog.get(source, {})
        dest.execute("INSERT INTO sources VALUES(?,?,?,?,?)", (
            source, info.get("source_kind","unknown"), info.get("record_kind","unknown"),
            info.get("enabled"), successes.get(source)))
    rows = src.execute("""
        SELECT j.*, c.name AS company FROM job j JOIN company c ON c.id=j.company_id
        WHERE j.recruit_type IN ('campus','intern') AND NULLIF(j.closed_at,'') IS NULL
          AND (NULLIF(j.apply_end,'') IS NULL OR j.apply_end>=?)
        ORDER BY j.id
    """, (today,))
    for row in rows:
        source = row["source_id"]
        channel = row["recruit_type"]
        # The branded detail page explicitly labels this listing as an internship.
        if row["id"] == "beisen-legacy-kunlunxin:151272408":
            channel = "intern"
        url, kind = source_link(source, catalog.get(source, {}), row["url"], channel, row["source_job_id"])
        # J105856 is already indexed from Baidu's internship portal. This mirror
        # serves its old job HTML but redirects browsers to the general social jobs page.
        if (row["id"] == "beisen-legacy-kunlunxin:151258500"
                and url == "https://kunlunxin.zhiye.com/xiangqing?jobId=151258500"):
            continue
        dest.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            row["id"], source, row["company"], row["title"], row["cities"], channel,
            row["grad_year"], row["degree_min"], url, kind, row["publish_at"],
            row["apply_end"] or None, row["last_seen"], row["miss_count"]))
    dest.commit()
    params = {"today": today, "as_of": as_of.isoformat()}
    counts = {t:dict() for t in ("campus","intern")}
    for category, status, count in dest.execute(
            f"SELECT recruit_type,availability,count(*) FROM ({SEARCH}) GROUP BY 1,2", params):
        counts[category][status] = count
    if not any(counts.values()) or dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise ValueError("候选岗位库为空或完整性校验失败")
    return counts, max((v for v in successes.values() if v), default=None)


def build(output, as_of):
    archive, catalog, upstream = fetch(Path(".cache"))
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        work = Path(temp)
        with gzip.open(archive, "rb") as inp, (work/"source.db").open("wb") as out:
            shutil.copyfileobj(inp, out)
        target = work/"jobs.db"
        with closing(sqlite3.connect((work/"source.db").as_uri()+"?mode=ro&immutable=1", uri=True)) as src, closing(sqlite3.connect(target)) as dest:
            counts, data_time = build_database(src, dest, catalog, as_of)
        packed = work/"jobs.db.gz"
        with target.open("rb") as inp, packed.open("wb") as out:
            with gzip.GzipFile(filename="", mode="wb", fileobj=out, compresslevel=6, mtime=0) as zipped:
                shutil.copyfileobj(inp, zipped)
        sha = digest(packed)
        version = sha[:20]
        summary = {"schema_version":1, "version":version,"as_of":as_of.isoformat(),"source_as_of":data_time,
                   "file":"jobs.db.gz","size_bytes":packed.stat().st_size,"sha256":sha,
                   "counts":counts,"upstream":upstream}
        candidate = work/"candidate"
        candidate.mkdir()
        packed.replace(candidate/"jobs.db.gz")
        (candidate/"preview.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
        # Timestamp also identifies a preview whose classification changed as it aged.
        directory = output/(as_of.strftime("%Y%m%dT%H%M%SZ")+"-"+version)
        if directory.exists():
            if (directory/"preview.json").read_bytes() != (candidate/"preview.json").read_bytes() or digest(directory/"jobs.db.gz") != sha:
                raise ValueError("已有同名预览但内容不同")
        else:
            candidate.rename(directory)
        print(json.dumps({"directory":str(directory),**summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=Path("out"))
    parser.add_argument("--as-of",help="带时区的 ISO 8601 观测基准（默认当前时间）")
    args = parser.parse_args()
    now = datetime.fromisoformat(args.as_of.replace("Z","+00:00")) if args.as_of else datetime.now(timezone.utc)
    if now.tzinfo is None:
        parser.error("--as-of 需要时区")
    build(args.output.resolve(), now.astimezone(timezone.utc).replace(microsecond=0))
