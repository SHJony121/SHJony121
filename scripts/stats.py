"""Generate four GitHub profile cards from public data. Uses the standard library."""
from collections import Counter
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
import json
import math
import os
import re

OWNER = "SHJony121"
DAY = timedelta(days=1)


class Calendar(HTMLParser):
    """Pair the accessible tooltips with their dates, never guess based on color."""
    def __init__(self, html):
        super().__init__()
        self.dates, self.days, self.title = {}, {}, []
        self.heading, self.tip = False, None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attributes):
        a = dict(attributes)
        if tag == "td" and "data-date" in a and "data-level" in a:
            self.dates[a["id"]] = date.fromisoformat(a["data-date"])
        if tag == "h2" and a.get("id") == "js-contribution-activity-description":
            self.heading = True
        if tag == "tool-tip":
            self.tip = self.dates.get(a.get("for"))

    def handle_data(self, text):
        if self.heading:
            self.title.append(text)
        if self.tip:
            match = re.search(r"(No|[\d,]+) contributions? on ", text)
            if match:
                self.days[self.tip] = 0 if match[1] == "No" else int(match[1].replace(",", ""))

    def handle_endtag(self, tag):
        if tag == "h2":
            self.heading = False
        if tag == "tool-tip":
            self.tip = None

    def total(self, year=None):
        period = str(year) if year else "the last year"
        title = " ".join(" ".join(self.title).split())
        match = re.search(r"([\d,]+) contributions? in " + period, title)
        if (not match or not 365 <= len(self.days) <= 367 or
                (max(self.days) - min(self.days)).days + 1 != len(self.days) or
                sum(self.days.values()) != int(match[1].replace(",", ""))):
            raise ValueError(f"GitHub calendar totals could not be verified for {period}")
        return sum(self.days.values())


def request(url, headers):
    req = Request(url, headers={"User-Agent": f"{OWNER}-profile-stats",
                                "Accept-Language": "en-US", **headers})
    with urlopen(req, timeout=30) as response:
        return response.read()


def api(path):
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    return json.loads(request("https://api.github.com" + path, headers))


def search(kind, filters="", page=1, limit=1):
    query = urlencode({"q": f"author:{OWNER} is:public {filters}".strip(),
                       "per_page": limit, "page": page})
    result = api(f"/search/{kind}?{query}")
    if result["incomplete_results"]:
        raise ValueError("GitHub returned incomplete results")
    return result


def fetch():
    account = api(f"/users/{OWNER}")
    joined = date.fromisoformat(account["created_at"][:10])
    url = f"https://github.com/users/{OWNER}/contributions"
    rolling = Calendar(request(url, {}).decode())
    rolling.total()
    start, end = min(rolling.days), max(rolling.days)
    lifetime = {}
    for year in range(joined.year, start.year + 1):
        cal = Calendar(request(f"{url}?from={year}-01-01&to={year}-12-31", {}).decode())
        cal.total(year)
        lifetime.update({d: n for d, n in cal.days.items() if joined <= d < start})
    lifetime.update(rolling.days)
    if len(lifetime) != (end - joined).days + 1:
        raise ValueError("Missing days in the user's public calendar")

    repos = []
    page = 1
    while True:
        batch = api(f"/users/{OWNER}/repos?type=owner&per_page=100&page={page}")
        repos.extend(r for r in batch if not r["private"] and not r["fork"])
        if len(batch) < 100:
            break
        page += 1
    languages = Counter()
    for repo in repos:
        if repo["name"].casefold() != OWNER.casefold():
            languages.update(api(f"/repos/{OWNER}/{quote(repo['name'], safe='')}/languages"))
    first = search("commits", limit=100)
    commits = first["total_count"]
    touched = set()
    for page in range(1, math.ceil(min(1000, commits) / 100) + 1):
        results = first if page == 1 else search("commits", page=page, limit=100)
        touched.update(c["repository"]["id"] for c in results["items"])
    overview = {
        "joined": joined.isoformat(), "followers": account["followers"],
        "stars": sum(repo["stargazers_count"] for repo in repos),
        "repos": account["public_repos"], "commits": commits,
        "contributed": str(len(touched)) + ("+" if commits > 1000 else ""),
        "pull_requests": search("issues", "is:pr")["total_count"],
        "merged": search("issues", "is:pr is:merged")["total_count"],
        "issues": search("issues", "is:issue")["total_count"],
    }
    if overview["merged"] > overview["pull_requests"]:
        raise ValueError("Inconsistent pull request counts")
    return rolling.days, lifetime, overview, languages


