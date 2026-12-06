"""
Job Radar - watches X accounts (via RSS), websites and search feeds for
fresh-graduate jobs, co-op training and bootcamps, and sends new matches
to Telegram.

Usage:
    python radar.py            # check sources, send new matches to Telegram
    python radar.py --dry-run  # print matches only, don't send or save
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin

import requests
import yaml
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.yaml"
SEEN_FILE = BASE_DIR / "seen.json"
MAX_SEEN = 5000  # keep the seen-list from growing forever

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; JobRadar/1.0; personal job alerts)"
}


# ---------------------------------------------------------------- helpers
def load_config():
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_seen():
    if SEEN_FILE.exists():
        return json.loads(SEEN_FILE.read_text(encoding="utf-8"))
    return []


def save_seen(seen):
    SEEN_FILE.write_text(
        json.dumps(seen[-MAX_SEEN:], ensure_ascii=False, indent=0),
        encoding="utf-8",
    )


def item_id(item):
    """Stable ID for an item, so we never send the same thing twice."""
    key = item["link"] or item["title"]
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    """Lowercase and unify Arabic letter forms so keywords match more often."""
    text = text.lower()
    text = re.sub("[إأآا]", "ا", text)
    text = text.replace("ة", "ه").replace("ى", "ي")
    text = re.sub("[ً-ْ]", "", text)  # remove tashkeel
    return text


def keyword_in(keyword, text):
    """True if every word of the keyword appears in the text, so
    "تدريب تعاوني" also matches "التدريب التعاوني"."""
    return all(part in text for part in normalize(keyword).split())


def matches(text, include, exclude):
    t = normalize(text)
    if any(keyword_in(word, t) for word in exclude):
        return False
    return any(keyword_in(word, t) for word in include)


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r


# ---------------------------------------------------------------- sources
def read_rss(source):
    """RSS 2.0 or Atom feed -> list of items. Works for X accounts turned
    into RSS (rss.app, RSSHub, ...) and for Google News search feeds."""
    root = ET.fromstring(fetch(source["url"]).content)
    items = []

    # RSS 2.0
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        desc = (it.findtext("description") or "").strip()
        link = (it.findtext("link") or "").strip()
        items.append({"title": title, "text": f"{title} {strip_html(desc)}", "link": link})

    # Atom
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", default="", namespaces=ns)).strip()
        summary = entry.findtext("a:summary", default="", namespaces=ns) or entry.findtext(
            "a:content", default="", namespaces=ns
        )
        link_el = entry.find("a:link", ns)
        link = link_el.get("href", "") if link_el is not None else ""
        items.append({"title": title, "text": f"{title} {strip_html(summary)}", "link": link})

    return items


def read_page(source):
    """Web page -> list of links. Optionally limit to a CSS selector."""
    html = fetch(source["url"]).text
    soup = BeautifulSoup(html, "html.parser")
    selector = source.get("selector") or "a"
    items = []
    for el in soup.select(selector):
        a = el if el.name == "a" else el.find("a")
        text = " ".join(el.get_text(" ", strip=True).split())
        if not text:
            continue
        link = urljoin(source["url"], a["href"]) if a and a.get("href") else source["url"]
        items.append({"title": text[:200], "text": text, "link": link})
    return items


def strip_html(s):
    return BeautifulSoup(s or "", "html.parser").get_text(" ", strip=True)


READERS = {"rss": read_rss, "page": read_page}


# ---------------------------------------------------------------- telegram
def send_telegram(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("[telegram] TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set - printing instead:\n")
        print(message)
        return
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={
            "chat_id": chat_id,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
        },
        timeout=30,
    )
    if not r.ok:
        print(f"[telegram] failed: {r.status_code} {r.text}", file=sys.stderr)
    time.sleep(1)  # stay well under Telegram's rate limit


def html_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def format_item(source_name, item):
    return (
        f"🔔 <b>{html_escape(source_name)}</b>\n"
        f"{html_escape(item['title'])}\n"
        f"{html_escape(item['link'])}"
    )


# ---------------------------------------------------------------- main
def run(dry_run=False):
    cfg = load_config()
    include = cfg["keywords"]["include"]
    exclude = cfg["keywords"].get("exclude", [])
    seen = load_seen()
    seen_set = set(seen)
    first_run = not SEEN_FILE.exists()

    new_items = []
    for source in cfg["sources"]:
        if not source.get("enabled", True):
            continue
        reader = READERS.get(source["type"])
        if reader is None:
            print(f"[skip] unknown type '{source['type']}' for {source['name']}")
            continue
        try:
            items = reader(source)
        except Exception as e:  # one broken source shouldn't stop the rest
            print(f"[error] {source['name']}: {e}", file=sys.stderr)
            continue

        # a source can skip keyword filtering (e.g. a page that ONLY lists jobs)
        need_match = source.get("filter", True)
        found = 0
        for item in items:
            if need_match and not matches(item["text"], include, exclude):
                continue
            iid = item_id(item)
            if iid in seen_set:
                continue
            seen_set.add(iid)
            seen.append(iid)
            new_items.append((source["name"], item))
            found += 1
        print(f"[ok] {source['name']}: {len(items)} items, {found} new matches")

    print(f"\nTotal new matches: {len(new_items)}")

    if dry_run:
        for name, item in new_items:
            print("-" * 60)
            print(format_item(name, item))
        return

    if first_run and cfg.get("silent_first_run", True):
        # First run: remember everything that's already there so you don't
        # get flooded with old posts. Only truly new posts are sent later.
        print("First run: saved current posts as 'seen', nothing sent.")
        send_telegram(f"✅ Job Radar is running. Watching {len(cfg['sources'])} sources.")
    else:
        for name, item in new_items[: cfg.get("max_messages_per_run", 15)]:
            send_telegram(format_item(name, item))

    save_seen(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Job Radar")
    parser.add_argument("--dry-run", action="store_true", help="print matches, don't send or save")
    run(parser.parse_args().dry_run)
