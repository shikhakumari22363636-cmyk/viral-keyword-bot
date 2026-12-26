
import os
import re
import json
import time
import hashlib
import sys
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from html import escape as html_escape
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from rapidfuzz import fuzz
from source_scoring import source_score, prioritize_sources
from relevance_brain import relevant_to_seed, self_test as brain_self_test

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
    "SG": "en", "PH": "tl", "TH": "th",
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
    "ZA": "en", "NG": "en", "KE": "en",
    "CN": "zh", "KH": "en", "MM": "en", "LA": "en",
    "MN": "en", "RU": "en", "KZ": "en", "UZ": "en",
    "GH": "en", "UG": "en", "TZ": "en", "ET": "en",
    "MA": "ar", "DZ": "ar", "TN": "ar", "QA": "ar",
    "KW": "ar", "OM": "ar", "BH": "ar", "JO": "ar",
    "LB": "ar", "IQ": "ar", "CY": "en", "CZ": "en",
    "HU": "en", "RS": "en", "HR": "en", "BG": "en",
    "SK": "en", "SI": "en", "LT": "en", "LV": "en",
    "EE": "en", "IS": "en", "LU": "en", "MT": "en",
    "UY": "es", "PY": "es", "BO": "es", "EC": "es",
    "VE": "es", "CR": "es", "PA": "es", "DO": "es",
    "GT": "es", "HN": "es", "SV": "es", "NI": "es",
    "CU": "es", "HT": "fr", "BZ": "en", "GY": "en",
    "SR": "nl", "JM": "en", "TT": "en", "BS": "en",
    "BB": "en", "FJ": "en", "PG": "en", "WS": "en",
    "SN": "fr", "CI": "fr", "CM": "fr", "RW": "en",
    "ZM": "en", "ZW": "en", "BW": "en", "NA": "en"
}

TERMS = {
    "en": [
        "leaked video", "video leak", "scandal",
        "viral video", "video viral"
    ],
    "hi": [
        "लीक वीडियो", "वीडियो लीक", "विवाद",
        "वायरल वीडियो", "वीडियो वायरल"
    ],
    "bn": [
        "ভিডিও ফাঁস", "ফাঁস হওয়া ভিডিও",
        "কেলেঙ্কারি", "ভাইরাল ভিডিও"
    ],
    "es": [
        "video filtrado", "filtración de video",
        "escándalo", "video viral"
    ],
    "pt": [
        "vídeo vazado", "vazamento de vídeo",
        "escândalo", "vídeo viral"
    ],
    "fr": [
        "vidéo fuitée", "fuite de vidéo",
        "scandale", "vidéo virale"
    ],
    "de": [
        "geleaktes Video", "Video-Leak",
        "Skandal", "virales Video"
    ],
    "ar": [
        "فيديو مسرب", "تسريب فيديو",
        "فضيحة", "فيديو منتشر"
    ],
    "ja": [
        "流出動画", "動画流出",
        "スキャンダル", "バズ動画"
    ],
    "ko": [
        "유출 영상", "영상 유출",
        "스캔들", "바이럴 영상"
    ],
    "id": [
        "video bocor", "kebocoran video",
        "skandal", "video viral"
    ],
    "th": [
        "คลิปหลุด", "วิดีโอหลุด",
        "ข่าวฉาว", "คลิปไวรัล"
    ],
    "tr": [
        "sızdırılan video", "video sızıntısı",
        "skandal", "viral video"
    ],
    "it": [
        "video trapelato", "scandalo",
        "video virale"
    ],
    "vi": [
        "video bị rò rỉ", "lộ clip",
        "bê bối", "video lan truyền"
    ],
    "zh": ["视频泄露", "视频疯传", "丑闻", "热视频"],
    "tl": ["viral video", "iskandalo", "kumalat na video"]
}

# Approved topic vocabulary (19 categories). Broad terms require adult-industry context.
SELECTED_KEYWORDS = [
    "Viral Video",
    "Video Viral",
    "Leaked Video",
    "Video Leak",
    "Scandal",
    "Adult Content News",
    "Adult Industry News",
    "Adult Star Controversy",
    "Adult Star Viral Video",
    "Adult Entertainment Scandal",
    "OnlyFans Creator News",
    "OnlyFans Controversy",
    "OnlyFans Viral Video",
    "Adult Creator Controversy",
    "Adult Industry Breaking News",
    "Adult Film Star News",
    "Adult Creator Trending",
    "Adult Industry Legal Case",
    "Adult Platform Controversy"
]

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

EXCLUDE = [
    "sex video", "sextape", "sex tape",
    "nude leak", "nudes leaked",
    "intimate video", "private intimate",
    "revenge porn", "nonconsensual",
    "non-consensual",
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

NOISE = set(
    "a an the and or but of in on at to for from by "
    "with as is are was were be been being this that "
    "these those it its his her their our your who "
    "what when where why how while after before during "
    "amid over under into about than then new latest "
    "today watch video videos viral clip clips news "
    "breaking update updates report reports reported "
    "trending trend tap know more read full story "
    "stories shows show seen caught camera footage "
    "shocking internet social media netizens react "
    "reactions online goes gone takes take gets get "
    "has have had can could would should will may "
    "might also just very much most some many all "
    "one two three not no yes up out off him them "
    "she he they we you i inshorts reuters bbc cnn "
    "ndtv live exclusive"
    .split()
)

def read_json(path, default):
    try:
        return json.loads(
            path.read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return default

def save_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(
            value,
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
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=25) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))

def telegram(method, params):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    data = urllib.parse.urlencode(params).encode()
    return json.loads(
        download(url, data).decode()
    )

def send(text, parse_mode=None):
    if not TOKEN or not CHAT_ID:
        return False

    for attempt in range(3):
        try:
            result = telegram(
                "sendMessage",
                {
                    "chat_id": CHAT_ID,
                    "text": text,
                    "disable_web_page_preview": "true",
                    **({"parse_mode": parse_mode} if parse_mode else {})
                }
            )
            if result.get("ok"):
                return True
        except Exception as exc:
            print("Telegram error:", exc)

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

def clean_headline(title):
    title = re.sub(
        r"\s*\|\s*(?:Tap to know more|To watch the video|This is Humanity).*$",
        "",
        title,
        flags=re.I
    )
    title = re.sub(
        r"\s+-\s+[^-]{2,80}$",
        "",
        title
    )
    title = re.sub(
        r"\s*\|\s*[^|]+$",
        "",
        title
    )
    return re.sub(
        r"\s+", " ", title
    ).strip(" -|:.,!?")

