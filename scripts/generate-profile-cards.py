import argparse
import json
import math
import os
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape


USERNAME = "SbiaYouness"
GITHUB_API = "https://api.github.com"
GRAPHQL_QUERY = """
query ($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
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
BACKGROUND = "#0B1220"
ACCENT = "#42D3B4"
TEXT = "#F4F7FA"
MUTED = "#AEBFCC"
TRACK = "#142638"


def api_request(url, token, payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=body,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "SbiaYouness-profile-readme",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_public_repositories(token):
    repositories = []
    page = 1
    while True:
        query = urlencode(
            {
                "visibility": "public",
                "type": "owner",
                "sort": "full_name",
                "per_page": 100,
                "page": page,
            }
        )
        batch = api_request(
            f"{GITHUB_API}/users/{USERNAME}/repos?{query}",
            token,
        )
        repositories.extend(
            repository
            for repository in batch
            if repository.get("owner", {}).get("login", "").lower()
            == USERNAME.lower()
            and not repository.get("private", True)
        )
        if len(batch) < 100:
            break
        page += 1

    if not repositories:
        raise RuntimeError("GitHub returned no public repositories.")
    return repositories


def fetch_contribution_calendar(token, now):
    start = now - timedelta(days=365)
    variables = {
        "login": USERNAME,
        "from": start.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "to": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    result = api_request(
        f"{GITHUB_API}/graphql",
        token,
        {"query": GRAPHQL_QUERY, "variables": variables},
    )
    if result.get("errors"):
        messages = "; ".join(
            error.get("message", "Unknown GraphQL error")
            for error in result["errors"]
        )
        raise RuntimeError(f"GitHub contribution query failed: {messages}")

    user = result.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub returned no profile data for {USERNAME}.")
    return user["contributionsCollection"]["contributionCalendar"], start.date(), now.date()


def text_element(x, y, value, size, color, weight="400", family="Inter,Arial,sans-serif"):
    return (
        f'<text x="{x}" y="{y}" fill="{color}" font-family="{family}" '
        f'font-size="{size}" font-weight="{weight}">{escape(str(value))}</text>'
    )


def render_repository_card(repositories):
    language_counts = Counter(
        repository["language"]
        for repository in repositories
        if repository.get("language")
    )
    sorted_languages = sorted(
        language_counts.items(),
        key=lambda item: (-item[1], item[0].lower()),
    )
    visible_languages = sorted_languages[:4]
    other_count = len(repositories) - sum(count for _, count in visible_languages)
    if other_count:
        has_unclassified = any(
            not repository.get("language") for repository in repositories
        )
        label = "Other / no language" if has_unclassified else "Other"
        visible_languages.append((label, other_count))

    fork_count = sum(1 for repository in repositories if repository.get("fork"))
    max_count = max(count for _, count in visible_languages)
    rows = []
    for index, (language, count) in enumerate(visible_languages):
        y = 82 + index * 21
        bar_width = round(196 * count / max_count)
        rows.extend(
            [
                text_element(24, y, language, 12, MUTED),
                f'<rect x="196" y="{y - 11}" width="196" height="5" rx="2.5" fill="{TRACK}"/>',
                f'<rect x="196" y="{y - 11}" width="{bar_width}" height="5" rx="2.5" fill="{ACCENT}">',
                f'<animate attributeName="width" from="0" to="{bar_width}" dur="0.9s" '
                f'begin="{index * 0.08:.2f}s" fill="freeze"/>',
                "</rect>",
                text_element(454, y, count, 12, TEXT, "600"),
            ]
        )

    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="495" height="210" viewBox="0 0 495 210">',
            f'<rect width="495" height="210" rx="10" fill="{BACKGROUND}"/>',
            text_element(24, 30, "Repositories by primary language", 16, ACCENT, "600"),
            text_element(
                24,
                50,
                f"{len(repositories)} public repositories | {fork_count} forks included",
                11,
                MUTED,
            ),
            *rows,
            "</svg>",
            "",
        ]
    )


def render_activity_card(calendar, start_date, end_date):
    weeks = []
    for week in calendar["weeks"]:
        days = [
            day
            for day in week["contributionDays"]
            if start_date.isoformat() <= day["date"] <= end_date.isoformat()
        ]
        if days:
            weeks.append(sum(day["contributionCount"] for day in days))
    if not weeks:
        raise RuntimeError("GitHub returned an empty contribution calendar.")

    left, right, top, bottom = 56, 970, 80, 224
    maximum = max(weeks) or 1
    points = []
    for index, value in enumerate(weeks):
        x = left + (right - left) * index / max(1, len(weeks) - 1)
        y = bottom - (bottom - top) * value / maximum
        points.append((x, y))

    line_path = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in points)
    area_path = (
        f"M {points[0][0]:.1f} {bottom} "
        + " L ".join(f"{x:.1f} {y:.1f}" for x, y in points)
        + f" L {points[-1][0]:.1f} {bottom} Z"
    )
    path_length = sum(
        math.hypot(
            points[index][0] - points[index - 1][0],
            points[index][1] - points[index - 1][1],
        )
        for index in range(1, len(points))
    )
    path_length = max(1, round(path_length))

    grid = []
    for ratio in (0, 0.5, 1):
        y = bottom - (bottom - top) * ratio
        value = round(maximum * ratio)
        grid.extend(
            [
                f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="{TRACK}" stroke-width="1"/>',
                text_element(left - 12, y + 4, value, 10, MUTED, family="monospace"),
            ]
        )

    month_labels = []
    for week_index, week in enumerate(calendar["weeks"]):
        for day in week["contributionDays"]:
            current = date.fromisoformat(day["date"])
            if current.day == 1 and start_date <= current <= end_date:
                x = left + (right - left) * week_index / max(1, len(weeks) - 1)
                month_labels.append(text_element(round(x), 248, current.strftime("%b"), 10, MUTED))
                break

    latest_x, latest_y = points[-1]
    total = calendar["totalContributions"]
    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="275" viewBox="0 0 1000 275">',
            "<defs>",
            '<linearGradient id="area" x1="0" y1="0" x2="0" y2="1">',
            f'<stop offset="0%" stop-color="{ACCENT}" stop-opacity="0.34"/>',
            f'<stop offset="100%" stop-color="{ACCENT}" stop-opacity="0.02"/>',
            "</linearGradient>",
            "</defs>",
            f'<rect width="1000" height="275" rx="10" fill="{BACKGROUND}"/>',
            text_element(32, 36, "Contribution activity", 17, ACCENT, "600"),
            text_element(32, 56, "GitHub contributions · past 12 months", 11, MUTED),
            text_element(950, 43, total, 24, TEXT, "600"),
            text_element(950, 59, "TOTAL", 9, MUTED, family="monospace"),
            *grid,
            f'<path d="{area_path}" fill="url(#area)"/>',
            f'<path d="{line_path}" fill="none" stroke="{ACCENT}" stroke-width="2.5" '
            f'stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="{path_length}" '
            f'stroke-dashoffset="{path_length}">',
            f'<animate attributeName="stroke-dashoffset" from="{path_length}" '
            'to="0" dur="1.8s" fill="freeze"/>',
            "</path>",
            f'<circle cx="{latest_x:.1f}" cy="{latest_y:.1f}" r="4" fill="{ACCENT}">',
            '<animate attributeName="r" values="3;5;3" dur="2.6s" repeatCount="indefinite"/>',
            '<animate attributeName="opacity" values="1;0.65;1" dur="2.6s" repeatCount="indefinite"/>',
            "</circle>",
            *month_labels,
            "</svg>",
            "",
        ]
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("dist"))
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to generate profile cards.")

    now = datetime.now(timezone.utc).replace(microsecond=0)
    repositories = fetch_public_repositories(token)
    calendar, start_date, end_date = fetch_contribution_calendar(token, now)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "profile-repositories.svg").write_text(
        render_repository_card(repositories),
        encoding="utf-8",
    )
    (args.output_dir / "profile-activity.svg").write_text(
        render_activity_card(calendar, start_date, end_date),
        encoding="utf-8",
    )
    print(
        f"Generated cards for {len(repositories)} public repositories "
        f"({sum(1 for repo in repositories if repo.get('fork'))} forks) and "
        f"{calendar['totalContributions']} contributions."
    )


if __name__ == "__main__":
    main()
