"""Build-time hook: emits `latest.json` at the site root.

A small feed of the most recent write-ups (title, URL, date, platform), served
at <site_url>/latest.json and merged with the other sites' feeds by the
"Latest" band on the main landing page (skyejen.github.io). Same contract as
the cybersecurity site's feed. This file is shared as-is by generalist-tech,
python and devops; only the settings block below differs per repo.

A write-up is any page wired into the nav (other than an index.md) that has a
date. Pages without a date are left out, so a draft never shows up by accident.

Date, first match wins:
  - front matter `date: YYYY-MM-DD`
  - a `**Date:**` meta line, either `dd/mm/yyyy` or `Month YYYY`
    (month-only dates are emitted as `YYYY-MM` and shown as e.g. "Jul 2026")

Platform label, first match wins:
  - front matter `platform: Some Label`
  - the nav group that directly contains the page (e.g. "AI & Agents"),
    skipping groups that only number things (e.g. "Day 12")
  - "Portfolio"

NOTE: hook changes need a `mkdocs serve` RESTART to take effect. Fresh builds
(including CI deploys) always pick them up.
"""
import html
import json
import re
from datetime import date
from pathlib import Path

# ---- per-repo settings -----------------------------------------------------
_LIMIT = 10
_EXCLUDE = ()  # doc path prefixes to leave out of the feed
# nav groups too generic to use as a label (the next group up is used instead)
_SKIP_GROUP = re.compile(r"^Day \d+$")
# ----------------------------------------------------------------------------

_ICON = re.compile(r":[\w-]+:")
_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
_FM_DATE = re.compile(r"^date:\s*['\"]?(\d{4})-(\d{2})-(\d{2})", re.M)
_FM_PLATFORM = re.compile(r"^platform:\s*['\"]?(.+?)['\"]?\s*$", re.M)
_META_DMY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_META_MY = re.compile(r"\b([A-Z][a-z]+)\s+(\d{4})\b")
_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], 1)}
_FALLBACK_PLATFORM = "Portfolio"


def _front(text: str) -> str:
    m = _FRONT.match(text)
    return m.group(1) if m else ""


def _title(text: str):
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return _ICON.sub("", s[2:]).strip()
    return None


def _date(text: str):
    """ISO date string (YYYY-MM-DD, or YYYY-MM for month-only), or None."""
    found = _FM_DATE.search(_front(text))
    if found:
        try:
            return date(*(int(x) for x in found.groups())).isoformat()
        except ValueError:
            return None
    for line in text.splitlines():
        if "**Date:**" not in line:
            continue
        value = line.split("**Date:**", 1)[1]
        dmy = _META_DMY.findall(value)
        if dmy:
            d, m, y = dmy[-1]  # ranges like 21-23/06/2026 -> end date
            try:
                return date(int(y), int(m), int(d)).isoformat()
            except ValueError:
                return None
        my = _META_MY.findall(value)
        if my:
            month, y = my[-1]
            if month.lower() in _MONTHS:
                return f"{y}-{_MONTHS[month.lower()]:02d}"
        return None
    return None


def _nav_groups(nav) -> dict:
    """Map each .md path in the nav to the list of group names above it."""
    out = {}

    def walk(items, groups):
        for item in items or []:
            if isinstance(item, str):
                out[item] = groups
            elif isinstance(item, dict):
                for key, val in item.items():
                    if isinstance(val, list):
                        walk(val, groups + [key])
                    elif isinstance(val, str):
                        out[val] = groups

    walk(nav, [])
    return out


def _platform(text: str, groups) -> str:
    found = _FM_PLATFORM.search(_front(text))
    if found:
        return found.group(1).strip()
    for g in reversed(groups):
        if not _SKIP_GROUP.match(g):
            return html.unescape(g)
    return _FALLBACK_PLATFORM


def on_post_build(config):
    docs = Path(config["docs_dir"])
    site_url = str(config.get("site_url", "")).rstrip("/")
    nav = _nav_groups(config.get("nav") or [])
    items = []
    for rel_path, groups in nav.items():
        if not rel_path.endswith(".md") or rel_path.endswith("index.md"):
            continue
        if rel_path.startswith(_EXCLUDE):
            continue
        p = docs / rel_path
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        d, title = _date(text), _title(text)
        if not d or not title:
            continue
        items.append({
            "title": title,
            "url": f"{site_url}/{Path(rel_path).with_suffix('').as_posix()}/",
            "date": d,
            "platform": _platform(text, groups),
        })
    # Newest first. A month-only date (YYYY-MM) ranks below that month's dated days.
    items.sort(key=lambda x: x["date"], reverse=True)
    payload = {"generated": date.today().isoformat(), "items": items[:_LIMIT]}
    out = Path(config["site_dir"]) / "latest.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
