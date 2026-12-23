
import os
import re
import json
import time
import hashlib
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

SEEN = Path("seen.json")
BATCH = Path("latest_batch.json")
STATE = Path("command_state.json")

MAX_MESSAGES = 200

REGIONS = {
    "IN": "hi", "US": "en", "GB": "en",
    "CA": "en", "AU": "en", "NZ": "en",
    "BD": "bn", "PK": "en", "NP": "hi",
    "LK": "en", "ID": "id", "MY": "en",
    "SG": "en", "PH": "en", "TH": "th",
    "VN": "vi", "JP": "ja", "KR": "ko",
    "TW": "en", "HK": "en",
    "BR": "pt", "MX": "es", "AR": "es",
    "CO": "es", "CL": "es", "PE": "es",
    "FR": "fr", "DE": "de", "IT": "it",
    "ES": "es", "PT": "pt",
    "NL": "en", "BE": "fr", "CH": "de",
    "AT": "de", "SE": "en", "NO": "en",
    "DK": "en", "FI": "en", "PL": "en",
    "TR": "tr", "GR": "en", "UA": "en",
    "RO": "en", "IE": "en", "IL": "en",
    "SA": "ar", "AE": "ar", "EG": "ar",
    "ZA": "en", "NG": "en", "KE": "en"
}

TERMS = {
    "en": [
        "leaked video",
        "video leak",
        "scandal",
        "viral video",
        "video viral"
    ],
    "hi": [
        "लीक वीडियो",
        "वीडियो लीक",
        "विवाद",
        "वायरल वीडियो",
        "वीडियो वायरल"
    ],
    "bn": [
        "ভিডিও ফাঁস",
        "ফাঁস হওয়া ভিডিও",
        "কেলেঙ্কারি",
        "ভাইরাল ভিডিও"
    ],
    "es": [
        "video filtrado",
        "filtración de video",
        "escándalo",
        "video viral"
    ],
    "pt": [
        "vídeo vazado",
        "vazamento de vídeo",
        "escândalo",
        "vídeo viral"
    ],
    "fr": [
        "vidéo fuitée",
        "fuite de vidéo",
        "scandale",
        "vidéo virale"
    ],
    "de": [
        "geleaktes Video",
        "Video-Leak",
        "Skandal",
        "virales Video"
    ],
    "ar": [
        "فيديو مسرب",
        "تسريب فيديو",
        "فضيحة",
        "فيديو منتشر"
    ],
    "ja": [
        "流出動画",
        "動画流出",
        "スキャンダル",
        "バズ動画"
    ],
    "ko": [
        "유출 영상",
        "영상 유출",
        "스캔들",
        "바이럴 영상"
    ],
    "id": [
        "video bocor",
        "kebocoran video",
        "skandal",
        "video viral"
    ],
    "th": [
        "คลิปหลุด",
        "วิดีโอหลุด",
        "ข่าวฉาว",
        "คลิปไวรัล"
    ],
    "tr": [
        "sızdırılan video",
        "video sızıntısı",
        "skandal",
        "viral video"
    ],
    "it": [
        "video trapelato",
        "scandalo",
        "video virale"
    ],
    "vi": [
        "video bị rò rỉ",
        "lộ clip",
        "bê bối",
        "video lan truyền"
    ]
}

# Additional public adult-industry news searches
ADULT_TERMS = {
    "en": [
        "adult entertainment industry scandal",
        "adult film star controversy",
        "adult industry viral video"
    ],
    "hi": [
        "एडल्ट इंडस्ट्री विवाद",
        "एडल्ट फिल्म स्टार वायरल वीडियो"
    ],
    "bn": [
        "অ্যাডাল্ট ইন্ডাস্ট্রি বিতর্ক",
        "প্রাপ্তবয়স্ক চলচ্চিত্র তারকা কেলেঙ্কারি"
    ],
    "es": [
        "escándalo industria del entretenimiento adulto",
        "controversia actriz porno"
    ],
    "pt": [
        "escândalo indústria adulta",
        "polêmica atriz pornô"
    ],
    "fr": [
        "scandale industrie du divertissement adulte"
    ],
    "de": [
        "Skandal Erotikbranche"
    ],
    "ja": [
        "アダルト業界 スキャンダル"
    ],
    "ko": [
        "성인 엔터테인먼트 업계 논란"
    ],
    "id": [
        "skandal industri hiburan dewasa"
    ],
    "th": [
        "ข่าวฉาววงการบันเทิงผู้ใหญ่"
    ],
    "ar": [
        "فضيحة صناعة الترفيه للكبار"
    ],
    "tr": [
        "yetişkin eğlence sektörü skandalı"
    ],
    "it": [
        "scandalo industria intrattenimento per adulti"
    ],
    "vi": [
        "bê bối ngành giải trí người lớn"
    ]
}

# Filter explicit private/intimate leak terms.
EXCLUDE = [
    "sex video", "sextape", "sex tape",
    "nude leak", "nudes leaked",
    "intimate video", "private intimate",
    "revenge porn", "nonconsensual",
    "सेक्स वीडियो", "अंतरंग वीडियो",
    "সেক্স ভিডিও", "অন্তরঙ্গ ভিডিও",
    "vídeo sexual", "video sexual",
    "vídeo íntimo", "video íntimo",
    "vidéo intime", "sexvideo",
    "فيديو جنسي", "性行為動画",
    "성관계 영상", "video seks",
    "คลิปเซ็กซ์", "seks videosu",
    "секс-видео", "video sessuale",
    "video tình dục"
]


def read_json(path, default):
    try:
        return json.loads(
            path.read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(
            obj,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )
    temp.replace(path)


def download(url, data=None):
    req = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=25) as response:
        return response.read()


