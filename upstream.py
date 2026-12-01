"""Fetch the verified public jobs snapshot and a revision-pinned source catalog."""
import base64
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen

REPO = "lijiaqi-AI-Product-Manager/job_radar"
API = f"https://api.github.com/repos/{REPO}"


def digest(path):
    with path.open("rb") as stream:
        result = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def read_json(url):
    with urlopen(url, timeout=60) as response:
        return json.load(response)


def fetch(cache):
    cache.mkdir(parents=True, exist_ok=True)
    release = read_json(f"{API}/releases/tags/data-latest")
    match = re.search(r"<!--jobradar-snapshot:([A-Za-z0-9+/=]+)-->", release["body"])
    if not match:
        raise ValueError("上游缺少快照清单")
    manifest = json.loads(base64.b64decode(match[1], validate=True))
    if manifest["version"] != 1:
        raise ValueError("不支持的上游清单版本")
    entry = manifest["files"]["jobs.db.gz"]
    sha = entry["sha256"]
    if not re.fullmatch("[0-9a-f]{64}", sha) or entry["asset"] != sha[:20] + "-jobs.db.gz":
        raise ValueError("上游文件名或摘要有误")
    asset = next(a for a in release["assets"] if a["name"] == entry["asset"])
    if asset["size"] != entry["size"]:
        raise ValueError("上游文件大小与清单不一致")
    archive = cache / entry["asset"]
    if not archive.exists() or digest(archive) != sha:
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            partial = Path(temp) / "download"
            url = f"https://github.com/{REPO}/releases/download/data-latest/{entry['asset']}"
            with urlopen(url, timeout=90) as response, partial.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            if partial.stat().st_size != entry["size"] or digest(partial) != sha:
                raise ValueError("快照完整性校验失败")
            os.replace(partial, archive)
    revision = read_json(f"{API}/commits/main")["sha"]
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("来源目录版本无效")
    catalog = read_json(f"https://raw.githubusercontent.com/{REPO}/{revision}/src/jobradar/_data/source_catalog.json")
    if not isinstance(catalog, dict) or not catalog:
        raise ValueError("来源目录为空")
    return archive, catalog, {"generation": manifest["generation"], "jobs_sha256": sha,
                              "catalog_revision": revision}