def streaks(days):
    """Return the current and longest streaks as (length, end date)."""
    best = run = 0
    last = peak = None
    end = max(days)
    for d in sorted(days):
        if days[d]:
            run = run + 1 if last and d == last + DAY else 1
            last = d
            if run > best:
                best, peak = run, d
    # Today's streak is still in progress if the last contribution was yesterday.
    return ((run, last) if last and last >= end - DAY else (0, None)), (best, peak)


BLUE, MINT, LILAC = "#84b4ff", "#5de4d1", "#c299ff"
TEXT, SOFT, LINE = "#f3f5ff", "#b7c0da", "#35415c"
PALETTE = {"TypeScript": "#469de6", "Python": "#ffda62", "CSS": "#bd92ff",
           "JavaScript": "#f98971", "Dockerfile": "#48d6dc", "Shell": "#8bd788",
           "HTML": "#e67bb5", "Other": "#a2aec8"}


def label(x, y, text, size=14, fill=TEXT, weight=500, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(text))}</text>')


def card(w, h, name, desc, pieces):
    pad = 3 if h == 194 else 0
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h+2*pad}" viewBox="0 {-pad} {w} {h+2*pad}" role="img" aria-labelledby="title desc">
<title id="title">{escape(name)}</title><desc id="desc">{escape(desc)}</desc>
<style>
text{{font-family:'Segoe UI',-apple-system,Arial,sans-serif;font-variant-numeric:tabular-nums}}
@media (prefers-reduced-motion:no-preference){{
.sweep{{animation:reveal 1.2s cubic-bezier(.21,.8,.35,1) both}}
@keyframes reveal{{from{{stroke-dashoffset:100}}to{{stroke-dashoffset:0}}}}
.flame{{animation:flicker 2s ease-in-out infinite;transform-box:fill-box;transform-origin:50% 100%}}
@keyframes flicker{{0%,100%{{transform:rotate(-5deg) scale(1,.92)}}48%{{transform:rotate(5deg) scale(.94,1.06)}}}}
}}
</style>
<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="10" fill="#191c2b" stroke="#333c54"/>
{chr(10).join(pieces)}
</svg>
"""


SYMBOLS = {
    "star": "M8 1 10.1 5.4 15 6.1 11.5 9.5 12.3 14.4 8 12.1 3.7 14.4 4.5 9.5 1 6.1 5.9 5.4Z",
    "commit": "M1 8h3.5m7 0H15M8 4.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 1 0 0-7",
    "pr": "M3 5v6M8 4h3a2 2 0 0 1 2 2v5M10 2 8 4l2 2M3 1.5a1.7 1.7 0 1 0 .01 0M3 11a1.7 1.7 0 1 0 .01 0M13 11a1.7 1.7 0 1 0 .01 0",
    "issue": "M8 1.4a6.6 6.6 0 1 0 .01 0M8 5v3.5m0 2.6v.1",
    "repo": "M2 12.7V3a1.5 1.5 0 0 1 1.5-1.5H13V11H3.7a1.7 1.7 0 0 0 0 3.4H5m5 0h3V11M5 4v4",
    "pulse": "M1 8h3l2.5-6L10 14l2.3-6H15",
    "clock": "M8 1.4a6.6 6.6 0 1 0 .01 0M8 4v4l3 2",
    "people": "M6 2a2.8 2.8 0 1 0 .01 0M1 14a5 5 0 0 1 10 0m0-12a2.8 2.8 0 0 1 0 5.6m1 2a4.5 4.5 0 0 1 3 4.4",
}


def icon(key, x, y, tint=LILAC):
    return (f'<path transform="translate({x} {y-13})" d="{SYMBOLS[key]}" fill="none" '
            f'stroke="{tint}" stroke-width="1.55" stroke-linejoin="round" stroke-linecap="round"/>')


def overview_card(o):
    rows = [("star", "Stars earned", o["stars"]), ("commit", "Total commits", o["commits"]),
            ("pr", "Pull requests", o["pull_requests"]), ("issue", "Issues opened", o["issues"]),
            ("repo", "Repos contributed to", o["contributed"])]
    title = "Shahriar Hasan Jony"
    bits = [label(20, 32, title, 21, BLUE, 700)]
    for i, (key, caption, value) in enumerate(rows):
        y = 61 + 27 * i
        bits += [icon(key, 20, y), label(44, y, caption, 14), label(215, y, value, 15, MINT, 700, "end")]
    prs, merged = o["pull_requests"], o["merged"]
    percent = 100 * merged / prs if prs else 0
    rate = f"{percent:.0f}%" if prs else "—"
    if percent < 100 and rate == "100%":
        rate = ">99%"
    bits.extend(['<defs><linearGradient id="a" x1="0" x2="1" y1="1" y2="0">'
                 f'<stop stop-color="{LILAC}"/><stop offset=".55" stop-color="{BLUE}"/>'
                 f'<stop offset="1" stop-color="{MINT}"/></linearGradient></defs>',
                 f'<circle cx="302" cy="91" r="47" fill="none" stroke="{LINE}" stroke-width="6"/>',
                 f'<circle class="sweep" cx="302" cy="91" r="47" fill="none" stroke="url(#a)" '
                 f'stroke-width="6" pathLength="100" stroke-dasharray="{100.1 if percent == 100 else percent:.4f} 100" transform="rotate(-90 302 91)"/>',
                 label(302, 99, rate, 25, MINT, 700, "middle"),
                 label(302, 167, "PRs merged", 14, SOFT, 600, "middle")])
    summary = ". ".join(f"{caption}, {value}" for _, caption, value in rows)
    return card(384, 194, title, f"Public GitHub activity. {summary}. {merged} of {prs} pull requests merged.", bits)


def day_string(d):
    return f"{d.day} {d:%b %Y}"


def interval(length, end):
    if not length:
        return "—"
    start = end - (length - 1) * DAY
    if length == 1:
        return day_string(end)
    if start.month == end.month and start.year == end.year:
        return f"{start.day}–{day_string(end)}"
    return f"{start.day} {start:%b} – {end.day} {end:%b}"


def contribution_card(days):
    (current, last), (best, peak) = streaks(days)
    total = sum(days.values())
    since = min(days)
    body = [f'<path d="M128 29V165M256 29V165" stroke="{LINE}" stroke-width="1.4"/>',
            f'<circle cx="192" cy="75" r="39" fill="none" stroke="{BLUE}" stroke-width="4"/>',
            '<rect x="179" y="22" width="26" height="20" fill="#191c2b"/>',
            '<g transform="translate(181 18)"><path class="flame" fill="#5de4d1" '
            'd="M12 0C15 8 7 8 9 15Q4 13 5 8C-4 19 5 27 12 26C23 26 27 10 12 0Z"/>'
            '<path fill="#191c2b" d="M13 13C14 17 7 18 9 22C12 28 20 20 13 13Z"/></g>']
    values = [(64, total, "Contributions", f"Since {since:%b %Y}"),
              (192, current, "Current streak", interval(current, last)),
              (320, best, "Longest streak", interval(best, peak))]
    for x, value, title, dates in values:
        body += [label(x, 85, f"{value:,}", 30 if value < 10000 else 23,
                       LILAC if x == 192 else BLUE, 700, "middle"),
                 label(x, 139, title, 13.5, MINT if x == 192 else TEXT, 600, "middle"),
                 label(x, 163, dates, 12, SOFT, 500, "middle")]
    summary = (f"{total} lifetime public contributions since {day_string(since)}. "
               f"Current streak of {current} days. Longest streak of {best} days.")
    return card(384, 194, "Public contribution streaks", summary, body)


def language_card(languages):
    total = sum(languages.values())
    ranked = sorted(languages.items(), key=lambda pair: (-pair[1], pair[0]))
    if len(ranked) > 8:
        ranked = ranked[:7] + [("Other", sum(v for _, v in ranked[7:]))]
    parts = [label(22, 32, "Most used languages", 20, BLUE, 700),
             label(472, 31, "Public code by size", 13, SOFT, 500, "end"),
             '<defs><clipPath id="bar"><rect x="22" y="49" width="450" height="10" rx="5"/></clipPath></defs>']
    position, summary = 22, []
    for i, (name, size) in enumerate(ranked):
        fill = PALETTE.get(name, list(PALETTE.values())[i])
        w = 450 * size / total
        percent = f"{100 * size / total:.2f}%"
        summary.append(f"{name} {percent}")
        parts.append(f'<rect x="{position:.4f}" y="49" width="{w:.4f}" height="10" fill="{fill}" clip-path="url(#bar)"/>')
        x, y = 27 + (i // 4) * 241, 86 + (i % 4) * 25
        parts += [f'<circle cx="{x}" cy="{y-5}" r="5" fill="{fill}"/>',
                  label(x+13, y, name, 14.5, TEXT, 550),
                  label(x+204, y, percent, 14.5, MINT, 600, "end")]
        position += w
    if not ranked:
        parts.append(label(22, 99, "No languages detected in public projects yet."))
    return card(494, 184, "Most used languages", ", ".join(summary), parts)


def monthly_card(rolling, o, narrow=False):
    start, end = min(rolling), max(rolling)
    monthly = Counter()
    for d, count in sorted(rolling.items()):
        monthly[d.replace(day=1)] += count
    peak_date = max(monthly, key=monthly.get)
    top = monthly[peak_date]
    denom = 10 ** max(0, len(str(top)) - 2)
    roof = max(4, math.ceil(top / (4 * denom)) * 4 * denom)
    total = sum(rolling.values())
    width, height = (384, 380) if narrow else (774, 218)
    joined = date.fromisoformat(o["joined"])
    parts = [label(22, 34, f"@{OWNER}", 21, BLUE, 700)]
    rows = [("pulse", f"{total:,} public contributions last year"),
            ("repo", f"{o['repos']:,} public repositories"),
            ("clock", f"Joined {joined:%B %Y}"),
            ("people", f"{o['followers']:,} followers")]
    for i, (key, caption) in enumerate(rows):
        y = 71 + i * 34 if not narrow else 65 + i * 27
        parts += [icon(key, 22, y), label(48, y, caption, 15, TEXT, 500)]
    if narrow:
        parts.append(f'<path d="M22 169H362" stroke="{LINE}"/>')
    else:
        parts.append(f'<path d="M297 24V194" stroke="{LINE}"/>')
    left, right, bottom = (29, 338, 337) if narrow else (329, 725, 172)
    top_y = bottom - 104
    parts += [label(left-4, top_y-32, "Monthly contributions", 15, MINT, 650),
              label(width-21, top_y-32, f"{start:%d %b %Y} – {end:%d %b %Y}",
                    11.5 if narrow else 12.5, SOFT, 500, "end"),
              '<defs><linearGradient id="area" x2="0" y2="1">'
              '<stop stop-color="#ca9cff" stop-opacity=".96"/><stop offset="1" stop-color="#9267fd" stop-opacity=".35"/>'
              '</linearGradient></defs>']
    for i in range(5):
        y = bottom - i * 26
        parts += [f'<path d="M{left} {y}H{right}" stroke="{LINE}"/>',
                  label(right+9, y+4, f"{roof*i//4}", 11, SOFT)]
    step = (right - left) / max(len(monthly)-1, 1)
    coords = [(left+i*step, bottom - count * 104 / roof) for i, count in enumerate(monthly.values())]
    # Horizontal tangents at the observed months prevent overshoot below zero.
    path = f"M{coords[0][0]} {coords[0][1]:.2f}"
    for (x0, y0), (x, y) in zip(coords, coords[1:]):
        path += f"C{x0+.42*step:.2f} {y0:.2f} {x-.42*step:.2f} {y:.2f} {x:.2f} {y:.2f}"
    parts += [f'<path d="{path}V{bottom}H{left}Z" fill="url(#area)"/>',
              f'<path d="{path}" fill="none" stroke="{LILAC}" stroke-width="2.4"/>']
    for i, (month, (x, y)) in enumerate(zip(monthly, coords)):
        if i % 2 == 0:
            parts.append(label(round(x, 1), bottom+24, month.strftime("%b"), 12, SOFT, 500, "middle"))
        if month == peak_date:
            parts += [f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3.5" fill="{MINT}"/>',
                      label(round(x, 1), round(y-10, 1), f"{month:%b} · {top}", 12, TEXT, 700,
                            "start" if i == 0 else "end" if i >= len(monthly)-1 else "middle")]
    desc = ". ".join(t for _, t in rows) + ". " + ", ".join(f"{m:%b %Y} {v}" for m,v in monthly.items())
    return card(width, height, "Monthly public contributions", desc, parts)


def pacman_card(rolling):
    """Animate a Pac-Man-style chase across the verified public calendar."""
    start, end = min(rolling), max(rolling)
    first_sunday = start - timedelta(days=(start.weekday() + 1) % 7)
    weeks = (end - first_sunday).days // 7 + 1
    step, size = 12, 10
    left = (774 - weeks * step) / 2 + 6
    top = 58
    width = 774
    total = sum(rolling.values())
    colors = ["#293347", "#2b8a70", "#31b98a", "#60d4a8", "#a0f0c0"]
    cells = []
    for day, count in sorted(rolling.items()):
        col = (day - first_sunday).days // 7
        row = (day.weekday() + 1) % 7
        level = 0 if count == 0 else 1 if count == 1 else 2 if count < 4 else 3 if count < 8 else 4
        x, y = left + col * step, top + row * step
        cells.append(f'<rect x="{x:.1f}" y="{y}" width="{size}" height="{size}" rx="2" fill="{colors[level]}"/>')

    months = []
    seen = set()
    for day in sorted(rolling):
        key = (day.year, day.month)
        if key in seen:
            continue
        seen.add(key)
        col = (day - first_sunday).days // 7
        x = left + col * step
        if x < 750:
            months.append(label(f"{x:.1f}", 48, day.strftime("%b"), 10, SOFT))

    centers = []
    for row in range(7):
        columns = range(weeks) if row % 2 == 0 else range(weeks - 1, -1, -1)
        for col in columns:
            centers.append((left + col * step + size / 2, top + row * step + size / 2))
    path = f"M{centers[0][0]:.1f} {centers[0][1]:.1f}" + "".join(
        f"L{x:.1f} {y:.1f}" for x, y in centers[1:])
    pacman = f'''<g aria-hidden="true">
  <path fill="#ffdc62" d="M0 0 L8 -5 A9 9 0 1 0 8 5 Z">
    <animate attributeName="d" values="M0 0 L8 -5 A9 9 0 1 0 8 5 Z;M0 0 L8 -1 A9 9 0 1 0 8 1 Z;M0 0 L8 -5 A9 9 0 1 0 8 5 Z" dur=".32s" repeatCount="indefinite"/>
  </path>
  <animateMotion path="{path}" dur="28s" rotate="auto" repeatCount="indefinite"/>
</g>'''
    ghost = f'''<g aria-hidden="true">
  <path d="M-7 5V-1A7 7 0 0 1 7 -1V5L4 3 2 5 0 3 -2 5 -4 3Z" fill="#ff83b3" stroke="#ffbad3" stroke-width=".8"/>
  <ellipse cx="-2.5" cy="-1" rx="2" ry="2.5" fill="#fff"/><ellipse cx="2.5" cy="-1" rx="2" ry="2.5" fill="#fff"/>
  <circle cx="-1.7" cy="-.7" r=".9" fill="#273047"/><circle cx="3.3" cy="-.7" r=".9" fill="#273047"/>
  <animateMotion path="{path}" begin="1.5s" dur="28s" rotate="auto" repeatCount="indefinite"/>
</g>'''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="165" viewBox="0 0 774 165" role="img" aria-labelledby="title desc">
<title id="title">Pac-Man contribution arcade</title>
<desc id="desc">Pac-Man and a ghost move across Jony's public GitHub contribution calendar from {start} to {end}, totaling {total} contributions. Regenerated daily.</desc>
<rect x=".5" y=".5" width="773" height="164" rx="11" fill="#191c2b" stroke="#333c54"/>
{label(22, 27, 'PAC-MAN CONTRIBUTIONS', 16, BLUE, 700)}
{label(752, 27, f'{total} public · {end:%d %b %Y}', 12, SOFT, 500, 'end')}
{''.join(months)}
{''.join(cells)}
{pacman}{ghost}
{label(22, 155, 'A year of public work', 11, SOFT)}
{label(752, 155, '●  1    ●  2–3    ●  4–7    ●  8+', 11, MINT, 500, 'end')}
</svg>'''


def build(rolling, lifetime, overview, languages, folder):
    cards = {
        "activity.svg": contribution_card(lifetime),
        "overview.svg": overview_card(overview),
        "languages.svg": language_card(languages),
        "monthly.svg": monthly_card(rolling, overview),
        "monthly-mobile.svg": monthly_card(rolling, overview, narrow=True),
        "pacman.svg": pacman_card(rolling),
    }
    for name, content in cards.items():
        (folder / name).write_text(content, encoding="utf-8")


if __name__ == "__main__":
    build(*fetch(), Path(__file__).resolve().parents[1] / "assets")

