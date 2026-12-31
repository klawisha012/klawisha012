#!/usr/bin/env python3
"""Generate dual-theme terminal SVG cards for klawisha012 GitHub profile."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

FONT_FAMILY = (
    "ui-monospace, 'Cascadia Code', 'JetBrains Mono', 'SFMono-Regular', "
    "Menlo, Consolas, 'Liberation Mono', monospace"
)

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
OTHER_COLOR = "#8b949e"
FALLBACK_LANG_COLOR = "#58a6ff"

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0d1117",
        "window": "#161b22",
        "titlebar": "#1c2128",
        "border": "#30363d",
        "divider": "#21262d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "dim": "#6e7681",
        "green": "#3fb950",
        "cyan": "#58a6ff",
        "amber": "#d29922",
        "purple": "#bc8cff",
        "bar_track": "#21262d",
    },
    "light": {
        "bg": "#ffffff",
        "window": "#f6f8fa",
        "titlebar": "#eaeef2",
        "border": "#d0d7de",
        "divider": "#d8dee4",
        "text": "#1f2328",
        "muted": "#57606a",
        "dim": "#6e7781",
        "green": "#1a7f37",
        "cyan": "#0969da",
        "amber": "#9a6700",
        "purple": "#8250df",
        "bar_track": "#e1e4e8",
    },
}

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


@dataclass(frozen=True)
class LanguageStat:
    name: str
    color: str
    bytes_size: int
    percentage: float


@dataclass(frozen=True)
class ProfileStats:
    username: str
    total_contributions: int
    commits: int
    issues: int
    prs: int
    public_repos: int
    total_stars: int
    languages: list[LanguageStat]
    updated_date: str


def _esc(value: str) -> str:
    return escape(value, {'"': "&quot;"})


def _valid_hex(color: str | None) -> str:
    if color and HEX_COLOR_RE.match(color):
        return color
    return FALLBACK_LANG_COLOR


def aggregate_languages(
    lang_bytes: dict[str, tuple[int, str]],
    top_n: int = 5,
) -> list[LanguageStat]:
    """Aggregate language byte sizes into sorted top-N entries with optional Other bucket."""
    filtered = [
        (name, size, _valid_hex(color))
        for name, (size, color) in lang_bytes.items()
        if size > 0
    ]
    if not filtered:
        return []

    filtered.sort(key=lambda item: (-item[1], item[0].lower()))
    total_bytes = sum(item[1] for item in filtered)

    if len(filtered) <= top_n or top_n <= 1:
        selected = filtered[:top_n] if top_n > 0 else []
        return [
            LanguageStat(
                name=name,
                color=color,
                bytes_size=size,
                percentage=(100.0 * size / total_bytes),
            )
            for name, size, color in selected
        ]

    head = filtered[: top_n - 1]
    tail = filtered[top_n - 1 :]
    other_bytes = sum(item[1] for item in tail)

    result = [
        LanguageStat(
            name=name,
            color=color,
            bytes_size=size,
            percentage=(100.0 * size / total_bytes),
        )
        for name, size, color in head
    ]
    if other_bytes > 0:
        result.append(
            LanguageStat(
                name="Other",
                color=OTHER_COLOR,
                bytes_size=other_bytes,
                percentage=(100.0 * other_bytes / total_bytes),
            )
        )
    return result


def fetch_github_stats(username: str, token: str) -> ProfileStats:
    """Fetch public profile telemetry and language breakdown from GitHub GraphQL API."""
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": username}}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "klawisha012-profile-generator",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub GraphQL network error: {exc.reason}") from exc

    if data.get("errors"):
        messages = "; ".join(
            err.get("message", "unknown error") for err in data["errors"]
        )
        raise RuntimeError(f"GitHub GraphQL errors: {messages}")

    user = (data.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user not found: {username}")

    contrib = user["contributionsCollection"]
    repos = user["repositories"]
    nodes = repos.get("nodes") or []

    total_stars = sum(int(node.get("stargazerCount") or 0) for node in nodes)
    lang_totals: dict[str, tuple[int, str]] = {}
    for node in nodes:
        edges = ((node.get("languages") or {}).get("edges")) or []
        for edge in edges:
            size = int(edge.get("size") or 0)
            lang_node = edge.get("node") or {}
            name = lang_node.get("name")
            if not name or size <= 0:
                continue
            color = _valid_hex(lang_node.get("color"))
            prev_size, prev_color = lang_totals.get(name, (0, color))
            lang_totals[name] = (prev_size + size, prev_color)

    return ProfileStats(
        username=username,
        total_contributions=int(
            (contrib.get("contributionCalendar") or {}).get("totalContributions") or 0
        ),
        commits=int(contrib.get("totalCommitContributions") or 0),
        issues=int(contrib.get("totalIssueContributions") or 0),
        prs=int(contrib.get("totalPullRequestContributions") or 0),
        public_repos=int(repos.get("totalCount") or 0),
        total_stars=total_stars,
        languages=aggregate_languages(lang_totals, top_n=5),
        updated_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    )


def _window_chrome(
    width: int,
    height: int,
    theme: dict[str, str],
    title: str,
    right_tag: str,
    clip_id: str,
) -> str:
    center_x = width // 2
    right_x = width - 20
    return f"""  <defs>
    <clipPath id="{clip_id}">
      <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10" ry="10"/>
    </clipPath>
  </defs>
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10" ry="10" fill="{theme['window']}" stroke="{theme['border']}" stroke-width="1"/>
  <g clip-path="url(#{clip_id})">
    <rect x="1" y="1" width="{width - 2}" height="34" fill="{theme['titlebar']}"/>
  </g>
  <line x1="1" y1="35" x2="{width - 1}" y2="35" stroke="{theme['border']}" stroke-width="1"/>
  <circle cx="20" cy="18" r="5.5" fill="#ff5f56"/>
  <circle cx="38" cy="18" r="5.5" fill="#ffbd2e"/>
  <circle cx="56" cy="18" r="5.5" fill="#27c93f"/>
  <text x="{center_x}" y="22" text-anchor="middle" class="mono title">{_esc(title)}</text>
  <text x="{right_x}" y="22" text-anchor="end" class="mono dim">{_esc(right_tag)}</text>"""


def render_hero_svg(theme_name: str) -> str:
    """Render the 840x270 terminal fastfetch hero SVG."""
    if theme_name not in THEMES:
        raise ValueError(f"Unknown theme: {theme_name}")
    t = THEMES[theme_name]

    rows = [
        ("user", "Kirill (zwarder)", t["text"]),
        ("focus", "Backend · Systems Programming · Cloud-Native", t["text"]),
        ("working", "Containerization · CI/CD · AI Agent Tooling", t["text"]),
        ("learning", "Rust · Advanced Kubernetes Orchestration", t["text"]),
        ("ask me", "Automation · Linux · Scalable Systems", t["text"]),
        ("contact", "t.me/zwarder", t["green"]),
    ]

    row_lines = []
    for idx, (key, val, val_color) in enumerate(rows):
        y = 108 + idx * 24
        row_lines.append(
            f'  <text x="264" y="{y}" class="mono key">{_esc(key)}</text>\n'
            f'  <text x="368" y="{y}" class="mono val" fill="{val_color}">{_esc(val)}</text>'
        )
    rows_svg = "\n".join(row_lines)

    chrome = _window_chrome(
        width=840,
        height=270,
        theme=t,
        title="kirill@zwarder — zsh",
        right_tag="~/profile",
        clip_id=f"hero-clip-{theme_name}",
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="270" viewBox="0 0 840 270" role="img" aria-label="Kirill (zwarder) terminal profile">
  <style>
    .mono {{ font-family: {FONT_FAMILY}; }}
    .title {{ font-size: 12px; fill: {t['muted']}; }}
    .dim {{ font-size: 11px; fill: {t['dim']}; }}
    .micro {{ font-size: 11px; fill: {t['muted']}; }}
    .cmd {{ font-size: 13px; }}
    .key {{ font-size: 13px; font-weight: 700; fill: {t['cyan']}; }}
    .val {{ font-size: 13px; }}
    .prompt {{ font-size: 12px; }}
    .status {{ font-size: 11px; fill: {t['muted']}; }}
    .blink {{ animation: blink 1.1s step-end infinite; }}
    .pulse {{ animation: pulse 2.4s ease-in-out infinite; }}
    @keyframes blink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    @keyframes pulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.35; }}
    }}
  </style>
{chrome}
  <rect x="28" y="54" width="188" height="152" rx="8" ry="8" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>
  <path d="M56 84 L82 104 L56 124" fill="none" stroke="{t['green']}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
  <rect x="94" y="118" width="28" height="6" rx="2" fill="{t['cyan']}" class="blink"/>
  <line x1="44" y1="142" x2="200" y2="142" stroke="{t['divider']}" stroke-width="1"/>
  <text x="44" y="160" class="mono micro">host: github.com</text>
  <text x="44" y="176" class="mono micro">shell: zsh</text>
  <text x="44" y="192" class="mono micro">stack: go · rust · py</text>
  <circle cx="36" cy="224" r="4" fill="{t['green']}" class="pulse"/>
  <text x="48" y="228" class="mono status">online · klawisha012</text>
  <line x1="240" y1="54" x2="240" y2="248" stroke="{t['divider']}" stroke-width="1"/>
  <text x="264" y="72" class="mono cmd"><tspan fill="{t['green']}" font-weight="700">zwarder@github</tspan><tspan fill="{t['muted']}">:</tspan><tspan fill="{t['cyan']}">~</tspan><tspan fill="{t['muted']}">$ </tspan><tspan fill="{t['text']}">fastfetch --profile</tspan></text>
  <line x1="264" y1="84" x2="812" y2="84" stroke="{t['divider']}" stroke-width="1" stroke-dasharray="4 4"/>
{rows_svg}
  <text x="264" y="252" class="mono prompt"><tspan fill="{t['green']}" font-weight="700">zwarder@github</tspan><tspan fill="{t['muted']}">:</tspan><tspan fill="{t['cyan']}">~</tspan><tspan fill="{t['muted']}">$ </tspan></text>
  <rect x="394" y="240" width="7" height="14" rx="1" fill="{t['green']}" class="blink"/>
</svg>
"""