def short_topic(title):
    words = re.findall(
        r"[^\W_]+(?:['’][^\W_]+)?",
        clean_headline(title),
        flags=re.UNICODE
    )

    meaningful = [
        word for word in words
        if word.casefold() not in NOISE
        and (
            len(word) > 1
            or not word.isascii()
        )
    ]

    return " ".join(
        (meaningful or words)[:5]
    ).strip()


# Country-specific publisher discovery via Google News RSS site searches.
# These are public news search results, not claims of social-media virality.
LOCAL_PUBLISHERS = {
    "IN": ["hindustantimes.com", "indiatoday.in", "aajtak.in"],
    "BD": ["prothomalo.com", "bdnews24.com", "thedailystar.net"],
    "PK": ["dawn.com", "geo.tv", "arynews.tv"],
    "ID": ["detik.com", "kompas.com", "tribunnews.com"],
    "PH": ["inquirer.net", "gmanetwork.com", "abs-cbn.com"],
    "VN": ["vnexpress.net", "tuoitre.vn", "thanhnien.vn"],
    "CN": ["thepaper.cn", "163.com", "sina.com.cn"],
    "TH": ["bangkokpost.com", "thairath.co.th"],
    "MY": ["thestar.com.my", "malaysiakini.com"],
    "JP": ["mainichi.jp", "asahi.com"],
    "KR": ["koreatimes.co.kr", "yna.co.kr"],
    "US": ["apnews.com", "nbcnews.com"],
    "GB": ["bbc.com", "theguardian.com"],
    "BR": ["g1.globo.com", "uol.com.br"],
    "MX": ["milenio.com", "eluniversal.com.mx"],
    "NG": ["punchng.com", "vanguardngr.com"],
    "CO": ["eltiempo.com", "elespectador.com"],
    "AR": ["clarin.com", "lanacion.com.ar"],
    "CL": ["latercera.com", "emol.com"],
    "PE": ["elcomercio.pe", "infobae.com"],
    "VE": ["el-nacional.com", "efectococuyo.com"],
    "EC": ["eluniverso.com", "primicias.ec"],
    "UY": ["elpais.com.uy", "montevideo.com.uy"],
    "ZA": ["news24.com", "iol.co.za"],
    "KE": ["nation.africa", "standardmedia.co.ke"],
    "FR": ["lemonde.fr", "france24.com"],
    "DE": ["spiegel.de", "dw.com"],
    "ES": ["elpais.com", "elmundo.es"],
    "IT": ["repubblica.it", "corriere.it"],
    "AU": ["abc.net.au", "theguardian.com"]
}

# Only publicly reported adult-entertainment industry news; no unrelated scandals.
ADULT_MARKERS = [
    "adult entertainment", "adult industry", "adult film", "adult star",
    "adult actress", "adult actor", "adult creator", "adult platform",
    "adult content", "porn industry", "porn star", "pornstar",
    "onlyfans", "av actress", "av idol", "成人视频", "成人行业",
    "アダルト", "av女優", "성인 엔터테인먼트", "অ্যাডাল্ট ইন্ডাস্ট্রি",
    "एडल्ट इंडस्ट्री", "industria adulta", "industria del entretenimiento adulto",
    "actriz porno", "atriz pornô", "industrie du divertissement adulte",
    "erotikbranche", "صناعة الترفيه للكبار", "hiburan dewasa",
    "วงการบันเทิงผู้ใหญ่", "ngành giải trí người lớn",
    "yetişkin eğlence sektörü", "intrattenimento per adulti"
]

def adult_relevant(title):
    value = title.casefold()
    return acceptable(title) and any(marker.casefold() in value for marker in ADULT_MARKERS)

# Apply topic validation to every source, not just the search query.
# A search hit is not proof that the article itself is about the requested topic.
TOPIC_PHRASES = {
    "viral video", "video viral", "leaked video", "video leak",
    "video leaked", "leaked footage", "viral clip", "video goes viral",
    "caught on video", "caught on camera", "scandal", "controversy",
    "onlyfans", "adult industry", "adult entertainment", "adult film",
    "adult star", "adult creator", "porn star", "pornstar",
}
# Language-specific video/scandal expressions from the existing country search terms.
TOPIC_PHRASES.update(
    phrase.casefold()
    for phrases in TERMS.values()
    for phrase in phrases
    if phrase.casefold() not in {"विवाद", "scandal", "escándalo", "scandale", "skandal"}
)
TOPIC_PHRASES.update(
    phrase.casefold()
    for phrases in ADULT_TERMS.values()
    for phrase in phrases
)

def news_topic_relevant(title):
    cleaned = clean_headline(title)
    if not acceptable(cleaned) or len(cleaned) < 18:
        return False
    # Reject one- or two-word fragments and bare names.
    if len(cleaned.split()) < 3:
        return False
    value = cleaned.casefold()
    if any(phrase in value for phrase in TOPIC_PHRASES):
        return True
    # Scandal/controversy must be an explicit headline topic.
    return bool(re.search(
        r"\\b(scandal|controversy|controversial|scandalo|escandalo|escándalo|"
        r"polêmica|polemica|skandal|scandale)\\b", value
    ))

def parse_news_items(xml_bytes, code, source, cutoff):
    output = []
    root = ET.fromstring(xml_bytes)
    for node in root.findall(".//item")[:30]:
        title = (node.findtext("title") or "").strip()
        if not title or not acceptable(title):
            continue
        try:
            published = parsedate_to_datetime(
                node.findtext("pubDate") or ""
            ).astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            continue
        if published < cutoff or published > datetime.now(timezone.utc) + timedelta(minutes=15):
            continue
        output.append({
            "code": code,
            "keyword": title,
            "short_keyword": short_topic(title),
            "source": source,
            "link": (node.findtext("link") or "").strip(),
            "published": published.isoformat()
        })
    return output

def fetch_local_publishers(code, lang):
    # One combined search per country reduces request volume.
    sites = LOCAL_PUBLISHERS.get(code, [])
    if not sites:
        return []
    terms = TERMS.get(lang, TERMS["en"])[:3] + ADULT_TERMS.get(lang, ADULT_TERMS["en"])[:2]
    # Include general viral/scandal coverage and adult-industry news.
    topic_query = " OR ".join('"' + t + '"' for t in terms[:5])
    site_query = " OR ".join("site:" + site for site in sites)
    query = "(" + topic_query + ") (" + site_query + ") when:2d"
    params = {"q": query, "hl": lang, "gl": code, "ceid": code + ":en"}
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(params)
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        return parse_news_items(download(url), code, "Local news", cutoff)
    except Exception as exc:
        print("Local source error:", code, exc)
        return []

