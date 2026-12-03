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

from build import ALL_RECRUIT_TYPES, BEIJING, CAMPUS_RECRUIT_TYPES
from upstream import digest

FIELDS = ("company", "title", "cities", "recruit_type", "published_on", "deadline", "last_seen", "url")
SCHEMA_VERSION = 2
SOCIAL_SCHEMA_VERSION = 3
RECRUIT_TYPES = {
    SCHEMA_VERSION: CAMPUS_RECRUIT_TYPES,
    SOCIAL_SCHEMA_VERSION: ALL_RECRUIT_TYPES,
}
SCHEMA = f"""
CREATE TABLE jobs({', '.join(f'{field} TEXT' for field in FIELDS)});
CREATE INDEX jobs_type_seen ON jobs(recruit_type,last_seen);
"""


def check_public_schema(db, schema_version=SCHEMA_VERSION):
    if (db.execute("PRAGMA user_version").fetchone()[0] != schema_version
            or db.execute("SELECT type,name FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2").fetchall()
            != [("index", "jobs_type_seen"), ("table", "jobs")]
            or tuple(row[1] for row in db.execute("PRAGMA table_xinfo(jobs)")) != FIELDS):
        raise ValueError("岗位包超出公开字段范围或格式不符")
    recruit_types = RECRUIT_TYPES[schema_version]
    placeholders = ", ".join("?" for _ in recruit_types)
    if db.execute(
        f"SELECT 1 FROM jobs WHERE recruit_type IS NULL OR recruit_type NOT IN ({placeholders}) LIMIT 1",
        recruit_types,
    ).fetchone():
        raise ValueError("岗位包包含当前格式不支持的招聘类型")


def project(src, dst, today, schema_version=SCHEMA_VERSION):
    # Only export single-posting links from active, matching observations. The
    # desktop can infer subsequent aging from the exported observation date.
    recruit_types = RECRUIT_TYPES[schema_version]
    placeholders = ", ".join("?" for _ in recruit_types)
    query = f"""
        SELECT {', '.join('j.' + field if field != 'last_seen' else "date(j.last_seen,'+8 hours')" for field in FIELDS)}
        FROM jobs j JOIN sources s USING(source_id)
        WHERE j.recruit_type IN ({placeholders})
          AND j.link_kind='source_page'
          AND s.enabled=1 AND j.miss_count=0
          AND julianday(j.last_seen)>=julianday(s.last_success)
          AND (j.deadline IS NULL OR j.deadline>=?)
        ORDER BY j.id
    """
    dst.executescript(f"PRAGMA user_version={schema_version};\n{SCHEMA}")
    rows = src.execute(query, (*recruit_types, today))
    dst.executemany(f"INSERT INTO jobs VALUES ({','.join('?' for _ in FIELDS)})", rows)
    count = dst.execute("SELECT count(*) FROM jobs").fetchone()[0]
    if not count:
        raise ValueError("目前没有符合条件的岗位")
    check_public_schema(dst, schema_version)
    dst.commit()
    return count


def export(candidate, output, schema_version=SCHEMA_VERSION):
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
            count = project(src, dst, today, schema_version)
        staged = root / "candidate"
        staged.mkdir()
        packed_path = staged / "jobs.db.gz"
        with public_db.open("rb") as source, packed_path.open("wb") as stream:
            with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as packed:
                shutil.copyfileobj(source, packed)
        meta = {"schema_version": schema_version, "source_as_of": internal["source_as_of"],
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
    parser.add_argument("--schema-version", type=int, choices=RECRUIT_TYPES, default=SCHEMA_VERSION)
    args = parser.parse_args()
    export(args.candidate, args.output, args.schema_version)
