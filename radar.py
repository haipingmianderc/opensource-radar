#!/usr/bin/env python3
"""opensource-radar: find valuable GitHub projects, scored, in one page.

Reads queries from queries.yaml (three groups: ai_tools, muse_grok,
trading), hits the GitHub Search API, and prints a Markdown report
grouped by category, ranked by a simple "new + alive + used" score.

Usage:
    pip install -r requirements.txt
    python3 radar.py                  # live run, no key needed (60/hr)
    python3 radar.py --demo           # no API call, uses /tmp/radar-seed/
    python3 radar.py --output out.md  # also write the report to a file
    python3 radar.py --group trading  # only one group

With a token the limit is much higher:
    cp .env.example .env   # then put your token in .env
    export GITHUB_TOKEN=<redacted>

Data source: GitHub Search API (https://api.github.com/search/repositories).
Every star/fork/date in the output comes from that API (or, in --demo,
from the seed files pulled from it on 2026-12-05). Nothing is invented.

Scoring ("new + alive + used", max 100):
  - Fresh: created within 90 days +30, 180 days +15, 365 days +5
  - Active: pushed within 30 days +30, 90 days +15, 365 days +5
  - Used: stars up to +25 (log scale), forks up to +10 (log scale),
    has a description +5
  - Excluded: 0 stars or 0 forks, or no push in 2 years.
  - Tag "老牌": created over 2 years ago, still pushed within 90 days,
    5,000+ stars — old creation date alone does not disqualify it.
  - Tag "新星": created within 90 days with 100+ stars.

Not investment advice. A high score means "worth a look", not "safe
to run with real money" — especially for trading bots.
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent
QUERIES_FILE = BASE_DIR / "queries.yaml"
API_URL = "https://api.github.com/search/repositories"
PER_PAGE = 8
NOW = datetime.now(timezone.utc)

GROUP_LABELS = {
    "ai_tools": "AI 工具",
    "muse_grok": "Muse / Grok 技能",
    "trading": "交易相关",
}

# --demo seed files, pulled from the GitHub Search API on 2026-12-05.
# Each file is one raw search response (total_count + items).
SEED_GROUP_FILES = {
    "ai_tools": ["ai_agent.json", "claude_skill.json", "mcp.json"],
    "muse_grok": ["grok.json", "muse_skill.json"],
    "trading": ["trading.json", "crypto_quant.json"],
}
SEED_DIR = Path("/tmp/radar-seed")
SEED_DATE = "2026-12-05"


def load_dotenv() -> None:
    """Load a local .env file (KEY=VALUE lines) without any dependency."""
    env_file = BASE_DIR / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def parse_queries(path: Path) -> dict:
    """Minimal parser for this project's queries.yaml format.

    Only the shape used in queries.yaml is supported:
        group_name:
          - q: "<query>"
            intent: "<why this query>"
    Lines starting with # are comments. No PyYAML dependency on purpose
    (requirements.txt is requests only).
    """
    groups: dict = {}
    current = None
    current_item = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue
        if not line.startswith((" ", "\t")) and line.endswith(":"):
            current = line[:-1].strip()
            groups.setdefault(current, [])
            current_item = None
            continue
        stripped = line.strip()
        if stripped.startswith("- q:"):
            current_item = {"q": _unquote(stripped[4:].strip()), "intent": ""}
            groups[current].append(current_item)
        elif stripped.startswith("intent:") and current_item is not None:
            current_item["intent"] = _unquote(stripped[len("intent:"):].strip())
    return groups


def _unquote(s: str) -> str:
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    return s


def _days_ago(iso: str) -> int | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (NOW - dt).days


def score_repo(repo: dict) -> tuple[int, list[str]]:
    """Return (score, tags). Assumes the repo already passed the filters."""
    score = 0
    tags: list[str] = []
    created_days = _days_ago(repo.get("created_at", ""))
    pushed_days = _days_ago(repo.get("pushed_at", ""))

    if created_days is not None:
        if created_days <= 90:
            score += 30
        elif created_days <= 180:
            score += 15
        elif created_days <= 365:
            score += 5
    if pushed_days is not None:
        if pushed_days <= 30:
            score += 30
        elif pushed_days <= 90:
            score += 15
        elif pushed_days <= 365:
            score += 5

    stars = repo.get("stargazers_count", 0)
    forks = repo.get("forks_count", 0)
    score += min(25, round(8 * math.log10(stars + 1)))
    score += min(10, round(4 * math.log10(forks + 1)))
    if (repo.get("description") or "").strip():
        score += 5

    if (
        created_days is not None
        and pushed_days is not None
        and created_days > 730
        and pushed_days <= 90
        and stars >= 5000
    ):
        tags.append("老牌")
    if created_days is not None and created_days <= 90 and stars >= 100:
        tags.append("新星")
    if pushed_days is not None and pushed_days <= 7:
        tags.append("活跃")
    return min(100, score), tags


def keep_repo(repo: dict) -> bool:
    """The 'worth a look' filter: used by someone, and not abandoned."""
    if repo.get("stargazers_count", 0) <= 0 or repo.get("forks_count", 0) <= 0:
        return False
    pushed_days = _days_ago(repo.get("pushed_at", ""))
    if pushed_days is None or pushed_days > 730:
        return False
    return True


def search_live(query: str, token: str | None) -> list[dict]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "opensource-radar",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.get(
        API_URL,
        params={"q": query, "sort": "stars", "order": "desc", "per_page": PER_PAGE},
        headers=headers,
        timeout=30,
    )
    if resp.status_code in (403, 429):
        remaining = resp.headers.get("X-RateLimit-Remaining", "?")
        reset = resp.headers.get("X-RateLimit-Reset", "?")
        raise RuntimeError(
            f"GitHub API rate limit hit (remaining={remaining}, reset={reset}). "
            "Set GITHUB_TOKEN in .env or wait, or run with --demo."
        )
    resp.raise_for_status()
    return resp.json().get("items", [])


def load_seed(seed_dir: Path) -> dict[str, list[dict]]:
    """Load the 2026-12-05 seed responses. Returns {group: [repo, ...]}."""
    out: dict[str, list[dict]] = {}
    for group, files in SEED_GROUP_FILES.items():
        repos: list[dict] = []
        for name in files:
            path = seed_dir / name
            if not path.is_file():
                print(f"warning: seed file missing: {path}", file=sys.stderr)
                continue
            repos.extend(json.loads(path.read_text(encoding="utf-8")).get("items", []))
        out[group] = repos
    return out


def collect(groups: dict, demo: bool, token: str | None, seed_dir: Path,
            only_group: str | None) -> tuple[dict[str, list[dict]], str]:
    """Return ({group: [scored repo, ...]}, source_note). Dedupes by repo."""
    wanted = [only_group] if only_group else list(groups)
    source = f"GitHub Search API 实测，{NOW.strftime('%Y-%m-%d %H:%M')} UTC"
    raw: dict[str, list[dict]] = {}
    if demo:
        seed = load_seed(seed_dir)
        raw = {g: seed.get(g, []) for g in wanted}
        source = f"种子数据：GitHub Search API，拉取于 {SEED_DATE}（--demo，未调 API）"
    else:
        for group in wanted:
            repos: list[dict] = []
            for item in groups[group]:
                print(f"[{group}] {item['q']}", file=sys.stderr)
                repos.extend(search_live(item["q"], token))
            raw[group] = repos

    seen: set[str] = set()
    scored: dict[str, list[dict]] = {}
    for group in wanted:
        rows = []
        for repo in raw.get(group, []):
            name = repo.get("full_name", "")
            if not name or name in seen or not keep_repo(repo):
                continue
            seen.add(name)
            score, tags = score_repo(repo)
            rows.append({**repo, "_score": score, "_tags": tags})
        rows.sort(key=lambda r: (-r["_score"], -r.get("stargazers_count", 0)))
        scored[group] = rows
    return scored, source


def _fmt_date(iso: str) -> str:
    return iso[:10] if iso else "-"


def render(scored: dict[str, list[dict]], source: str) -> str:
    lines = [
        "# 开源雷达",
        "",
        f"数据来源：{source}。星数、fork、日期全部来自 GitHub API，未编造。",
        "评分 = 新 + 活 + 有人用（见 README 评分规则）。高分 = 值得看一眼，",
        "不是“能放心跑”，交易类尤其要自己再核查。",
        "",
    ]
    for group, rows in scored.items():
        label = GROUP_LABELS.get(group, group)
        lines.append(f"## {label}")
        lines.append("")
        if not rows:
            lines.append("本组暂无符合条件的项目。")
            lines.append("")
            continue
        lines.append("| 项目 | ⭐ | Fork | 语言 | 创建 | 最近更新 | 评分 | 标签 | 简介 |")
        lines.append("| --- | ---: | ---: | --- | --- | --- | ---: | --- | --- |")
        for r in rows:
            desc = (r.get("description") or "").replace("|", "／").replace("\n", " ").strip()
            if len(desc) > 60:
                desc = desc[:60] + "…"
            tags = "、".join(r["_tags"]) if r["_tags"] else "-"
            lines.append(
                f"| [{r['full_name']}]({r.get('html_url', '')}) "
                f"| {r.get('stargazers_count', 0):,} "
                f"| {r.get('forks_count', 0):,} "
                f"| {r.get('language') or '-'} "
                f"| {_fmt_date(r.get('created_at', ''))} "
                f"| {_fmt_date(r.get('pushed_at', ''))} "
                f"| {r['_score']} | {tags} | {desc} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="opensource-radar: GitHub 项目雷达")
    parser.add_argument("--demo", action="store_true",
                        help="不调 API，用 /tmp/radar-seed/ 的 2026-12-05 种子数据出样例")
    parser.add_argument("--output", help="把报告写到这个文件（同时也打印到 stdout）")
    parser.add_argument("--queries", default=str(QUERIES_FILE),
                        help="queries.yaml 路径")
    parser.add_argument("--group", choices=list(GROUP_LABELS),
                        help="只跑一组：ai_tools / muse_grok / trading")
    parser.add_argument("--seed-dir", default=str(SEED_DIR),
                        help="--demo 的种子数据目录")
    args = parser.parse_args()

    load_dotenv()
    token = os.environ.get("GITHUB_TOKEN", "").strip() or None
    try:
        groups = parse_queries(Path(args.queries))
    except FileNotFoundError:
        print(f"queries file not found: {args.queries}", file=sys.stderr)
        return 1
    if args.group and args.group not in groups:
        print(f"group {args.group} not in queries file", file=sys.stderr)
        return 1

    try:
        scored, source = collect(groups, args.demo, token, Path(args.seed_dir), args.group)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except requests.RequestException as e:
        print(f"error: GitHub API 请求失败：{e}", file=sys.stderr)
        return 2

    report = render(scored, source)
    print(report)
    if args.output:
        Path(args.output).write_text(report, encoding="utf-8")
        print(f"written to {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
