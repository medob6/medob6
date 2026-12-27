"""Draw the last 31 days of contributions as one image per day.

GitHub shows README images without scripts, so a single chart cannot react to
the mouse. Splitting it into one image per day lets each day carry its own
tooltip and link to that day's section of ACTIVITY.md, which this script also
writes.
"""
import collections
import datetime as dt
import html
import json
import os
import pathlib
import re
import shutil
import sys
import urllib.parse
import urllib.request

USER = os.environ.get("GRAPH_USER", "medob6")
DAYS = 31
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "assets" / "graph"
COL, AXIS, HEIGHT, TOP, BOTTOM = 40, 80, 420, 80, 350
PANEL, GRID, TEXT = "#212429", "#34373d", "#f1f3f8"
LINE, DOT, FILL = "#4f8be8", "#7ab0f0", "#7a4f9a"
KINDS = {
    "commitContributionsByRepository": "commit",
    "pullRequestContributionsByRepository": "pull request",
    "issueContributionsByRepository": "issue",
    "pullRequestReviewContributionsByRepository": "review",
}
QUERY = """query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) { name contributionsCollection(from: $from, to: $to) {
    contributionCalendar { weeks { contributionDays { date contributionCount } } }
    %s
  } } }""" % "\n    ".join(
    f"{field}(maxRepositories: 100) {{ repository {{ nameWithOwner isPrivate }} "
    f"contributions(first: 100) {{ nodes {{ occurredAt {'commitCount' if kind == 'commit' else ''} }} }} }}"
    for field, kind in KINDS.items()
)


def fetch():
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    start = (now - dt.timedelta(days=DAYS + 1)).isoformat()
    body = {"query": QUERY, "variables": {"login": USER, "from": start, "to": now.isoformat()}}
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps(body).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        reply = json.load(response)
    if reply.get("errors"):
        sys.exit(f"GitHub API error: {reply['errors']}")
    return reply["data"]["user"]


def parse(user):
    """Return the last days as (date, count) and the work behind each date."""
    collection = user["contributionsCollection"]
    weeks = collection["contributionCalendar"]["weeks"]
    days = [(d["date"], d["contributionCount"]) for w in weeks for d in w["contributionDays"]]
    work = collections.defaultdict(collections.Counter)
    for field, kind in KINDS.items():
        for group in collection[field]:
            if group["repository"]["isPrivate"]:
                continue
            for node in group["contributions"]["nodes"]:
                key = (kind, group["repository"]["nameWithOwner"])
                work[node["occurredAt"][:10]][key] += node.get("commitCount", 1)
    return sorted(days)[-DAYS:], work


