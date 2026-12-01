"""Compare logical records between two internal candidates, independent of SQLite layout."""
import argparse
import gzip
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path



def extract(archive, target):
    with gzip.open(archive, "rb") as inp, target.open("wb") as out:
        shutil.copyfileobj(inp, out)


def compare(current, previous):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        extract(current, root / "current.db")
        with closing(sqlite3.connect(root / "current.db")) as db:
            count = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
            if not previous or not previous.exists():
                return {"baseline": "none", "records": count}
            extract(previous, root / "previous.db")
            db.execute("ATTACH DATABASE ? AS old", (str(root / "previous.db"),))
            columns = [row[1] for row in db.execute("PRAGMA table_info(jobs)")]
            fields = [f"a.{c} IS NOT b.{c}" for c in columns if c not in ("id", "last_seen")]
            fields += [f"s.{c} IS NOT t.{c}" for c in ("kind", "record_kind", "enabled")]
            fields.append("(julianday(a.last_seen) >= julianday(s.last_success)) IS NOT "
                          "(julianday(b.last_seen) >= julianday(t.last_success))")
            changed = " OR ".join(fields)
            join = """ FROM jobs a JOIN old.jobs b USING(id)
                       JOIN sources s ON a.source_id=s.source_id
                       JOIN old.sources t ON b.source_id=t.source_id"""
            matched, updated, refreshed = db.execute(
                f"SELECT count(*),total({changed}),total(NOT ({changed}) AND a.last_seen IS NOT b.last_seen)" + join
            ).fetchone()
            old_count = db.execute("SELECT count(*) FROM old.jobs").fetchone()[0]
            return {"baseline": "previous_candidate", "records": count, "added": count-matched,
                    "updated": int(updated), "observation_only": int(refreshed), "removed": old_count-matched}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("current", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.current, args.previous), indent=2))