def telegram(method, params):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    data = urllib.parse.urlencode(params).encode()
    return json.loads(download(url, data).decode())


def send(text):
    if not TOKEN or not CHAT_ID:
        return False

    for attempt in range(3):
        try:
            result = telegram(
                "sendMessage",
                {
                    "chat_id": CHAT_ID,
                    "text": text,
                    "disable_web_page_preview": "true"
                }
            )
            if result.get("ok"):
                return True
        except Exception as exc:
            print("Telegram:", exc)

        time.sleep(2 * (attempt + 1))

    return False


def normalize(text):
    return re.sub(
        r"\W+", " ", text.casefold()
    ).strip()


def acceptable(text):
    value = text.casefold()
    return not any(
        term.casefold() in value
        for term in EXCLUDE
    )


def fetch_region(code, lang):
    terms = (
        TERMS.get(lang, TERMS["en"])
        + ADULT_TERMS.get(lang, ADULT_TERMS["en"])
    )

    results = []

    for term in terms:
        params = {
            "q": f'"{term}" when:1d',
            "hl": "en",
            "gl": code,
            "ceid": f"{code}:en"
        }

        url = (
            "https://news.google.com/rss/search?"
            + urllib.parse.urlencode(params)
        )

        try:
            root = ET.fromstring(download(url))

            for node in root.findall(".//item")[:25]:
                title = (node.findtext("title") or "").strip()
                link = (node.findtext("link") or "").strip()
                date = (node.findtext("pubDate") or "").strip()

                if not title or not acceptable(title):
                    continue

                try:
                    published = parsedate_to_datetime(
                        date
                    ).astimezone(timezone.utc)

                    cutoff = (
                        datetime.now(timezone.utc)
                        - timedelta(hours=6)
                    )

                    if published < cutoff:
                        continue

                except (ValueError, TypeError, OverflowError):
                    continue

                results.append({
                    "code": code,
                    "keyword": title,
                    "source": "Google News",
                    "link": link,
                    "published": published.isoformat()
                })

        except Exception as exc:
            print("News error:", code, term, exc)

    return results


def key_for(item):
    value = (
        item["code"]
        + ":"
        + normalize(item["keyword"])
    )
    return hashlib.sha256(
        value.encode()
    ).hexdigest()


def run_news():
    seen = set(read_json(SEEN, []))
    results = []

    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [
            pool.submit(fetch_region, code, lang)
            for code, lang in REGIONS.items()
        ]

        for future in as_completed(jobs):
            try:
                results.extend(future.result())
            except Exception as exc:
                print("Collection error:", exc)

    unique = {}

    for item in results:
        unique.setdefault(key_for(item), item)

    batch = sorted(
        unique.values(),
        key=lambda item: item["published"],
        reverse=True
    )

    save_json(
        BATCH,
        {
            "run_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "items": batch
        }
    )

    print("Saved full collected batch:", len(batch))

    sent = 0

    for item in batch:
        if sent >= MAX_MESSAGES:
            break

        key = key_for(item)

        if key in seen:
            continue

        message = (
            f'🔥 Keyword: {item["keyword"]}\n'
            f'📊 Source: {item["source"]}\n'
            f'🔗 {item["link"]}'
        )

        if send(message):
            seen.add(key)
            sent += 1
            time.sleep(0.3)

    save_json(SEEN, sorted(seen))
    print("Sent:", sent)


def rank(items):
    groups = {}

    for item in items:
        keyword = normalize(item["keyword"])

        if keyword:
            groups.setdefault(keyword, []).append(item)

    scored = []

    for group in groups.values():
        countries = len({
            item["code"] for item in group
        })

        scored.append((
            countries,
            len(group),
            group[0]["keyword"]
        ))

    scored.sort(
        key=lambda entry: (
            -entry[0],
            -entry[1],
            entry[2].casefold()
        )
    )

    return [
        entry[2] for entry in scored[:20]
    ]


def report():
    data = read_json(BATCH, {})

    items = (
        data.get("items", [])
        if isinstance(data, dict)
        else []
    )

    if not items:
        send(
            "No saved news found. "
            "Run the news collection first."
        )
        return

    keywords = rank(items)

    message = "🔥 TOP VIRAL KEYWORDS\n\n"
    message += "\n".join(
        f"{index}. {keyword}"
        for index, keyword in enumerate(keywords, 1)
    )

    send(message)


def run_commands():
    state = read_json(STATE, {"offset": 0})
    offset = int(state.get("offset", 0))

    try:
        result = telegram(
            "getUpdates",
            {
                "offset": offset,
                "timeout": 0,
                "limit": 100,
                "allowed_updates": json.dumps(["message"])
            }
        )

        if not result.get("ok"):
            print("Telegram updates failed:", result)
            return

    except Exception as exc:
        print("Command error:", exc)
        return

    for update in result.get("result", []):
        offset = max(
            offset,
            int(update["update_id"]) + 1
        )

        message = update.get("message", {})
        chat_id = str(
            message.get("chat", {}).get("id", "")
        )

        if chat_id != str(CHAT_ID):
            continue

        command = (
            (message.get("text") or "")
            .strip()
            .split(" ", 1)[0]
            .split("@")[0]
            .lower()
        )

        if command == "/twenty":
            report()

    save_json(STATE, {"offset": offset})
    print("Command offset:", offset)


if __name__ == "__main__":
    if not TOKEN or not CHAT_ID:
        sys.exit(
            "Missing TELEGRAM_BOT_TOKEN "
            "or TELEGRAM_CHAT_ID"
        )

    if "--commands" in sys.argv:
        run_commands()
    else:
        run_news()
