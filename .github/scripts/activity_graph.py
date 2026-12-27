"""Draw the last 31 days of contributions as one image per day.

GitHub shows README images without scripts, so a single chart cannot react to
the mouse. Splitting it into one image per day lets each day carry its own
tooltip and link to that day's activity.
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys
import urllib.request

USER = os.environ.get("GRAPH_USER", "medob6")
DAYS = 31
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "assets" / "graph"
COL, AXIS, HEIGHT, TOP, BOTTOM = 40, 44, 300, 20, 260
THEMES = {
    "dark": {"line": "#39d353", "dot": "#e6edf3", "grid": "#30363d", "text": "#8b949e"},
    "light": {"line": "#2da44e", "dot": "#1f2328", "grid": "#d0d7de", "text": "#59636e"},
}
QUERY = """query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) { contributionsCollection(from: $from, to: $to) {
    contributionCalendar { weeks { contributionDays { date contributionCount } } } } } }"""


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
    weeks = reply["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [(d["date"], d["contributionCount"]) for w in weeks for d in w["contributionDays"]]
    return sorted(days)[-DAYS:]


def scale(peak):
    """Return (axis maximum, step) with about four gridlines."""
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if step * 4 >= peak:
            return step * 4, step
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


def main():
    if len(sys.argv) > 1:
        days = [tuple(d) for d in json.loads(pathlib.Path(sys.argv[1]).read_text())]
    else:
        days = fetch()
    top, step = scale(max(count for _, count in days))
    y = lambda value: BOTTOM - (BOTTOM - TOP) * value / top
    points = [(i * COL + COL / 2, y(count)) for i, (_, count) in enumerate(days)]
    line = curve(points)
    ticks = range(0, top + 1, step)

    OUT.mkdir(parents=True, exist_ok=True)
    for name, c in THEMES.items():
        labels = "".join(
            f'<text x="{AXIS - 8}" y="{y(t) + 5:.1f}" text-anchor="end" font-size="14" fill="{c["text"]}">{t}</text>'
            for t in ticks
        )
        (OUT / f"axis-{name}.svg").write_text(svg(0, AXIS, labels))
        for i, (date, _) in enumerate(days):
            left, (px, py) = i * COL, points[i]
            grid = "".join(f"M{left - 1} {y(t):.1f}h{COL + 2}" for t in ticks)
            body = (
                f'<path d="{grid}" stroke="{c["grid"]}"/>'
                f'<path d="M{px} {TOP}V{BOTTOM}" stroke="{c["grid"]}" stroke-dasharray="2 4"/>'
                f'<path d="{line}V{BOTTOM}H{points[0][0]}Z" fill="{c["line"]}" fill-opacity=".16"/>'
                f'<path d="{line}" fill="none" stroke="{c["line"]}" stroke-width="3"/>'
                f'<circle cx="{px}" cy="{py:.1f}" r="5" fill="{c["dot"]}"/>'
                f'<text x="{px}" y="{BOTTOM + 25}" text-anchor="middle" font-size="14" fill="{c["text"]}">{int(date[-2:])}</text>'
            )
            (OUT / f"day-{i:02d}-{name}.svg").write_text(svg(left, COL, body))

    total = AXIS + COL * DAYS

    def image(stem, width, text):
        return (
            f'<picture><source media="(prefers-color-scheme: light)" srcset="./assets/graph/{stem}-light.svg"/>'
            f'<img src="./assets/graph/{stem}-dark.svg" width="{99 * width / total:.3f}%" alt="{text}" title="{text}"/></picture>'
        )

    cells = [f'<a href="https://github.com/{USER}">{image("axis", AXIS, "Contributions per day")}</a>']
    for i, (date, count) in enumerate(days):
        day = dt.date.fromisoformat(date)
        noun = "contribution" if count == 1 else "contributions"
        text = f"{count or 'No'} {noun} on {day:%A, %B} {day.day}"
        link = f"https://github.com/{USER}?tab=overview&amp;from={date}&amp;to={date}"
        cells.append(f'<a href="{link}">{image(f"day-{i:02d}", COL, text)}</a>')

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
