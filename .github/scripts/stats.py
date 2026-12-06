"""Generate GitHub stats + top-languages SVG cards for the profile README.

Runs in GitHub Actions with GITHUB_TOKEN; no third-party services needed.
Usage: python stats.py <username> <out_dir>
"""
import base64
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

# Pull requests into other people's repos: the ones that matter most.
ext = gql(
    """query($merged: String!, $all: String!) {
      all: search(query: $all, type: ISSUE, first: 1) { issueCount }
      merged: search(query: $merged, type: ISSUE, first: 100) {
        issueCount
        nodes { ... on PullRequest {
          title mergedAt additions deletions
          repository { nameWithOwner stargazerCount owner { avatarUrl } }
        } }
      }
    }""",
    all=f"author:{USER} is:pr -user:{USER}",
    merged=f"author:{USER} is:pr is:merged -user:{USER}",
)
merged_prs = sorted(ext["merged"]["nodes"], key=lambda p: p["mergedAt"], reverse=True)

stats = [
    ("PRs merged upstream", len(merged_prs)),
    ("Projects contributed to", len({p["repository"]["nameWithOwner"] for p in merged_prs})),
    ("Lines merged upstream", sum(p["additions"] for p in merged_prs)),
    ("Total contributions", contributions),
    ("Commits", commits),
    ("Own projects", user["repositories"]["totalCount"]),
    ("Stars earned", stars),
]

STYLE = f"""<style>
  .t {{ font: 600 18px 'Segoe UI', Ubuntu, sans-serif; fill: {TITLE}; }}
  .l {{ font: 400 14px 'Segoe UI', Ubuntu, sans-serif; fill: {TEXT}; }}
  .v {{ font: 700 14px 'Segoe UI', Ubuntu, sans-serif; fill: {ACCENT}; }}
  .r {{ font: 600 14px 'Segoe UI', Ubuntu, sans-serif; fill: {TITLE}; }}
  .add {{ font: 600 12px 'Segoe UI', Ubuntu, sans-serif; fill: #9ece6a; }}
  .del {{ font: 600 12px 'Segoe UI', Ubuntu, sans-serif; fill: #f7768e; }}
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
        f'<text x="25" y="{y}" class="{"r" if "upstream" in label or "contributed" in label else "l"}">{escape(label)}</text>'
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



# Merged PRs card
def avatar(url):
    try:
        with urllib.request.urlopen(url + ("&" if "?" in url else "?") + "s=64") as r:
            return f"data:{r.headers.get_content_type()};base64,{base64.b64encode(r.read()).decode()}"
    except Exception:
        return ""


def clip(text, n):
    return text if len(text) <= n else text[: n - 1] + "…"


SHOW = 8
pr_rows = []
for i, p in enumerate(merged_prs[:SHOW]):
    y = 62 + i * 54
    repo = p["repository"]
    img = avatar(repo["owner"]["avatarUrl"])
    pr_rows.append(
        f'<g class="row" style="animation-delay:{150 + i * 110}ms">'
        f'<clipPath id="a{i}"><circle cx="41" cy="{y + 16}" r="16"/></clipPath>'
        + (f'<image href="{img}" x="25" y="{y}" width="32" height="32" clip-path="url(#a{i})"/>' if img else "")
        + f'<text x="70" y="{y + 13}" class="r">{escape(repo["nameWithOwner"])}'
        f'<tspan class="s" dx="8">★ {repo["stargazerCount"]:,}</tspan></text>'
        f'<text x="70" y="{y + 32}" class="l" style="font-size:13px">{escape(clip(p["title"], 72))}</text>'
        f'<text x="805" y="{y + 13}" text-anchor="end"><tspan class="add">+{p["additions"]:,}</tspan>'
        f'<tspan class="del" dx="6">−{p["deletions"]:,}</tspan></text>'
        f'<text x="805" y="{y + 32}" class="s" text-anchor="end">merged {datetime.fromisoformat(p["mergedAt"].replace("Z", "+00:00")):%d %b %Y}</text></g>'
    )
footer_y = 62 + min(len(merged_prs), SHOW) * 54 + 8
more = f" · +{len(merged_prs) - SHOW} more" if len(merged_prs) > SHOW else ""
pr_rows.append(f'<text x="25" y="{footer_y}" class="s">{len(merged_prs)} PRs merged into other people\'s projects{more} · updated {now:%d %b %Y}</text>')
prs_svg = card(830, footer_y + 22, "🔀 Merged Pull Requests", "\n".join(pr_rows))

os.makedirs(OUT, exist_ok=True)
for name, svg in (("stats.svg", stats_svg), ("languages.svg", langs_svg), ("merged-prs.svg", prs_svg)):
    with open(os.path.join(OUT, name), "w") as f:
        f.write(svg)
print(dict(stats), top)
