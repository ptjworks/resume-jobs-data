"""Offline checks for mirrored routes, duplicate listings, and inconsistent metadata."""
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from itertools import combinations
from urllib.parse import parse_qs, urlsplit


# Every inspected sample in this legacy route family redirected to Baidu's
# general recruitment site. The independent kunlunxin1.zhiye.com portal is separate.
REDIRECTING_ROUTES = {
    "beisen-legacy-kunlunxin": (
        "kunlunxin.zhiye.com",
        re.compile(r"/(?:zpdetail/[0-9]+|xiangqing)"),
    ),
}
UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", re.I)
POSTING_CODE = re.compile(r"\(j[0-9]+\)$")
MATCH_FIELDS = ("title", "cities", "published_on", "recruit_type", "deadline", "grad_year", "degree_min")


def normalize_title(title):
    return "".join(unicodedata.normalize("NFKC", title).casefold().split())


def detail_identity(url, adapter, company):
    """Recognize a provider-scoped detail ID or use the exact detail URL."""
    parts = urlsplit(url)
    ids = parse_qs(parts.query).get("jobAdId", [])
    if ((adapter == "beisen" or (parts.hostname or "").endswith(".zhiye.com"))
            and re.fullmatch(r"/(?:campus|intern|social)/detail/?", parts.path)
            and len(ids) == 1 and UUID.fullmatch(ids[0])):
        return ("beisen", ids[0].lower())
    return ("url", url, normalize_title(company))


def review_pairs(groups):
    counts = Counter()
    for rows in groups:
        for pair in combinations(sorted({row["source_id"] for row in rows}), 2):
            counts[pair] += 1
    return [{"sources": pair, "groups": count} for pair, count in counts.most_common()]


def normalize_catalog(db, search, params, catalog):
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute(f"SELECT * FROM ({search}) WHERE link_kind='source_page' ORDER BY id", params)
    detail_groups = defaultdict(list)
    code_groups = defaultdict(list)
    title_groups = defaultdict(list)
    url_titles = defaultdict(set)
    quarantined = Counter()
    removed = set()
    for row in rows:
        source = row["source_id"]
        url = row["url"]
        title = normalize_title(row["title"])
        cities = tuple(sorted(set(json.loads(row["cities"]))))
        published = row["published_on"]
        if title and cities and published:
            if POSTING_CODE.search(title):
                code_groups[title, cities, published].append(row)
            else:
                title_groups[normalize_title(row["company"]), title, cities, published].append(row)
        route = REDIRECTING_ROUTES.get(source)
        if route:
            parts = urlsplit(url)
            if parts.hostname == route[0] and route[1].fullmatch(parts.path):
                quarantined[source] += 1
                removed.add(row["id"])
                continue
        identity = detail_identity(url, catalog.get(source, {}).get("adapter"), row["company"])
        fields = (title, cities, published, row["recruit_type"], row["deadline"],
                  row["grad_year"], row["degree_min"])
        detail_groups[identity].append((fields, row))
        url_titles[url].add(title)

    deduplicated = Counter()
    conflicts = []
    conflict_fields = Counter()
    for candidates in detail_groups.values():
        if len(candidates) < 2:
            continue
        by_fields = defaultdict(list)
        for fields, row in candidates:
            by_fields[fields].append(row)
        if len(by_fields) > 1:
            conflicts.append([row for _, row in candidates])
            for index, field in enumerate(MATCH_FIELDS):
                if len({fields[index] for fields in by_fields}) > 1:
                    conflict_fields[field] += 1
        for matches in by_fields.values():
            if len(matches) < 2:
                continue
            keep = max(matches, key=lambda row: (
                row["availability"] == "recent", catalog.get(row["source_id"], {}).get("enabled") is True,
                row["source_kind"] == "official", row["last_seen"] or "",
            ))
            for row in matches:
                if row["id"] != keep["id"]:
                    removed.add(row["id"])
                    deduplicated[row["source_id"]] += 1
    code_review = [[row for row in matches if row["id"] not in removed] for matches in code_groups.values()]
    title_review = [[row for row in matches if row["id"] not in removed] for matches in title_groups.values()]
    db.executemany("DELETE FROM jobs WHERE id=?", ((id_,) for id_ in sorted(removed)))
    return {
        "quarantined_redirects_by_source": dict(quarantined),
        "deduplicated_by_source": dict(deduplicated),
        "code_matches_before_cleanup_by_pair": review_pairs(code_groups.values()),
        "unresolved_code_matches_by_pair": review_pairs(code_review),
        "unresolved_title_matches_by_pair": review_pairs(title_review),
        "detail_identity_conflicts": len(conflicts),
        "detail_conflicts_by_field": dict(conflict_fields),
        "detail_identity_conflicts_by_pair": review_pairs(conflicts),
        "detail_urls_with_multiple_titles": sum(len(titles) > 1 for titles in url_titles.values()),
        "review": {
            "code_matches": [[row["id"] for row in group] for group in code_review
                             if len({row["source_id"] for row in group}) > 1],
            "title_matches": [[row["id"] for row in group] for group in title_review
                              if len({row["source_id"] for row in group}) > 1],
            "detail_conflicts": [[row["id"] for row in group if row["id"] not in removed]
                                 for group in conflicts],
            "shared_detail_urls": [url for url, titles in url_titles.items() if len(titles) > 1],
        },
    }
