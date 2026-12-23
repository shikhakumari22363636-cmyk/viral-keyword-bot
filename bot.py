
import os
import re
import json
import time
import hashlib
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

SEEN_FILE = Path("seen.json")

try:
    seen = set(json.loads(SEEN_FILE.read_text("utf-8")))
except (FileNotFoundError, ValueError):
    seen = set()

# Best-effort country coverage.
# Some Google Trends feeds may be unavailable.
COUNTRIES = {
    "IN": "India", "US": "United States",
    "GB": "United Kingdom", "CA": "Canada",
    "AU": "Australia", "NZ": "New Zealand",
    "BD": "Bangladesh", "PK": "Pakistan",
    "NP": "Nepal", "LK": "Sri Lanka",
    "ID": "Indonesia", "MY": "Malaysia",
    "SG": "Singapore", "PH": "Philippines",
    "TH": "Thailand", "VN": "Vietnam",
    "JP": "Japan", "KR": "South Korea",
    "TW": "Taiwan", "HK": "Hong Kong",
    "BR": "Brazil", "MX": "Mexico",
    "AR": "Argentina", "CO": "Colombia",
    "CL": "Chile", "PE": "Peru",
    "FR": "France", "DE": "Germany",
    "IT": "Italy", "ES": "Spain",
    "PT": "Portugal", "NL": "Netherlands",
    "BE": "Belgium", "CH": "Switzerland",
    "AT": "Austria", "SE": "Sweden",
    "NO": "Norway", "DK": "Denmark",
    "FI": "Finland", "PL": "Poland",
    "TR": "Turkey", "GR": "Greece",
    "UA": "Ukraine", "RO": "Romania",
    "IE": "Ireland", "IL": "Israel",
    "SA": "Saudi Arabia", "AE": "UAE",
    "EG": "Egypt", "ZA": "South Africa",
    "NG": "Nigeria", "KE": "Kenya"
}

# Topic words in several languages.
# Extend this dictionary as new terms are identified.
TOPICS = [
    "viral", "leaked", "leak", "scandal",
    "controversy", "exposed", "backlash",
    "viral video", "viral clip",
    "वायरल", "विवाद", "लीक",
    "ভাইরাল", "বিতর্ক", "ফাঁস",
    "炎上", "流出", "논란", "유출",
    "escándalo", "polémica", "vazamento",
    "filtrado", "fuite", "skandal",
    "kontroversi", "bocor", "ดราม่า",
    "فضيحة", "تسريب"
]

NEWS_QUERIES = [
    '"viral video" OR "viral clip"',
    'scandal OR controversy OR backlash',
    '"leaked video" OR "exposed"'
]

MAX_PER_COUNTRY = 25
MAX_MESSAGES = 200


def download(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return res.read()


def parse_rss(url):
    root = ET.fromstring(download(url))
    items = []

    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        description = (
            item.findtext("description") or ""
        ).strip()

        news_titles = [
            (element.text or "").strip()
            for element in item.iter()
            if element.tag.endswith("news_item_title")
        ]

        if title:
            items.append({
                "title": title,
                "link": link,
                "context": " ".join(
                    [title, description] + news_titles
                )
            })

    return items


def relevant(text):
    text = text.casefold()
    return any(word.casefold() in text for word in TOPICS)


def trends_link(keyword, code):
    params = urllib.parse.urlencode({
        "q": keyword,
        "geo": code
    })
    return (
        "https://trends.google.com/trends/explore?"
        + params
    )


def fetch_trends(code, country):
    url = (
        "https://trends.google.com/trending/rss?"
        + urllib.parse.urlencode({"geo": code})
    )
    output = []

    try:
        for item in parse_rss(url):
            if not relevant(item["context"]):
                continue

            output.append({
                "country": country,
                "code": code,
                "keyword": item["title"],
                "source": "Google Trends",
                "link": trends_link(item["title"], code)
            })
    except Exception as error:
        print("Trends unavailable:", code, error)

    return output


def fetch_news(code, country):
    output = []

    for query in NEWS_QUERIES:
        params = urllib.parse.urlencode({
            "q": f"({query}) when:1d",
            "hl": "en",
            "gl": code,
            "ceid": f"{code}:en"
        })

        url = (
            "https://news.google.com/rss/search?"
            + params
        )

        try:
            for item in parse_rss(url)[:20]:
                if not relevant(item["context"]):
                    continue

                output.append({
                    "country": country,
                    "code": code,
                    "keyword": item["title"],
                    "source": "Google News",
                    "link": item["link"]
                })
        except Exception as error:
            print("News unavailable:", code, error)

    return output


def collect_country(code, country):
    results = fetch_trends(code, country)
    results += fetch_news(code, country)
    return results[:MAX_PER_COUNTRY]


def key_for(item):
    normalized = re.sub(
        r"\W+", " ",
        item["keyword"].casefold()
    ).strip()

    raw = f'{item["code"]}:{normalized}'
    return hashlib.sha256(raw.encode()).hexdigest()


def send_telegram(message):
    if not TOKEN or not CHAT_ID:
        print("Telegram credentials not configured.")
        return False

    endpoint = (
        f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    )

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": "true"
    }).encode("utf-8")

    for attempt in range(3):
        try:
            request = urllib.request.Request(
                endpoint, data=data, method="POST"
            )
            with urllib.request.urlopen(
                request, timeout=30
            ):
                return True
        except Exception as error:
            print("Telegram error:", error)
            time.sleep(5 * (attempt + 1))

    return False


def main():
    if not TOKEN or not CHAT_ID:
        print("Set Telegram secrets before running.")
        return

    collected = []

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [
            pool.submit(collect_country, code, name)
            for code, name in COUNTRIES.items()
        ]

        for future in as_completed(futures):
            try:
                collected.extend(future.result())
            except Exception as error:
                print("Collection error:", error)

    # Prefer Trends over News for the same keyword.
    collected.sort(
        key=lambda x: (
            x["source"] != "Google Trends",
            x["country"],
            x["keyword"]
        )
    )

    sent = 0

    for item in collected:
        if sent >= MAX_MESSAGES:
            break

        key = key_for(item)

        if key in seen:
            continue

        message = (
            f'🌍 Country: {item["country"]}\n'
            f'🔥 Keyword: {item["keyword"]}\n'
            f'📊 Source: {item["source"]}\n'
            f'🔗 {item["link"]}\n\n'
            "Note: News headlines are not verified "
            "social-media virality rankings."
        )

        if send_telegram(message):
            seen.add(key)
            sent += 1

            SEEN_FILE.write_text(
                json.dumps(
                    sorted(seen),
                    ensure_ascii=False
                ),
                encoding="utf-8"
            )

            time.sleep(0.3)

    print("New messages sent:", sent)


if __name__ == "__main__":
    main()
