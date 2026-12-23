#!/usr/bin/env python3
"""Generate minimalist light and dark GitHub contribution SVG cards.

Zero external dependencies (Python 3 standard library only).
Published daily to the `output` branch by `.github/workflows/activity.yml`.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

USERNAME = "boasvanjosep"
OUT_DIR = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()

THEMES = {
    "light": {
        "ink": "#131416",
        "muted": "#5b5e63",
        "line": "#dcddda",
        "empty": "#ebecea",
        "accent": ["#bfe7ea", "#73cfd7", "#23a8b5", "#0d7380"],
    },
    "dark": {
        "ink": "#e8e9eb",
        "muted": "#9a9ea5",
        "line": "#2a2c31",
        "empty": "#1c1e22",
        "accent": ["#143b42", "#1b6470", "#29a3b5", "#56dce8"],
    },
}


def http_get(url: str, headers: dict[str, str] | None = None) -> str:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_user() -> dict:
    headers = {
        "User-Agent": USERNAME,
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    return json.loads(http_get(f"https://api.github.com/users/{USERNAME}", headers))


def fetch_year_graphql(year: int) -> dict[str, int] | None:
    if not TOKEN:
        return None
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({
        "query": query,
        "variables": {
            "login": USERNAME,
            "from": f"{year}-01-01T00:00:00Z",
            "to": f"{year}-12-31T23:59:59Z",
        },
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "User-Agent": USERNAME,
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        return None
    weeks = (
        data.get("data", {})
        .get("user", {})
        .get("contributionsCollection", {})
        .get("contributionCalendar", {})
        .get("weeks", [])
    )
    days: dict[str, int] = {}
    for w in weeks:
        for d in w.get("contributionDays", []):
            days[d["date"]] = int(d["contributionCount"])
    return days if days else None


def fetch_year_html(year: int) -> dict[str, int]:
    url = f"https://github.com/users/{USERNAME}/contributions?from={year}-01-01&to={year}-12-31"
    body = http_get(url, {"User-Agent": USERNAME})
    id_to_date = {
        m.group(2): m.group(1)
        for m in re.finditer(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*id="([^"]+)"', body)
    }
    # Fallback attribute order
    if not id_to_date:
        id_to_date = {
            m.group(1): m.group(2)
            for m in re.finditer(r'id="([^"]+)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"', body)
        }
    days: dict[str, int] = {}
    for m in re.finditer(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>([^<]*)</tool-tip>', body):
        date_str = id_to_date.get(m.group(1))
        if date_str:
            num_m = re.match(r"^\s*(\d+)", m.group(2))
            days[date_str] = int(num_m.group(1)) if num_m else 0
    if not days:
        raise RuntimeError(f"Failed to parse contributions for {year}")
    return days


def fetch_year(year: int) -> dict[str, int]:
    gql = fetch_year_graphql(year)
    if gql:
        return gql
    return fetch_year_html(year)


def render_svg(days: list[tuple[str, int]], stats: dict, theme: dict) -> str:
    nonzero = sorted(c for _, c in days if c > 0)
    if nonzero:
        q = [nonzero[int(p * (len(nonzero) - 1))] for p in (0.25, 0.50, 0.75)]
    else:
        q = [1, 1, 1]

    def cell_color(count: int) -> str:
        if count <= 0:
            return theme["empty"]
        if count <= q[0]:
            return theme["accent"][0]
        if count <= q[1]:
            return theme["accent"][1]
        if count <= q[2]:
            return theme["accent"][2]
        return theme["accent"][3]

    first_date = dt.date.fromisoformat(days[0][0])
    # Sunday-start week column (Sunday=0, Monday=1, ..., Saturday=6)
    pad = (first_date.weekday() + 1) % 7
    cells: list[tuple[str, int] | None] = [None] * pad + list(days)
    weeks = math.ceil(len(cells) / 7)

    cell_size = 11
    gap = 3
    step = cell_size + gap
    x0 = 24
    y0 = 118
    width = max(x0 * 2 + weeks * step, 760)
    height = y0 + 7 * step + 34

    rects = []
    for idx, item in enumerate(cells):
        if item is None:
            continue
        date_str, count = item
        cx = x0 + (idx // 7) * step
        cy = y0 + (idx % 7) * step
        rects.append(
            f'<rect x="{cx}" y="{cy}" width="{cell_size}" height="{cell_size}" '
            f'rx="2" fill="{cell_color(count)}"><title>{count} on {date_str}</title></rect>'
        )

    month_labels = []
    prev_ym = ""
    for w in range(weeks):
        col = [c for c in cells[w * 7 : w * 7 + 7] if c is not None]
        if not col:
            continue
        ym = col[0][0][:7]
        if ym != prev_ym:
            prev_ym = ym
            d_obj = dt.date.fromisoformat(col[0][0])
            month_labels.append(
                f'<text x="{x0 + w * step}" y="{y0 - 8}" class="m">{d_obj.strftime("%b")}</text>'
            )

    metrics = [
        ("Contributions", f"{stats['total']:,}"),
        ("Active days", str(stats["active"])),
        ("Longest streak", f"{stats['longest']} days"),
        ("Public repositories", str(stats["repos"])),
    ]
    metric_svg = "".join(
        f'<g transform="translate({x0 + i * 180},30)">'
        f'<text class="m">{html.escape(k)}</text>'
        f'<text y="30" class="v">{html.escape(v)}</text></g>'
        for i, (k, v) in enumerate(metrics)
    )

    legend_colors = [theme["empty"], *theme["accent"]]
    legend_svg = "".join(
        f'<rect x="{width - x0 - 150 + 38 + i * 14}" y="{height - 22}" '
        f'width="{cell_size}" height="{cell_size}" rx="2" fill="{c}"/>'
        for i, c in enumerate(legend_colors)
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{stats["total"]} GitHub contributions since {html.escape(stats["since"])}">\n'
        f'<style>text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;'
        f'fill:{theme["muted"]};font-size:12px}}.v{{fill:{theme["ink"]};font-size:24px;font-weight:600;'
        f'letter-spacing:-.02em}}.s{{font-size:11px}}</style>\n'
        f'<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="6" fill="none" stroke="{theme["line"]}"/>\n'
        f"{metric_svg}\n"
        f'<line x1="{x0}" x2="{width - x0}" y1="84" y2="84" stroke="{theme["line"]}"/>\n'
        f'{"".join(month_labels)}\n'
        f'{"".join(rects)}\n'
        f'<text x="{x0}" y="{height - 13}" class="s">Since {html.escape(stats["since_label"])} · updated {html.escape(stats["updated"])}</text>\n'
        f'<text x="{width - x0 - 150}" y="{height - 13}" class="s">Less</text>{legend_svg}'
        f'<text x="{width - x0}" y="{height - 13}" class="s" text-anchor="end">More</text>\n'
        f"</svg>\n"
    )


def main() -> None:
    user = fetch_user()
    start_iso = user["created_at"][:10]
    wib = dt.timezone(dt.timedelta(hours=7))
    now_wib = dt.datetime.now(wib)
    today_iso = now_wib.date().isoformat()

    all_days: dict[str, int] = {}
    for year in range(int(start_iso[:4]), int(today_iso[:4]) + 1):
        all_days.update(fetch_year(year))

    days = sorted(
        (d, c) for d, c in all_days.items() if start_iso <= d <= today_iso
    )
    if not days:
        raise RuntimeError("No contribution days found")

    longest = 0
    streak = 0
    for _, count in days:
        if count > 0:
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0

    start_date = dt.date.fromisoformat(start_iso)
    stats = {
        "total": sum(c for _, c in days),
        "active": sum(1 for _, c in days if c > 0),
        "longest": longest,
        "repos": int(user["public_repos"]),
        "since": start_iso,
        "since_label": start_date.strftime("%B %Y"),
        "updated": f"{now_wib.day} {now_wib.strftime('%b %Y')}",
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, theme in THEMES.items():
        out_path = OUT_DIR / f"activity-{name}.svg"
        out_path.write_text(render_svg(days, stats, theme), encoding="utf-8")

    print(
        f"activity: {stats['total']} contributions, {stats['active']} active days, "
        f"longest {stats['longest']}d, {len(days)} days -> {OUT_DIR}/"
    )


if __name__ == "__main__":
    main()
