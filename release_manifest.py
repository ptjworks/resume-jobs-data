"""Validate a catalog candidate and write the client-facing release manifest."""
import argparse
import json
import re
from pathlib import Path

from upstream import digest


def prepare(candidate, repo, tag_prefix):
    preview = json.loads((candidate / "preview.json").read_text(encoding="utf-8"))
    archive = candidate / "jobs.db.gz"
    sha256 = digest(archive)
    size = archive.stat().st_size
    if (preview["schema_version"] != 1 or preview["sha256"] != sha256
            or preview["size_bytes"] != size or not 0 < size <= 64 * 1024 * 1024):
        raise ValueError("候选包和版本清单不一致")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("GitHub 仓库名称无效")
    if tag_prefix not in ("jobs-", "jobs-test-"):
        raise ValueError("岗位库发布标签无效")
    version = sha256[:20]
    tag = tag_prefix + version
    manifest = {
        "schema_version": 1, "version": version,
        "source_as_of": preview["source_as_of"],
        "download_url": f"https://github.com/{repo}/releases/download/{tag}/{archive.name}",
        "size_bytes": size, "sha256": sha256,
    }
    (candidate / "latest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return tag


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--test-release", action="store_true")
    args = parser.parse_args()
    print(prepare(args.candidate, args.repo, "jobs-test-" if args.test_release else "jobs-"))
