"""Project an internal catalog onto the fields approved for public distribution."""
import argparse
import gzip
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from build import BEIJING
from upstream import digest

FIELDS = ("company", "title", "cities", "recruit_type", "published_on", "deadline", "last_seen", "url")
SCHEMA_VERSION = 2
SCHEMA = f"""
PRAGMA user_version={SCHEMA_VERSION};
CREATE TABLE jobs({', '.join(f'{field} TEXT' for field in FIELDS)});
CREATE INDEX jobs_type_seen ON jobs(recruit_type,last_seen);
"""


def check_public_schema(db):
    if (db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
            or db.execute("SELECT type,name FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2").fetchall()
            != [("index", "jobs_type_seen"), ("table", "jobs")]
            or tuple(row[1] for row in db.execute("PRAGMA table_xinfo(jobs)")) != FIELDS):
        raise ValueError("岗位包超出公开字段范围或格式不符")


def project(src, dst, source_ids, today):
    if not source_ids:
        raise ValueError("尚无已核对分发范围的招聘来源，无法生成公开包")
    placeholders = ",".join("?" for _ in source_ids)
    # Only export single-posting links from active, matching observations. The
    # desktop can infer subsequent aging from the exported observation date.
    query = f"""
        SELECT {', '.join('j.' + field if field != 'last_seen' else "date(j.last_seen,'+8 hours')" for field in FIELDS)}
        FROM jobs j JOIN sources s USING(source_id)
        WHERE j.source_id IN ({placeholders})
          AND j.recruit_type IN ('campus','intern')
          AND j.link_kind='source_page'
          AND s.enabled=1 AND j.miss_count=0
          AND julianday(j.last_seen)>=julianday(s.last_success)
          AND (j.deadline IS NULL OR j.deadline>=?)
        ORDER BY j.id
    """
    dst.executescript(SCHEMA)
    rows = src.execute(query, (*source_ids, today))
    dst.executemany(f"INSERT INTO jobs VALUES ({','.join('?' for _ in FIELDS)})", rows)
    count = dst.execute("SELECT count(*) FROM jobs").fetchone()[0]
    if not count:
        raise ValueError("所选来源目前没有可导出的有效岗位")
    check_public_schema(dst)
    dst.commit()
    return count


def export(candidate, output, sources_file):
    allowed = json.loads(sources_file.read_text(encoding="utf-8"))
    if not isinstance(allowed, dict) or not allowed or not all(
        isinstance(evidence, str) and evidence.strip() for evidence in allowed.values()
    ):
        raise ValueError("请提供已核对的来源 ID 和对应条款或授权记录")
    internal = json.loads((candidate / "preview.json").read_text(encoding="utf-8"))
    archive = candidate / "jobs.db.gz"
    if internal["schema_version"] != 1 or digest(archive) != internal["sha256"]:
        raise ValueError("内部候选包完整性检查失败")
    target = output.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).astimezone(BEIJING).date().isoformat()
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        root = Path(temp)
        internal_db = root / "internal.db"
        with gzip.open(archive, "rb") as packed, internal_db.open("wb") as stream:
            shutil.copyfileobj(packed, stream)
        public_db = root / "public.db"
        with closing(sqlite3.connect(internal_db.as_uri()+"?mode=ro", uri=True)) as src, closing(sqlite3.connect(public_db)) as dst:
            count = project(src, dst, tuple(sorted(allowed)), today)
        staged = root / "candidate"
        staged.mkdir()
        packed_path = staged / "jobs.db.gz"
        with public_db.open("rb") as source, packed_path.open("wb") as stream:
            with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as packed:
                shutil.copyfileobj(source, packed)
        meta = {"schema_version": SCHEMA_VERSION, "source_as_of": internal["source_as_of"],
                "sha256": digest(packed_path), "size_bytes": packed_path.stat().st_size, "count": count}
        (staged / "preview.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        if target.exists():
            raise FileExistsError(target)
        staged.rename(target)
        print(json.dumps(meta))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--approved-sources", required=True, type=Path)
    args = parser.parse_args()
    export(args.candidate, args.output, args.approved_sources)
