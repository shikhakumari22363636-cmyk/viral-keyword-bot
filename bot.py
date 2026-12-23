import os, re, json, time, hashlib, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","")
CHAT_ID=os.getenv("TELEGRAM_CHAT_ID","")
SEEN=Path("seen.json")
BATCH=Path("latest_batch.json")
STATE=Path("command_state.json")
COUNTRIES={
"IN":"India","US":"United States","GB":"United Kingdom","CA":"Canada",
"AU":"Australia","NZ":"New Zealand","BD":"Bangladesh","PK":"Pakistan",
"NP":"Nepal","LK":"Sri Lanka","ID":"Indonesia","MY":"Malaysia",
"SG":"Singapore","PH":"Philippines","TH":"Thailand","VN":"Vietnam",
"JP":"Japan","KR":"South Korea","TW":"Taiwan","HK":"Hong Kong",
"BR":"Brazil","MX":"Mexico","AR":"Argentina","CO":"Colombia",
"CL":"Chile","PE":"Peru","FR":"France","DE":"Germany","IT":"Italy",
"ES":"Spain","PT":"Portugal","NL":"Netherlands","BE":"Belgium",
"CH":"Switzerland","AT":"Austria","SE":"Sweden","NO":"Norway",
"DK":"Denmark","FI":"Finland","PL":"Poland","TR":"Turkey",
"GR":"Greece","UA":"Ukraine","RO":"Romania","IE":"Ireland",
"IL":"Israel","SA":"Saudi Arabia","AE":"UAE","EG":"Egypt",
"ZA":"South Africa","NG":"Nigeria","KE":"Kenya"}
TOPICS=["viral","leaked","leak","scandal","controversy","exposed",
"backlash","viral video","viral clip","वायरल","विवाद","लीक",
"ভাইরাল","বিতর্ক","ফাঁস","炎上","流出","논란","유출","escándalo",
"polémica","vazamento","filtrado","fuite","skandal",
"kontroversi","bocor","ดราม่า","فضيحة","تسريب"]
NEWS_QUERIES=['"viral video" OR "viral clip"',
'scandal OR controversy OR backlash','"leaked video" OR "exposed"']
MAX_PER_COUNTRY=25
MAX_MESSAGES=200

def read_json(path,default):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError): return default

