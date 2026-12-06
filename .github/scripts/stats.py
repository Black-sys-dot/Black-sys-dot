"""Generate GitHub stats + top-languages SVG cards for the profile README.

Runs in GitHub Actions with GITHUB_TOKEN; no third-party services needed.
Usage: python stats.py <username> <out_dir>
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from html import escape

USER, OUT = sys.argv[1], sys.argv[2]
TOKEN = os.environ["GITHUB_TOKEN"]

BG, BORDER, TITLE, TEXT, ACCENT, MUTED = "#1a1b27", "#2a2e45", "#70a5fd", "#c0caf5", "#bf91f3", "#565f89"
LANG_COLORS = {
    "Python": "#3572A5", "Jupyter Notebook": "#DA5B0B", "C++": "#f34b7d", "Java": "#b07219",
    "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "C#": "#178600", "Lua": "#000080",
    "HTML": "#e34c26", "CSS": "#663399", "GDScript": "#355570", "Shell": "#89e051",
    "C": "#555555", "Go": "#00ADD8", "Rust": "#dea584",
}


def gql(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        body = json.load(r)
    if "errors" in body:
        raise SystemExit(body["errors"])
    return body["data"]


user = gql(
    """query($login: String!) {
      user(login: $login) {
        createdAt
        pullRequests { totalCount }
        merged: pullRequests(states: MERGED) { totalCount }
        issues { totalCount }
        repositoriesContributedTo(contributionTypes: [COMMIT, PULL_REQUEST, ISSUE]) { totalCount }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
          totalCount
          nodes {
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges { size node { name } }
            }
          }
        }
      }
    }""",
    login=USER,
)["user"]

# Commits + total contributions across every year since the account was created.
start_year = int(user["createdAt"][:4])
now = datetime.now(timezone.utc)
commits = contributions = 0
for year in range(start_year, now.year + 1):
    c = gql(
        """query($login: String!, $from: DateTime!, $to: DateTime!) {
          user(login: $login) {
            contributionsCollection(from: $from, to: $to) {
              totalCommitContributions
              restrictedContributionsCount
              contributionCalendar { totalContributions }
            }
          }
        }""",
        login=USER,
        **{"from": f"{year}-01-01T00:00:00Z", "to": min(now, datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc)).isoformat()},
    )["user"]["contributionsCollection"]
    commits += c["totalCommitContributions"]
    contributions += c["contributionCalendar"]["totalContributions"]

repos = user["repositories"]["nodes"]
stars = sum(r["stargazerCount"] for r in repos)
prs, merged = user["pullRequests"]["totalCount"], user["merged"]["totalCount"]

stats = [
    ("Total contributions", contributions),
    ("Commits", commits),
    ("Pull requests", prs),
    ("PRs merged", merged),
    ("Repos contributed to", user["repositoriesContributedTo"]["totalCount"]),
    ("Own projects", user["repositories"]["totalCount"]),
    ("Stars earned", stars),
]

STYLE = f"""<style>
  .t {{ font: 600 18px 'Segoe UI', Ubuntu, sans-serif; fill: {TITLE}; }}
  .l {{ font: 400 14px 'Segoe UI', Ubuntu, sans-serif; fill: {TEXT}; }}
  .v {{ font: 700 14px 'Segoe UI', Ubuntu, sans-serif; fill: {ACCENT}; }}
  .s {{ font: 400 11px 'Segoe UI', Ubuntu, sans-serif; fill: {MUTED}; }}
  .row {{ opacity: 0; animation: in .5s ease-out forwards; }}
  .bar {{ transform-origin: left; transform: scaleX(0); animation: grow .8s ease-out forwards; }}
  @keyframes in {{ from {{ opacity: 0; transform: translateX(-8px); }} to {{ opacity: 1; transform: none; }} }}
  @keyframes grow {{ to {{ transform: scaleX(1); }} }}
</style>"""


def card(w, h, title, body):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
{STYLE}
<rect x="0.5" y="0.5" rx="6" width="{w-1}" height="{h-1}" fill="{BG}" stroke="{BORDER}"/>
<text x="25" y="35" class="t">{escape(title)}</text>
{body}
</svg>
"""


# Stats card
rows = []
for i, (label, value) in enumerate(stats):
    y = 70 + i * 26
    rows.append(
        f'<g class="row" style="animation-delay:{150 + i * 120}ms">'
        f'<text x="25" y="{y}" class="l">{escape(label)}</text>'
        f'<text x="370" y="{y}" class="v" text-anchor="end">{value:,}</text></g>'
    )
rows.append(f'<text x="25" y="{70 + len(stats) * 26}" class="s">updated {now:%d %b %Y}</text>')
stats_svg = card(395, 85 + len(stats) * 26, "📊 GitHub Stats", "\n".join(rows))

# Top languages card (own, non-fork repos)
sizes = {}
for r in repos:
    for e in r["languages"]["edges"]:
        sizes[e["node"]["name"]] = sizes.get(e["node"]["name"], 0) + e["size"]
top = sorted(sizes.items(), key=lambda kv: -kv[1])[:8]
total = sum(s for _, s in top) or 1
bar, x = [], 25.0
for name, size in top:
    w = 345 * size / total
    bar.append(f'<rect x="{x:.2f}" y="52" width="{w:.2f}" height="10" fill="{LANG_COLORS.get(name, "#8b8b8b")}"/>')
    x += w
legend = []
for i, (name, size) in enumerate(top):
    lx, ly = 25 + (i % 2) * 180, 102 + (i // 2) * 36
    legend.append(
        f'<g class="row" style="animation-delay:{300 + i * 100}ms">'
        f'<circle cx="{lx + 5}" cy="{ly - 5}" r="5" fill="{LANG_COLORS.get(name, "#8b8b8b")}"/>'
        f'<text x="{lx + 16}" y="{ly}" class="l">{escape(name)} <tspan class="s">{size / total:.1%}</tspan></text></g>'
    )
langs_body = (
    '<clipPath id="c"><rect x="25" y="52" width="345" height="10" rx="5"/></clipPath>'
    f'<g clip-path="url(#c)" class="bar">{"".join(bar)}</g>' + "\n".join(legend)
    + f'<text x="25" y="{70 + len(stats) * 26}" class="s">across {len(repos)} own repos · forks excluded</text>'
)
langs_svg = card(395, 85 + len(stats) * 26, "💻 Most Used Languages", langs_body)

os.makedirs(OUT, exist_ok=True)
for name, svg in (("stats.svg", stats_svg), ("languages.svg", langs_svg)):
    with open(os.path.join(OUT, name), "w") as f:
        f.write(svg)
print(dict(stats), top)