def fetch_region(code, lang):
    terms = TERMS.get(lang, TERMS["en"])[:3] + ADULT_TERMS.get(lang, ADULT_TERMS["en"])[:2]
    if lang == "en":
        # Group 19 selected phrases into three requests instead of 19 per country.
        terms = [" OR ".join('"' + word + '"' for word in SELECTED_KEYWORDS[i:i+7])
                 for i in range(0, len(SELECTED_KEYWORDS), 7)]

    output = []
    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(hours=6)
    )

    for term in terms:
        params = {
            "q": f"({term}) when:1d" if lang == "en" else f'"{term}" when:1d',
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
                title = (
                    node.findtext("title") or ""
                ).strip()

                if not title or not acceptable(title):
                    continue

                try:
                    published = parsedate_to_datetime(
                        node.findtext("pubDate") or ""
                    ).astimezone(timezone.utc)

                    if published < cutoff:
                        continue

                except (
                    ValueError,
                    TypeError,
                    OverflowError
                ):
                    continue

                output.append({
                    "code": code,
                    "keyword": title,
                    "short_keyword": short_topic(title),
                    "source": "Google News",
                    "link": (
                        node.findtext("link") or ""
                    ).strip(),
                    "published": published.isoformat()
                })

        except Exception as exc:
            print("News error:", code, term, exc)

    return output

def key_for(item):
    value = (
        item["code"]
        + ":"
        + normalize(item["keyword"])
    )
    return hashlib.sha256(
        value.encode()
    ).hexdigest()

def is_similar(a, b, threshold=86):
    a = normalize(a)
    b = normalize(b)

    if not a or not b:
        return False

    return fuzz.token_sort_ratio(
        a, b
    ) >= threshold

def distinct_items(items):
    selected = []

    for item in items:
        topic = short_topic(
            item.get("keyword", "")
        )

        if not topic:
            continue

        duplicate = any(
            is_similar(
                topic,
                short_topic(
                    old.get("keyword", "")
                )
            )
            for old in selected
        )

        if duplicate:
            continue

        selected.append(item)

    return selected


def matches_saved_seed(title, seed):
    """Use the offline classifier to reject unrelated saved-source stories."""
    return relevant_to_seed(title, seed, news_topic_relevant)


def fetch_saved_feeds():
    # Validated feeds are checked once per news cycle, not once per country.
    feeds = read_json(SOURCES, [])
    if not isinstance(feeds, list):
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=8)
    output = []
    for entry in prioritize_sources(feeds):
        if not safe_public_url(entry.get("feed") or ""):
            continue
        try:
            data = download(entry["feed"])
            root = ET.fromstring(data)
            nodes = root.findall(".//item")
            if not nodes:
                nodes = root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for node in nodes[:30]:
                title = (node.findtext("title") or node.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
                if not title or not acceptable(title) or not matches_saved_seed(title, entry.get("seed", "")):
                    continue
                date = (node.findtext("pubDate") or node.findtext("{http://www.w3.org/2005/Atom}published")
                        or node.findtext("{http://www.w3.org/2005/Atom}updated") or "")
                try:
                    published = parsedate_to_datetime(date).astimezone(timezone.utc)
                except (ValueError, TypeError, OverflowError):
                    try:
                        published = datetime.fromisoformat(date.replace("Z", "+00:00")).astimezone(timezone.utc)
                    except (ValueError, TypeError):
                        continue
                if not cutoff <= published <= datetime.now(timezone.utc) + timedelta(minutes=15):
                    continue
                link = (node.findtext("link") or "").strip()
                if not link:
                    link_node = node.find("{http://www.w3.org/2005/Atom}link")
                    link = link_node.get("href", "") if link_node is not None else ""
                output.append({"code": "GLOBAL", "keyword": title, "short_keyword": short_topic(title),
                               "source": entry.get("site", "Saved feed"), "link": link,
                               "published": published.isoformat()})
        except Exception as exc:
            print("Saved feed error:", entry.get("site", ""), type(exc).__name__)
    return output


def fetch_saved_category_pages():
    """Monitor saved RSS-less category pages; only accept dated recent articles."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin, urlsplit
    import trafilatura
    registry = read_json(SOURCES, [])
    pages = {}
    for entry in prioritize_sources(registry) if isinstance(registry, list) else []:
        if not isinstance(entry, dict) or entry.get("status") not in ("pending_feed", "pending_site", "pending_category"):
            continue
        # Only monitor verified article sections; a homepage is not a section.
        page = entry.get("category_url")
        if page and safe_public_url(page):
            pages.setdefault(page, []).append(entry)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=8)
    def scan(pair):
        page, entries = pair
        site = entries[0].get("site", "Saved category")
        seeds = [e.get("seed", "") for e in entries]
        found = []
        try:
            soup = BeautifulSoup(download(page)[:350000], "html.parser")
            links = []
            for a in soup.select("article a[href], h2 a[href], h3 a[href], main a[href]"):
                target = urljoin(page, a.get("href", ""))
                if (safe_public_url(target) and urlsplit(target).hostname == urlsplit(page).hostname
                        and target != page and target not in links):
                    links.append(target)
                if len(links) >= 15:
                    break
            for target in links:
                try:
                    html = download(target)[:400000].decode("utf-8", "replace")
                    metadata = trafilatura.extract_metadata(html, default_url=target)
                    if not metadata or not metadata.title or not metadata.date:
                        continue
                    date = datetime.fromisoformat(str(metadata.date).replace("Z", "+00:00"))
                    if date.tzinfo is None:
                        date = date.replace(tzinfo=timezone.utc)
                    date = date.astimezone(timezone.utc)
                    if not cutoff <= date <= datetime.now(timezone.utc) + timedelta(minutes=15):
                        continue
                    if acceptable(metadata.title) and any(matches_saved_seed(metadata.title, seed) for seed in seeds):
                        found.append({"code": "GLOBAL", "keyword": metadata.title,
                                      "short_keyword": short_topic(metadata.title),
                                      "source": site, "link": target, "published": date.isoformat()})
                except Exception as exc:
                    print("Category article error:", type(exc).__name__)
        except Exception as exc:
            print("Category page error:", page, type(exc).__name__)
        return found
    output = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for result in pool.map(scan, list(pages.items())[:100]):
            output.extend(result)
    print("Saved category pages checked:", min(len(pages), 100))
    return output

def topical_filter_self_test():
    brain_self_test()
    assert not news_topic_relevant("Margot Robbie tipped major role")
    assert not news_topic_relevant("Eamonn Holmes 40 year career")
    assert not news_topic_relevant("Achariya Kamau")
    assert news_topic_relevant("Celebrity scandal sparks new investigation")
    assert news_topic_relevant("Leaked video sparks controversy online")


def news_message(item, now=None):
    """Readable headline, original article link, and publication day in India."""
    headline = short_topic(item.get("keyword", ""))
    if not headline:
        return ""
    local_now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("Asia/Kolkata"))
    raw_date = item.get("published", "")
    try:
        published = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        local_date = published.astimezone(ZoneInfo("Asia/Kolkata")).date()
        difference = (local_now.date() - local_date).days
        day = "Today" if difference == 0 else "Yesterday" if difference == 1 else local_date.strftime("%d %b %Y")
        date_label = f"{day} · {local_date.strftime('%d %b %Y')} (IST)"
    except (ValueError, TypeError, AttributeError):
        date_label = "Publication date unavailable"

    link = item.get("link", "")
    if safe_public_url(link):
        domain = urllib.parse.urlsplit(link).netloc.removeprefix("www.")
        source_line = f'<a href="{html_escape(link, quote=True)}">{html_escape(domain)}</a>'
    else:
        source_line = "Article link unavailable"
    return f"<b>{html_escape(headline)}</b>\\n{source_line}\\n📅 {html_escape(date_label)}"


def run_news():
    topical_filter_self_test()
    seen = set(read_json(SEEN, []))
    results = fetch_saved_feeds()
    results.extend(fetch_saved_category_pages())

    with ThreadPoolExecutor(
        max_workers=2
    ) as pool:
        jobs = [
            pool.submit(
                fetch_region, code, lang
            )
            for code, lang in REGIONS.items()
        ] + [
            pool.submit(fetch_local_publishers, code, lang)
            for code, lang in REGIONS.items()
            if code in LOCAL_PUBLISHERS
        ]

        for job in as_completed(jobs):
            try:
                results.extend(job.result())
            except Exception as exc:
                print("Collection error:", exc)

    print("Raw collected candidates:", len(results))
    relevant = [item for item in results if news_topic_relevant(item.get("keyword", ""))]
    print("Rejected off-topic or incomplete headlines:", len(results) - len(relevant))
    unique = {}

    for item in relevant:
        unique.setdefault(
            key_for(item), item
        )

    batch = sorted(
        unique.values(),
        key=lambda item: item["published"],
        reverse=True
    )

    if not batch:
        print("WARNING: No matching news collected; keeping previous batch.")
        send("⚠️ Adult news monitor: no matching news collected this cycle. Check GitHub Actions logs for source rate limits.")
        return

    save_json(
        BATCH,
        {
            "run_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "items": batch
        }
    )

    print(
        "Saved full collected batch:",
        len(batch)
    )

    sent = 0

    for item in distinct_items(batch):  # Send collected news automatically every six hours.
        if sent >= MAX_MESSAGES:
            break

        key = key_for(item)

        if key in seen:
            continue

        message = news_message(item)

        if message and send(message, parse_mode="HTML"):
            seen.add(key)
            sent += 1
            time.sleep(0.3)

    save_json(SEEN, sorted(seen))
    print("Automatic news messages sent:", sent)

def rank(items):
    items = sorted(
        items,
        key=lambda item: item.get("published", ""),
        reverse=True
    )

    # Frequency across independent headlines and recency are proxies, not verified virality.
    groups = []
    for item in items:
        topic = short_topic(item.get("keyword", ""))
        if not topic:
            continue
        match = next((g for g in groups if is_similar(topic, g["topic"], 89)), None)
        if match:
            match["count"] += 1
            match["countries"].add(item.get("code", ""))
            match["sources"].add(item.get("source", ""))
        else:
            groups.append({"topic": topic, "count": 1,
                           "countries": {item.get("code", "")},
                           "sources": {item.get("source", "")},
                           "published": item.get("published", "")})
    groups.sort(key=lambda g: (len(g["sources"]) * 3 + len(g["countries"]) * 2 + min(g["count"], 12), g["published"]), reverse=True)
    return [g["topic"] for g in groups[:20]]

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

    if not keywords:
        send("No keywords found.")
        return

    message = "\n\n".join(
        f"{index}. {keyword}"
        for index, keyword in enumerate(
            keywords, 1
        )
    )

    send(message)


# A user-supplied topic is a discovery seed, never proof of virality.
SOURCES = Path("discovered_sources.json")
SEEDS = Path("keyword_seeds.json")
MAX_SEEDS = 200
MAX_SOURCES = 1000
ALLOWED_FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml")

def safe_public_url(url):
    from urllib.parse import urlsplit
    from ipaddress import ip_address
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        return False
    host = u.hostname.lower()
    if host in ("localhost",) or host.endswith((".local", ".internal")):
        return False
    try:
        return ip_address(host).is_global
    except ValueError:
        return True

def discover_feeds_from_page(url):
    from html.parser import HTMLParser
    from urllib.parse import urljoin, urlsplit
    class FeedLinks(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = []
        def handle_starttag(self, tag, attrs):
            if tag != "link":
                return
            a = dict(attrs)
            if "alternate" in a.get("rel", "").lower().split() and a.get("type", "").lower() in ALLOWED_FEED_TYPES:
                self.links.append(a.get("href", ""))
    if not safe_public_url(url):
        return []
    try:
        parser = FeedLinks()
        parser.feed(download(url).decode("utf-8", errors="replace")[:250000])
        base_host = urlsplit(url).hostname
        return [v for v in (urljoin(url, x) for x in parser.links)
                if safe_public_url(v) and urlsplit(v).hostname == base_host][:5]
    except Exception as exc:
        print("Feed discovery error:", type(exc).__name__)
        return []

def verify_feed(url):
    if not safe_public_url(url):
        return False
    try:
        root = ET.fromstring(download(url))
        return root.tag.lower().endswith(("rss", "feed", "rdf")) and (
            root.find(".//item") is not None or
            root.find(".//{http://www.w3.org/2005/Atom}entry") is not None
        )
    except Exception as exc:
        print("Feed validation error:", type(exc).__name__)
        return False

def find_article_sections(article_url, html):
    """Rank actual publisher section URLs; never use tags or unrelated links."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin, urlsplit, urlunsplit
    soup = BeautifulSoup(html, "html.parser")
    article = urlsplit(article_url)
    host = article.hostname
    candidates = {}
    def add(href, weight):
        if not href:
            return
        url = urljoin(article_url, href)
        p = urlsplit(url)
        path = p.path.rstrip("/")
        if (not safe_public_url(url) or p.hostname != host or not path
                or path == article.path.rstrip("/")
                or path.lower().startswith(("/tag/", "/author/", "/search/"))):
            return
        url = urlunsplit((p.scheme, p.netloc, path + "/", "", ""))
        candidates[url] = max(weight, candidates.get(url, 0))
    # Many publishers expose breadcrumbs only in JSON-LD, not HTML anchors.
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or script.get_text() or "")
        except (ValueError, TypeError):
            continue
        def walk(obj):
            if isinstance(obj, list):
                for child in obj:
                    yield from walk(child)
            elif isinstance(obj, dict):
                kind = obj.get("@type", "")
                if kind == "BreadcrumbList" or (isinstance(kind, list) and "BreadcrumbList" in kind):
                    for crumb in obj.get("itemListElement", []):
                        if isinstance(crumb, dict):
                            item = crumb.get("item", {})
                            href = item.get("@id") or item.get("url") if isinstance(item, dict) else item
                            if href:
                                add(href, 18)
                for child in obj.values():
                    if isinstance(child, (dict, list)):
                        yield from walk(child)
        list(walk(data))
    # Breadcrumbs may be exposed as schema.org markup, aria labels, or lists.
    for a in soup.select('nav[aria-label*="breadcrumb" i] a[href], '
                         '[itemtype*="BreadcrumbList"] a[href], '
                         '[itemprop="itemListElement"] a[href], '
                         'ol.breadcrumb a[href], .breadcrumbs a[href]'):
        add(a.get("href"), 15)
    # Trust article-specific category markup, not arbitrary site-wide links.
    for a in soup.select('a[rel~="category"], [itemprop="articleSection"] a[href]'):
        add(a.get("href"), 12)
    labels = [m.get("content", "").strip() for m in soup.select(
        'meta[property="article:section"], meta[name="article:section"]')]
    for label in labels:
        if label:
            for a in soup.select("a[href]"):
                if a.get_text(" ", strip=True).casefold() == label.casefold():
                    add(a.get("href"), 12)
    # Article URLs often contain the publisher's real section path.
    parts = [p for p in article.path.split("/") if p]
    if len(parts) >= 2:
        prefix = "/" + parts[0] + "/"
        if parts[0].lower() not in ("2023", "2024", "2025", "2026", "2027", "article", "story", "stories", "wiki", "watch", "video", "videos"):
            add(prefix, 4)
    # Generic header/footer navigation is not evidence of this article's
    # category. It previously saved /crime/ and /careers/ for music news.
    return [url for url, _ in sorted(candidates.items(), key=lambda x: -x[1])[:12]]