def render_stats_svg(stats: ProfileStats, theme_name: str) -> str:
    """Render the 840x240 live GitHub telemetry and top languages SVG."""
    if theme_name not in THEMES:
        raise ValueError(f"Unknown theme: {theme_name}")
    t = THEMES[theme_name]

    chrome = _window_chrome(
        width=840,
        height=240,
        theme=t,
        title=f"gh stats --live — {stats.username}",
        right_tag=f"updated {stats.updated_date}",
        clip_id=f"stats-clip-{theme_name}",
    )

    metrics = [
        ("Contributions (1y)", f"{stats.total_contributions:,}", t["green"]),
        ("Commits", f"{stats.commits:,}", t["text"]),
        ("Issues", f"{stats.issues:,}", t["text"]),
        ("Pull Requests", f"{stats.prs:,}", t["text"]),
        ("Public Repos", f"{stats.public_repos:,}", t["cyan"]),
        ("Total Stars", f"{stats.total_stars:,}", t["amber"]),
    ]

    metric_lines = []
    for idx, (label, value, color) in enumerate(metrics):
        y = 94 + idx * 24
        metric_lines.append(
            f'  <text x="28" y="{y}" class="mono label">{_esc(label)}</text>\n'
            f'  <text x="372" y="{y}" text-anchor="end" class="mono metric" fill="{color}">{_esc(value)}</text>'
        )
    metrics_svg = "\n".join(metric_lines)

    bar_clip_id = f"lang-bar-clip-{theme_name}"
    lang_block_parts: list[str] = []
    if not stats.languages:
        lang_block_parts.append(
            f'  <rect x="428" y="80" width="384" height="10" rx="5" fill="{t["bar_track"]}"/>'
        )
        lang_block_parts.append(
            f'  <text x="428" y="126" class="mono label">No public language data yet</text>'
        )
    else:
        bar_width = 384.0
        segments: list[str] = []
        cursor_x = 428.0
        for idx, lang in enumerate(stats.languages):
            if idx == len(stats.languages) - 1:
                seg_w = max(0.0, (428.0 + bar_width) - cursor_x)
            else:
                seg_w = round(bar_width * lang.percentage / 100.0, 2)
            if seg_w > 0:
                segments.append(
                    f'    <rect x="{cursor_x:.2f}" y="80" width="{seg_w:.2f}" height="10" fill="{_valid_hex(lang.color)}"/>'
                )
                cursor_x += seg_w

        lang_block_parts.append(
            f'  <defs><clipPath id="{bar_clip_id}"><rect x="428" y="80" width="384" height="10" rx="5" ry="5"/></clipPath></defs>\n'
            f'  <rect x="428" y="80" width="384" height="10" rx="5" fill="{t["bar_track"]}"/>\n'
            f'  <g clip-path="url(#{bar_clip_id})">\n'
            + "\n".join(segments)
            + "\n  </g>"
        )

        for idx, lang in enumerate(stats.languages[:5]):
            y = 114 + idx * 24
            fill_w = max(2, round(176 * lang.percentage / 100.0)) if lang.percentage > 0 else 0
            lang_color = _valid_hex(lang.color)
            lang_block_parts.append(
                f'  <circle cx="434" cy="{y - 4}" r="4" fill="{lang_color}"/>\n'
                f'  <text x="446" y="{y}" class="mono lang">{_esc(lang.name)}</text>\n'
                f'  <rect x="564" y="{y - 7}" width="176" height="6" rx="3" fill="{t["bar_track"]}"/>\n'
                f'  <rect x="564" y="{y - 7}" width="{fill_w}" height="6" rx="3" fill="{lang_color}"/>\n'
                f'  <text x="812" y="{y}" text-anchor="end" class="mono pct">{lang.percentage:.1f}%</text>'
            )

    lang_svg = "\n".join(lang_block_parts)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="240" viewBox="0 0 840 240" role="img" aria-label="GitHub live stats for {_esc(stats.username)}">
  <style>
    .mono {{ font-family: {FONT_FAMILY}; }}
    .title {{ font-size: 12px; fill: {t['muted']}; }}
    .dim {{ font-size: 11px; fill: {t['dim']}; }}
    .section {{ font-size: 12px; fill: {t['muted']}; }}
    .label {{ font-size: 13px; fill: {t['muted']}; }}
    .metric {{ font-size: 13px; font-weight: 700; }}
    .lang {{ font-size: 13px; fill: {t['text']}; }}
    .pct {{ font-size: 12px; fill: {t['muted']}; }}
  </style>
{chrome}
  <text x="28" y="66" class="mono section">&gt; telemetry (last 12m)</text>
{metrics_svg}
  <line x1="400" y1="54" x2="400" y2="218" stroke="{t['divider']}" stroke-width="1"/>
  <text x="428" y="66" class="mono section">&gt; top languages (public repos)</text>
{lang_svg}
</svg>
"""


def sample_stats(username: str = "klawisha012") -> ProfileStats:
    """Deterministic offline sample stats for local preview and testing."""
    return ProfileStats(
        username=username,
        total_contributions=824,
        commits=646,
        issues=157,
        prs=13,
        public_repos=8,
        total_stars=6,
        languages=aggregate_languages(
            {
                "Rust": (4729236, "#dea584"),
                "Go": (899206, "#00ADD8"),
                "TypeScript": (887120, "#3178c6"),
                "Python": (849499, "#3572A5"),
                "JavaScript": (192339, "#f1e05a"),
                "CSS": (158261, "#563d7c"),
                "C++": (54548, "#f34b7d"),
                "Shell": (32442, "#89e051"),
            },
            top_n=5,
        ),
        updated_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    )


def generate_all(stats: ProfileStats, output_dir: Path) -> list[Path]:
    """Write hero and stats SVGs for both dark and light themes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "hero-dark.svg": render_hero_svg("dark"),
        "hero-light.svg": render_hero_svg("light"),
        "stats-dark.svg": render_stats_svg(stats, "dark"),
        "stats-light.svg": render_stats_svg(stats, "light"),
    }
    written: list[Path] = []
    for filename, content in files.items():
        path = output_dir / filename
        path.write_text(content, encoding="utf-8")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate terminal SVG profile cards."
    )
    parser.add_argument(
        "--username",
        default=os.environ.get("GITHUB_USER", "klawisha012"),
        help="GitHub username (default: GITHUB_USER env or klawisha012)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("dist"),
        help="Directory for generated SVG files (default: dist)",
    )
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Use offline sample metrics instead of calling GitHub GraphQL API",
    )
    args = parser.parse_args(argv)

    if args.sample:
        stats = sample_stats(args.username)
    else:
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if not token:
            print(
                "Error: GITHUB_TOKEN environment variable is required (or pass --sample).",
                file=sys.stderr,
            )
            return 1
        stats = fetch_github_stats(args.username, token)

    written = generate_all(stats, args.output_dir)
    for path in written:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