def scale(peak):
    """Return (axis maximum, step) with at most ten gridlines."""
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if step * 9 >= peak:
            return step * max(1, -(-peak // step)), step
    return peak, peak


def curve(points):
    """Smooth path whose control points never overshoot the data."""
    path = f"M{points[0][0]} {points[0][1]:.1f}"
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        mid = (x0 + x1) / 2
        path += f"C{mid} {y0:.1f} {mid} {y1:.1f} {x1} {y1:.1f}"
    return path


def svg(x, width, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{HEIGHT}" '
        f'viewBox="{x} 0 {width} {HEIGHT}" preserveAspectRatio="none" '
        f'font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif">{body}</svg>\n'
    )


def plural(count, noun):
    return f"{count or 'No'} {noun}{'' if count == 1 else 's'}"


def heading(date):
    day = dt.date.fromisoformat(date)
    return f"{day:%A, %B} {day.day}"


def anchor(date):
    return heading(date).lower().replace(",", "").replace(" ", "-")


def write_log(days, work):
    """List what was done on each day, newest first."""
    lines = [
        "# Daily activity",
        "",
        f"What [{USER}](https://github.com/{USER}) worked on over the last {DAYS} days. Updated once a day from GitHub.",
    ]
    for date, count in reversed(days):
        lines += ["", f"## {heading(date)}", "", f"**{plural(count, 'contribution')}**"]
        items = sorted(work[date].items(), key=lambda item: -item[1])
        rest = count - sum(work[date].values())
        if items or rest > 0:
            lines.append("")
        for (kind, repo), number in items:
            url = f"https://github.com/{repo}"
            if kind == "commit":
                link = f"{url}/commits?author={USER}&since={date}&until={date}"
            else:
                word = {"pull request": f"is:pr author:{USER} created", "issue": f"is:issue author:{USER} created",
                        "review": f"is:pr reviewed-by:{USER} updated"}[kind]
                link = f"{url}/issues?q=" + urllib.parse.quote(f"{word}:{date}")
            lines.append(f"- [{plural(number, kind)}]({link}) in [{repo}]({url})")
        if rest > 0:
            lines.append(f"- {rest}{' more' if items else ''} in private repositories or not itemized by GitHub")
    (ROOT / "ACTIVITY.md").write_text("\n".join(lines) + "\n")


def main():
    user = json.loads(pathlib.Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else fetch()
    days, work = parse(user)
    write_log(days, work)
    top, step = scale(max(count for _, count in days))
    y = lambda value: BOTTOM - (BOTTOM - TOP) * value / top
    points = [(i * COL + COL / 2, y(count)) for i, (_, count) in enumerate(days)]
    line = curve(points)
    ticks = range(0, top + 1, step)
    end = COL * DAYS

    # Every image is a window onto the same drawing, so the pieces line up.
    title = html.escape(f"{user['name'] or USER}'s Contribution Graph")
    grid = "".join(f"M{points[0][0]} {y(t):.1f}H{points[-1][0]}" for t in ticks)
    grid += "".join(f"M{x} {TOP}V{BOTTOM}" for x, _ in points)
    base = (
        f'<rect x="{-AXIS}" width="{AXIS + end}" height="{HEIGHT}" rx="8" fill="{PANEL}"/>'
        f'<text x="{(end - AXIS) / 2}" y="40" text-anchor="middle" font-size="20" font-weight="600" fill="{TEXT}">{title}</text>'
        f'<path d="{grid}" stroke="{GRID}"/>'
        f'<path d="{line}V{BOTTOM}H{points[0][0]}Z" fill="{FILL}" fill-opacity=".16"/>'
        f'<path d="{line}" fill="none" stroke="{LINE}" stroke-width="3.5"/>'
    )
    labels = "".join(
        f'<text x="-6" y="{y(t) + 5:.1f}" text-anchor="end" font-size="15" font-weight="600" fill="{TEXT}">{t}</text>'
        for t in ticks
    )
    middle = (TOP + BOTTOM) / 2
    labels += (
        f'<text transform="translate(-52 {middle}) rotate(-90)" text-anchor="middle" '
        f'font-size="15" font-weight="600" fill="{TEXT}">Contributions</text>'
    )
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    (OUT / "axis.svg").write_text(svg(-AXIS, AXIS, base + labels))
    for i, (date, _) in enumerate(days):
        px, py = points[i]
        body = (
            f'{base}<circle cx="{px}" cy="{py:.1f}" r="5.5" fill="{DOT}"/>'
            f'<text x="{px}" y="{BOTTOM + 30}" text-anchor="middle" font-size="15" font-weight="600" fill="{TEXT}">{int(date[-2:])}</text>'
        )
        (OUT / f"day-{i:02d}.svg").write_text(svg(i * COL, COL, body))

    log = f"https://github.com/{USER}/{USER}/blob/main/ACTIVITY.md"

    def cell(stem, width, text, link):
        share = 99 * width / (AXIS + end)
        return f'<a href="{link}"><img src="./assets/graph/{stem}.svg" width="{share:.3f}%" alt="{text}" title="{text}"/></a>'

    cells = [cell("axis", AXIS, "Contributions per day", log)]
    for i, (date, count) in enumerate(days):
        text = f"{plural(count, 'contribution')} on {heading(date)}"
        cells.append(cell(f"day-{i:02d}", COL, text, f"{log}#{anchor(date)}"))

    # The cells must stay on one line: any space between them would show as a gap.
    block = '<p align="center">' + "".join(cells) + "</p>"
    readme = ROOT / "README.md"
    text, found = re.subn(
        r"(<!-- activity-graph:start -->\n).*?(\n<!-- activity-graph:end -->)",
        lambda m: m[1] + block + m[2],
        readme.read_text(),
        flags=re.S,
    )
    if found != 1:
        sys.exit("README.md needs one pair of activity-graph markers")
    readme.write_text(text)


if __name__ == "__main__":
    main()