def save_json(path,obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(path)

def download(url,data=None):
    req=urllib.request.Request(url,data=data,headers={"User-Agent":"Mozilla/5.0"})
    with urllib.request.urlopen(req,timeout=30) as r: return r.read()

def telegram(method,params):
    url=f"https://api.telegram.org/bot{TOKEN}/{method}"
    return json.loads(download(url,urllib.parse.urlencode(params).encode()).decode())

def send(text):
    if not TOKEN or not CHAT_ID: return False
    for attempt in range(3):
        try:
            if telegram("sendMessage",{"chat_id":CHAT_ID,"text":text,
                "disable_web_page_preview":"true"}).get("ok"): return True
        except Exception as e: print("Telegram:",e)
        time.sleep(2*(attempt+1))
    return False

def parse_rss(url):
    root=ET.fromstring(download(url)); result=[]
    for item in root.findall(".//item"):
        title=(item.findtext("title") or "").strip()
        desc=(item.findtext("description") or "").strip()
        extras=[(e.text or "").strip() for e in item.iter()
                if e.tag.endswith("news_item_title")]
        if title: result.append({"title":title,"link":(item.findtext("link") or "").strip(),
                                 "context":" ".join([title,desc]+extras)})
    return result

def relevant(text):
    t=text.casefold()
    return any(x.casefold() in t for x in TOPICS)

def fetch_trends(code,country):
    out=[]
    try:
        url="https://trends.google.com/trending/rss?"+urllib.parse.urlencode({"geo":code})
        for item in parse_rss(url):
            if relevant(item["context"]):
                link="https://trends.google.com/trends/explore?"+urllib.parse.urlencode(
                    {"q":item["title"],"geo":code})
                out.append({"country":country,"code":code,"keyword":item["title"],
                            "source":"Google Trends","link":link})
    except Exception as e: print("Trends:",code,e)
    return out

def fetch_news(code,country):
    out=[]
    for q in NEWS_QUERIES:
        url="https://news.google.com/rss/search?"+urllib.parse.urlencode(
            {"q":f"({q}) when:1d","hl":"en","gl":code,"ceid":f"{code}:en"})
        try:
            for item in parse_rss(url)[:20]:
                if relevant(item["context"]):
                    out.append({"country":country,"code":code,
                                "keyword":item["title"],"source":"Google News",
                                "link":item["link"]})
        except Exception as e: print("News:",code,e)
    return out

def collect_country(code,name):
    return (fetch_trends(code,name)+fetch_news(code,name))[:MAX_PER_COUNTRY]

def normalize(s): return re.sub(r"\W+"," ",s.casefold()).strip()

def key_for(item):
    return hashlib.sha256((item["code"]+":"+normalize(item["keyword"])).encode()).hexdigest()

def run_news():
    seen=set(read_json(SEEN,[]))
    results=[]
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures=[pool.submit(collect_country,c,n) for c,n in COUNTRIES.items()]
        for f in as_completed(futures):
            try: results.extend(f.result())
            except Exception as e: print("Collect:",e)
    results.sort(key=lambda x:(x["source"]!="Google Trends",x["country"],x["keyword"]))
    batch=[]
    for item in results:
        if len(batch)>=MAX_MESSAGES: break
        key=key_for(item)
        if key in seen: continue
        msg=(f'🌍 Country: {item["country"]}\n'
             f'🔥 Keyword: {item["keyword"]}\n'
             f'📊 Source: {item["source"]}\n'
             f'🔗 {item["link"]}\n\n'
             'Note: News headlines are not verified social-media virality rankings.')
        if send(msg):
            seen.add(key)
            batch.append(item)
            save_json(SEEN,sorted(seen))
            time.sleep(0.3)
    save_json(BATCH,{"run_at":datetime.now(timezone.utc).isoformat(),
                     "items":batch})
    print("Sent and saved latest batch:",len(batch))

def rank(items):
    groups={}
    for item in items:
        k=normalize(item["keyword"])
        if not k: continue
        groups.setdefault(k,[]).append(item)
    scored=[]
    for group in groups.values():
        countries={x["code"] for x in group}
        sources={x["source"] for x in group}
        score=min(100,25+(35 if "Google Trends" in sources else 0)
                  +8*min(4,len(countries)-1)+3*min(4,len(group)-1))
        best=next((x for x in group if x["source"]=="Google Trends"),group[0])
        scored.append((score,len(countries),best))
    return sorted(scored,key=lambda x:(-x[0],-x[1],x[2]["keyword"].casefold()))[:20]

def report():
    data=read_json(BATCH,{})
    items=data.get("items",[]) if isinstance(data,dict) else []
    if not items:
        send("अभी पिछली 6-hour news run की saved posts नहीं हैं। अगली news run के बाद /twenty भेजें।")
        return
    ranked=rank(items)
    header=(f"🔥 Top {len(ranked)} from latest news batch ({len(items)} posts)\n"
            f"Run: {data.get('run_at','unknown')} UTC\n"
            "⚠️ Viral scores are estimates, NOT Telegram view counts.\n\n")
    chunks=[]; chunk=header
    for i,(score,countries,item) in enumerate(ranked,1):
        entry=(f'{i}. {item["keyword"]}\n'
               f'   Score {score}/100 | {item["country"]} | {item["source"]}\n'
               f'   {item["link"]}\n\n')
        if len(chunk)+len(entry)>3500:
            chunks.append(chunk);chunk=""
        chunk+=entry
    if chunk:chunks.append(chunk)
    for chunk in chunks:send(chunk)

def run_commands():
    state=read_json(STATE,{"offset":0})
    offset=int(state.get("offset",0))
    try:
        result=telegram("getUpdates",{"offset":offset,"timeout":0,"limit":100,
                   "allowed_updates":json.dumps(["message"])})
        if not result.get("ok"):
            print("getUpdates not ok:",result);return
    except Exception as e:
        print("getUpdates failed:",e);return
    for update in result.get("result",[]):
        offset=max(offset,int(update["update_id"])+1)
        message=update.get("message",{})
        if str(message.get("chat",{}).get("id",""))!=str(CHAT_ID):continue
        command=(message.get("text") or "").strip().split(" ",1)[0].split("@")[0].lower()
        if command=="/twenty":report()
    save_json(STATE,{"offset":offset})
    print("Command offset:",offset)

if __name__=="__main__":
    if not TOKEN or not CHAT_ID: sys.exit("Missing Telegram secrets")
    if "--commands" in sys.argv:run_commands()
    else:run_news()