def section_specificity(article_url, section_url):
    """Prefer a real article's deepest matching section, not the site root."""
    from urllib.parse import urlsplit
    article = urlsplit(article_url)
    section = urlsplit(section_url)
    if article.hostname != section.hostname:
        return -1
    article_path = article.path.rstrip("/") + "/"
    section_path = section.path.rstrip("/") + "/"
    depth = len([part for part in section.path.split("/") if part])
    # A verified breadcrumb/category is acceptable even if article URL is flat.
    # Matching article URL prefixes are stronger evidence than generic nav.
    prefix_bonus = 100 if article_path.startswith(section_path) else 0
    return prefix_bonus + depth


def section_belongs_to_article(article_url, section_url, section_html):
    """Do not mark a category verified just because it has unrelated news links.

    Accept only an article-path parent section or a section listing the exact
    article. Otherwise retain the source as pending for later review.
    """
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin, urlsplit, urldefrag
    article = urlsplit(article_url)
    section = urlsplit(section_url)
    if article.hostname != section.hostname:
        return False
    apath = article.path.rstrip("/") + "/"
    spath = section.path.rstrip("/") + "/"
    if apath.startswith(spath) and apath != spath:
        return True
    soup = BeautifulSoup(section_html, "html.parser")
    target_path = article.path.rstrip("/")
    for a in soup.select('article a[href], main a[href], h2 a[href], h3 a[href]'):
        linked = urlsplit(urldefrag(urljoin(section_url, a.get("href", "")))[0])
        if linked.hostname == article.hostname and linked.path.rstrip("/") == target_path:
            return True
    return False


