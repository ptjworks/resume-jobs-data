"""Create a deterministic catalog containing a fictional posting for release testing."""
import gzip
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from build import SCHEMA
from upstream import digest


def create(output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as directory:
        db_path = Path(directory) / "fixture.db"
        with closing(sqlite3.connect(db_path)) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO sources VALUES ('fixture','official','position',1,'2026-12-02T00:00:00Z')")
            db.execute("""INSERT INTO jobs VALUES (
                'fixture:1','fixture','演示公司','联调样例实习生','["北京"]','intern',
                NULL,NULL,'https://example.com/jobs/1','source_page','2026-12-02',NULL,
                '2026-12-02T00:00:00Z',0
            )""")
            db.commit()
        archive = output / "jobs.db.gz"
        with db_path.open("rb") as source, archive.open("wb") as target:
            with gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as packed:
                shutil.copyfileobj(source, packed)
    preview = {
        "schema_version": 1, "source_as_of": "2026-12-02T00:00:00Z",
        "size_bytes": archive.stat().st_size, "sha256": digest(archive),
    }
    (output / "preview.json").write_text(json.dumps(preview, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    create(Path("out/release-fixture"))