def valid_news_section(url, html):
    """Require multiple distinct article-like links on the candidate section."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin, urlsplit
    soup = BeautifulSoup(html, "html.parser")
    host = urlsplit(url).hostname
    links = set()
    section_path = urlsplit(url).path.rstrip("/") + "/"
    for a in soup.select("article a[href], h2 a[href], h3 a[href], main a[href], a[href]"):
        target = urljoin(url, a.get("href", ""))
        p = urlsplit(target)
        path = p.path.rstrip("/")
        label = a.get_text(" ", strip=True)
        if (safe_public_url(target) and p.hostname == host
                and path != urlsplit(url).path.rstrip("/")
                and len(label) >= 12 and len(path.split("/")) >= 3
                and not any(x in path.lower() for x in ("/tag/", "/author/", "/search/", "/login", "/privacy"))
                and (p.path.startswith(section_path) or a.find_parent(["article", "h2", "h3", "main"]))):
            links.add(path)
    # A section must be linked to the current article's category, not merely
    # be a generic page with unrelated article cards. Reject common catch-all
    # landing sections unless they are a specific entertainment/news subsection.
    path_parts = [part for part in urlsplit(url).path.lower().split("/") if part]
    broad_sections = {"noticias", "news", "tendencias", "trending", "latest",
                      "destacado-1", "general", "actualidad"}
    if len(path_parts) == 1 and path_parts[0] in broad_sections:
        return False
    # Require at least two distinct article-like links; one incidental link is
    # insufficient evidence that this is a functioning news category.
    # Generic navigation pages can contain article cards too. Do not treat
    # /home/, /careers/, /crime/ or an individual story as a verified section.
    path = urlsplit(url).path.rstrip("/").lower()
    segments = [part for part in path.split("/") if part]
    if not segments or segments[-1] in ("home", "careers", "crime", "privacy", "about", "contact"):
        return False
    if segments[-1].endswith((".html", ".htm", ".php")) or re.search(r"\\d{6,}", segments[-1]):
        return False
    return len(links) >= 2


DISCOVERY_BLOCKED_HOSTS = (
    "wikipedia.org", "wikimedia.org", "bing.com", "google.com",
    "youtube.com", "facebook.com", "instagram.com", "tiktok.com",
    "pinterest.com", "monica.im", "monicahq.com",
    "soundcloud.com", "bandcamp.com", "dailymotion.com"
)
DISCOVERY_GENERIC_WORDS = {
    "viral", "video", "videos", "scandal", "news", "latest", "breaking",
    "leaked", "leak", "clip", "clips", "of", "the", "and", "de", "la"
}

def publisher_candidate(url, keyword="", title=""):
    """Reject navigational/search results and unrelated name collisions."""
    from urllib.parse import urlsplit
    from html import unescape
    if not safe_public_url(url):
        return False
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if any(host == bad or host.endswith("." + bad) for bad in DISCOVERY_BLOCKED_HOSTS):
        return False
    path = parsed.path.lower().strip("/")
    if not path or path in ("login", "signup", "video", "videos", "search"):
        return False
    # Section paths are valid for section checks; article-only filtering
    # is performed by the discovery caller.
    if any(x in path for x in ("/login", "/signup", "/privacy", "/terms", "/search/")):
        return False
    tokens = [t for t in re.findall(r"[^\W_]+", keyword.casefold(), re.UNICODE)
              if len(t) > 2 and t not in DISCOVERY_GENERIC_WORDS]
    if tokens:
        haystack = (unescape(title) + " " + urllib.parse.unquote(parsed.path)).casefold()
        # Require the named subject in the headline itself, not merely
        # unrelated names found in an article URL or generic product term.
        headline = unescape(title).casefold()
        unique_tokens = list(dict.fromkeys(tokens))
        if len(unique_tokens) >= 2:
            headline_hits = sum(bool(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", headline)) for t in unique_tokens[:2])
            if headline_hits < 2:
                return False
            if len(unique_tokens) >= 3 and not all(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", headline) for t in unique_tokens[:3]):
                return False
        # A named keyword must actually occur in the result, not just a
        # generic "viral video" search result.
        # A search hit must mention the named subject, not merely a generic
        # word such as video; tolerate one noisy modifier in long queries.
        unique_tokens = list(dict.fromkeys(tokens))
        hits = sum(bool(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", haystack)) for t in unique_tokens)
        required = 2 if len(unique_tokens) >= 2 else 1
        if hits < required:
            return False
    return True


def discover_keyword(keyword):
    # Every incoming keyword is a discovery request, not a news filter.
    # Keep publisher/category feeds so later cycles monitor the entire section.
    from urllib.parse import urlsplit, urlunsplit
    from html import unescape
    registry = read_json(SOURCES, [])
    if not isinstance(registry, list):
        registry = []
    existing = {e.get("feed") for e in registry if isinstance(e, dict) and e.get("feed")}
    known_pages = {e.get("article") for e in registry if isinstance(e, dict) and e.get("article")}
    before_sites = {e.get("site") for e in registry if isinstance(e, dict) and e.get("site")}
    before_sections = {e.get("category_url") for e in registry if isinstance(e, dict) and e.get("category_url")}
    # Search both exact phrase and name-focused variants. Search RSS may
    # return only navigation pages for quoted phrases.
    queries = [keyword]
    name_terms = [t for t in re.findall(r"[^\W_]+", keyword, re.UNICODE)
                  if t.casefold() not in DISCOVERY_GENERIC_WORDS]
    # Deduplicate repeated names and search the core subject separately from
    # noisy modifiers or misspellings (e.g. repeated names in video queries).
    unique_terms = list(dict.fromkeys(name_terms))
    if unique_terms:
        queries.append(" ".join(unique_terms) + " news")
        if len(unique_terms) >= 2:
            queries.append(" ".join(unique_terms[:2]) + " news")
    candidates = []
    seen_results = set()
    # Google News RSS is the primary, no-key news search provider.
    discovery_counts = {"google_links_unresolved": 0, "publisher_rejected": 0, "article_fetch_failed": 0, "section_rejected": 0}
    # Bing RSS remains a fallback when Google yields no usable publisher URLs.
    from urllib.request import Request, urlopen
    def publisher_link(link):
        if not safe_public_url(link):
            return ""
        host = (urlsplit(link).hostname or "").lower()
        if host in ("news.google.com", "www.google.com", "google.com"):
            try:
                req = Request(link, headers={"User-Agent": "Mozilla/5.0"})
                with urlopen(req, timeout=12) as response:
                    resolved = response.geturl()
                if safe_public_url(resolved) and "google.com" not in (urlsplit(resolved).hostname or ""):
                    return resolved
            except Exception as exc:
                print("Google publisher URL resolution failed:", type(exc).__name__)
            # Modern Google News RSS IDs are opaque; a normal HTTP redirect
            # often stays on Google. Resolve using the maintained decoder.
            try:
                from gnews_decoder import decode
                decoded = decode(link)
                if isinstance(decoded, str) and safe_public_url(decoded):
                    decoded_host = (urlsplit(decoded).hostname or "").lower()
                    if decoded_host != "google.com" and not decoded_host.endswith(".google.com"):
                        return decoded
            except Exception as exc:
                print("Google News decoder failed:", type(exc).__name__, str(exc)[:100])
            discovery_counts["google_links_unresolved"] += 1
            return ""
        return link
    # Discover across the languages already supported by the global monitor.
    # One search per distinct language/edition avoids an unbounded country x query
    # explosion. Country editions with the same language are rotated by coverage.
    # Search the full keyword in each edition; add name-focused searches in English.
    edition_overrides = {"zh": "TW:zh-Hant", "pt": "BR:pt-419",
                         "es": "MX:es-419", "en": "US:en",
                         "ar": "SA:ar", "hi": "IN:hi", "bn": "BD:bn",
                         "id": "ID:id", "ur": "PK:ur"}
    language_regions = {}
    for country, language in REGIONS.items():
        language_regions.setdefault(language, country)
    # Add Urdu explicitly: Pakistan was previously configured as English only.
    language_regions["ur"] = "PK"
    locale_queries = [(query, "en", "US", "US:en") for query in dict.fromkeys(queries)]
    for language, country in language_regions.items():
        if language == "en":
            continue
        edition = edition_overrides.get(language, country + ":" + language)
        locale_queries.append((keyword, language, country, edition))
    # Search major additional English-language editions and Spanish/Portuguese
    # markets where the same person may be covered by different local publishers.
    for country, language, edition in [
        ("IN", "en", "IN:en"), ("GB", "en", "GB:en"),
        ("AU", "en", "AU:en"), ("NG", "en", "NG:en"),
        ("AR", "es-419", "AR:es-419"), ("ES", "es", "ES:es"),
        ("BR", "pt-BR", "BR:pt-419"), ("PT", "pt-PT", "PT:pt-150"),
    ]:
        locale_queries.append((keyword, language, country, edition))
    discovery_counts["search_items"] = 0
    discovery_counts["resolved_links"] = 0
    for query, lang, region, edition in dict.fromkeys(locale_queries):
        for provider in (("google", "bing") if lang == "en" else ("google",)):
            try:
                if provider == "google":
                    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
                        {"q": query, "hl": lang, "gl": region, "ceid": edition})
                else:
                    url = "https://www.bing.com/search?" + urllib.parse.urlencode(
                        {"q": query, "format": "rss", "count": "50"})
                root = ET.fromstring(download(url))
                accepted_before = len(candidates)
                discovery_counts["search_items"] += len(root.findall(".//item"))
                for item in root.findall(".//item")[:50]:
                    raw_link = unescape((item.findtext("link") or "").strip())
                    title = unescape((item.findtext("title") or "").strip())
                    link = publisher_link(raw_link)
                    if link:
                        discovery_counts["resolved_links"] += 1
                    if link and link not in seen_results and publisher_candidate(link, keyword, title) and urlsplit(link).path.strip("/").lower() not in ("news", "entertainment", "celebrity"):
                        seen_results.add(link)
                        candidates.append((link, title))
                    elif link:
                        discovery_counts["publisher_rejected"] += 1
                print("Discovery provider:", provider, "locale:", edition, "query:", query, "new candidates:", len(candidates) - accepted_before)
                # Continue to the other provider: one valid result must not stop discovery.
            except Exception as exc:
                print(provider, "search unavailable:", type(exc).__name__, str(exc)[:100])

    added = 0
    checked = set()
    rejected = 0
    for link, title in candidates:
        if not publisher_candidate(link, keyword, title):
            rejected += 1
            continue
        parsed = urlsplit(link)
        home = parsed.scheme + "://" + parsed.netloc + "/"
        # Search results can contain multiple articles from one publisher;
        # inspect article pages for category links, not just the home page.
        article_key = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
        if article_key in checked:
            continue
        checked.add(article_key)
        pages = [link]
        try:
            html = download(link).decode("utf-8", errors="replace")[:350000]
            # Skip dated stale stories and undated biography/profile pages.
            # These are not evidence of current video news.
            from bs4 import BeautifulSoup
            import trafilatura
            metadata = trafilatura.extract_metadata(html, default_url=link)
            if not metadata or not metadata.date:
                discovery_counts.setdefault("undated_rejected", 0)
                discovery_counts["undated_rejected"] += 1
                rejected += 1
                continue
            # Recheck the publisher page itself: search snippets can name a different person.
            if not publisher_candidate(link, keyword, metadata.title or ""):
                discovery_counts.setdefault("article_identity_rejected", 0)
                discovery_counts["article_identity_rejected"] += 1
                rejected += 1
                continue
            published = datetime.fromisoformat(str(metadata.date).replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            if not datetime.now(timezone.utc) - timedelta(days=30) <= published.astimezone(timezone.utc) <= datetime.now(timezone.utc) + timedelta(days=1):
                discovery_counts.setdefault("stale_rejected", 0)
                discovery_counts["stale_rejected"] += 1
                rejected += 1
                continue
            if re.search(r"\b(video|videos|clip|clips)\b", keyword, re.I):
                page_title = (metadata.title or title or "").casefold()
                if not any(word in page_title or word in link.casefold() for word in ("video", "clip", "footage", "watch", "viral")):
                    discovery_counts.setdefault("nonvideo_rejected", 0)
                    discovery_counts["nonvideo_rejected"] += 1
                    rejected += 1
                    continue
            pages.extend(find_article_sections(link, html))
        except Exception as exc:
            discovery_counts["article_fetch_failed"] += 1
            print("Category discovery error:", type(exc).__name__)
            rejected += 1
            continue  # Never save an article whose content/date could not be checked.
        # Only verified section candidates; do not substitute the homepage.
        category = ""
        verified_sections = []
        for page in pages[1:]:
            try:
                section_html = download(page)[:250000]
                if (publisher_candidate(page) and valid_news_section(page, section_html)
                        and section_belongs_to_article(link, page, section_html)):
                    verified_sections.append(page)
            except Exception as exc:
                print("Section validation error:", type(exc).__name__)
        if verified_sections:
            category = max(verified_sections, key=lambda page: section_specificity(link, page))
        if not category:
            discovery_counts["section_rejected"] += 1
        # Keep the actual article and discovered category even when no RSS exists.
        # Feed discovery can be retried later; a missing feed must not erase the site.
        if article_key not in known_pages and len(registry) < MAX_SOURCES:
            registry.append({"site": parsed.netloc, "article": article_key,
                             "category_url": category, "site_url": home, "feed": None,
                             "status": "pending_feed" if category else "pending_site",
                             "seed": keyword,
                             "added_at": datetime.now(timezone.utc).isoformat()})
            known_pages.add(article_key)
        # Repair previously saved article entries that lacked a section.
        if category:
            for entry in registry:
                if (isinstance(entry, dict) and entry.get("article") == article_key
                        and entry.get("status") != "pending_review"
                        and not entry.get("category_url")):
                    entry["category_url"] = category
                    if entry.get("status") in ("pending_category", "pending_site", "pending_feed"):
                        entry["status"] = "pending_feed"
        # Keep publisher homepage only as metadata, never as monitoring fallback.
        for entry in registry:
            if isinstance(entry, dict) and entry.get("article") == article_key:
                entry.setdefault("site_url", home)
                if not entry.get("category_url") and entry.get("status") in (
                        "pending_category", "pending_feed"):
                    entry["status"] = "pending_site"
        # Direct publisher/section monitoring is the primary method.
        # Do not crawl or save unrelated site-wide RSS feeds.
        if len(registry) >= MAX_SOURCES:
            break
    # Backfill metadata on old RSS-less sources, but do not monitor homepages.
    for entry in registry:
        if not isinstance(entry, dict) or entry.get("feed"):
            continue
        if not entry.get("site_url") and entry.get("article"):
            from urllib.parse import urlsplit
            parsed_old = urlsplit(entry["article"])
            if parsed_old.scheme in ("https", "http") and parsed_old.netloc:
                entry["site_url"] = parsed_old.scheme + "://" + parsed_old.netloc + "/"
        if (not entry.get("category_url") and entry.get("site_url")
                and entry.get("status") != "pending_review"):
            entry["status"] = "pending_site"  # discovery pending, not monitored
    # Discard previously admitted search engines, encyclopedias and software
    # landing pages. They are not reliable news publisher sources.
    registry = [entry for entry in registry if isinstance(entry, dict)
                and publisher_candidate(entry.get("article") or entry.get("category_url") or
                                        entry.get("site_url") or entry.get("feed") or "")]
    registry = prioritize_sources(registry)
    save_json(SOURCES, registry)
    print("Discovery diagnostics:", json.dumps({"keyword": keyword, "accepted_articles": len(checked), **discovery_counts}))
    sites = {e.get("site") for e in registry if isinstance(e, dict) and e.get("site")}
    sections = {e.get("category_url") for e in registry if isinstance(e, dict) and e.get("category_url")}
    return {"feeds_added": added, "checked": len(checked), "rejected": rejected,
            "new_sites": len(sites - before_sites),
            "new_sections": len(sections - before_sections),
            "total_sites": len(sites), "total_sections": len(sections),
            "unresolved": sum(1 for e in registry if isinstance(e, dict)
                              and e.get("seed") == keyword and not e.get("category_url")
                              and not e.get("feed"))}

def run_commands():
    state = read_json(STATE, {"offset": 0, "recent_keywords": {}})
    if not isinstance(state, dict):
        state = {"offset": 0, "recent_keywords": {}}
    offset = int(state.get("offset", 0))
    recent = state.get("recent_keywords", {})
    if not isinstance(recent, dict):
        recent = {}
    now = time.time()
    recent = {k: v for k, v in recent.items()
              if isinstance(v, (int, float)) and 0 <= now - v < 900}

    try:
        result = telegram(
            "getUpdates",
            {
                "offset": offset,
                "timeout": 0,
                "limit": 100,
                "allowed_updates": json.dumps(
                    ["message"]
                )
            }
        )

        if not result.get("ok"):
            print(
                "Telegram updates failed:",
                result
            )
            return

    except Exception as exc:
        print("Command error:", exc)
        return

    for update in result.get("result", []):
        next_offset = (
            int(update["update_id"]) + 1
        )

        message = update.get(
            "message", {}
        )
        chat_id = str(
            message.get(
                "chat", {}
            ).get("id", "")
        )

        if chat_id == str(CHAT_ID):
            command = (
                (message.get("text") or "")
                .strip()
                .split(" ", 1)[0]
                .split("@")[0]
                .lower()
            )

            if command in {"/twenty", "/20"}:
                report()
            elif not command.startswith("/"):
                keyword = (message.get("text") or "").strip()
                if 2 <= len(keyword) <= 100 and len(keyword.splitlines()) == 1:
                    key = normalize(keyword)
                    # A new Telegram message is an explicit discovery request,
                    # even if its text matches a recent keyword.
                    stats = discover_keyword(keyword)
                    recent[key] = time.time()
                    sent = send(f"Checked {stats['checked']} articles for: {keyword}. "
                                f"Rejected unrelated results: {stats['rejected']}. "
                                f"New sites: {stats['new_sites']}; new sections: "
                                f"{stats['new_sections']}; new RSS: {stats['feeds_added']}. "
                                f"Total saved sites: {stats['total_sites']}; "
                                f"total saved sections: {stats['total_sections']}. "
                                f"Keyword entries without section/feed: {stats['unresolved']}.")
                    print("Keyword processed:", keyword, "Telegram reply sent:", bool(sent))
                else:
                    send("Send one name or keyword (2–100 characters).")

        offset = max(
            offset, next_offset
        )

    save_json(STATE, {"offset": offset, "recent_keywords": recent})

    print("Command offset:", offset)

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        assert callable(fetch_saved_category_pages)
        assert publisher_candidate("https://example.com/music/olivia-rodrigo-new-song", "OLIVIA RODRIGO VIDEO", "Olivia Rodrigo new video")
        assert not publisher_candidate("https://en.wikipedia.org/wiki/Monika")
        assert not publisher_candidate("https://www.kristv.com/", "KRIS LAWRENCE SCANDAL VIDEO")
        assert publisher_candidate("https://example.com/entertainment/kris-lawrence-story", "KRIS LAWRENCE SCANDAL VIDEO", "Kris Lawrence scandal video")
        assert source_score({"site":"example.com", "category_url":"https://example.com/news/"})[0] > source_score({"site":"example.com"})[0]
        assert len(prioritize_sources([{"feed":"https://example.com/rss","status":"verified_feed"},{"feed":"https://example.com/rss","status":"verified_feed"}])) == 1
        assert "CN" in REGIONS and "BR" in REGIONS and "ZA" in REGIONS
        assert not acceptable("private intimate video leak")
        assert len(SELECTED_KEYWORDS) == 19
        assert "HTTPError" in open(__file__, encoding="utf-8").read()
        assert safe_public_url("https://example.com/news")
        assert not safe_public_url("http://127.0.0.1/")
        assert adult_relevant("OnlyFans creator controversy")
        assert adult_relevant("Adult creator trending news")
        assert not adult_relevant("Football viral video scandal")
        assert acceptable("Football viral video scandal")
        assert short_topic("Monika Kabir viral video - News")
        assert not safe_public_url(None or "")
        assert "for item in distinct_items(batch):" in open(__file__, encoding="utf-8").read()
        assert len(rank([{"keyword": "Monika Kabir viral video", "code": "BD", "source": "News", "published": "2026-12-24T00:00:00+00:00"}])) == 1
        print("Self-test passed")
        sys.exit(0)
    if not TOKEN or not CHAT_ID:
        sys.exit(
            "Missing TELEGRAM_BOT_TOKEN "
            "or TELEGRAM_CHAT_ID"
        )

    if "--commands" in sys.argv:
        run_commands()
    else:
        run_news()
