# 새 클로드 소식 찾기: Anthropic·Claude 공식 발표 + 해커뉴스 인기글을 모아 처음 본 것만 inbox.md에 적는다.
# 사용: python check.py            (새 소식만 출력·기록)
#       python check.py --days 7   (첫 실행 때 최근 7일 것은 새 소식으로 보여 줌)
import json, os, re, sys, html, time, gzip, urllib.request, urllib.parse, email.utils, datetime as dt
from pathlib import Path
import defusedxml.ElementTree as ET

HERE = Path(__file__).parent
SEEN = HERE / "seen.json"
INBOX = HERE / "inbox.md"
UA = {"User-Agent": "Mozilla/5.0 (newsdesk)"}
KST = dt.timezone(dt.timedelta(hours=9))

CATEGORY_SLUGS = {"announcements", "features", "security", "product", "research",
                  "policy", "societal-impacts", "economic-research", "events", "news"}
HN_WORDS = re.compile(r"\b(Anthropic|Claude|Opus|Sonnet|Haiku|Fable|Mythos)\b", re.I)


def get(url):
    headers = dict(UA)
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):  # GitHub Actions 안에서는 한도가 넉넉해짐
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        b = r.read()
    if b[:2] == bytes([0x1F, 0x8B]):  # gzip로 압축돼 온 경우
        b = gzip.decompress(b)
    return b.decode("utf-8", "replace")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def rss(source, url):  # 지금은 안 씀 (OpenAI·Google 소식은 뺌, 2026-12-07)
    root = ET.fromstring(get(url))
    out = []
    for it in root.iter("item"):
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate")
        when = email.utils.parsedate_to_datetime(pub).astimezone(KST) if pub else None
        out.append(dict(source=source, id=link, link=link, title=clean(it.findtext("title")),
                        summary=clean(it.findtext("description"))[:300], when=when))
    return out


def anthropic():
    h = get("https://www.anthropic.com/news")
    seen, out = {}, []
    for m in re.finditer(r'<a[^>]*href="/news/([a-z0-9-]+)"[^>]*>(.*?)</a>', h, re.S):
        slug = m.group(1)
        if slug in CATEGORY_SLUGS:
            continue
        parts = [clean(p) for p in re.findall(r"<(?:h\d|p|span)[^>]*>(.*?)</(?:h\d|p|span)>", m.group(2), re.S)]
        parts = [p for p in parts if p] or [clean(m.group(2))]
        d = seen.setdefault(slug, dict(source="Anthropic", id="anthropic:" + slug,
                                       link="https://www.anthropic.com/news/" + slug,
                                       title="", summary="", when=None))
        if not d["title"]:
            d["title"] = parts[0]
            if len(parts) > 1:
                d["summary"] = parts[1][:300]
        elif not d["summary"] and parts[0] != d["title"]:
            d["summary"] = parts[0][:300]
        if d not in out:
            out.append(d)
    return out


MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def date_en(s):  # "Dec 4, 2026"
    m = re.match(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{4})", s or "")
    return dt.datetime(int(m[3]), MON[m[1]], int(m[2]), 12, tzinfo=KST) if m else None


def claude_changelog():
    """claude.com/changelog: 앱·플랫폼 기능 업데이트"""
    h = get("https://claude.com/changelog")
    out = []
    for m in re.finditer(r'postDate[^>]*>([^<]+)</span><h2[^>]*><a href="(/changelog/[^"]+)">(.*?)</a></h2>'
                         r'(?:<div[^>]*summary[^>]*>(.*?)</div>)?', h, re.S):
        out.append(dict(source="Claude 업데이트", id="cl:" + m[2], link="https://claude.com" + m[2],
                        title=clean(m[3]), summary=clean(m[4])[:300], when=date_en(m[1])))
    return out


def claude_blog():
    """claude.com/resources/articles: 클로드 블로그 글"""
    h = get("https://claude.com/resources/articles").replace('\\"', '"')
    out, ids = [], set()
    for m in re.finditer(r'"_id":"([^"]+)","_type":"blogPost","slug":(null|"[^"]*"),(?:(?!"_type").)*?'
                         r'"externalUrl":(null|"[^"]*"),"date":"([\d-]+)"(?:(?!"_type").)*?'
                         r'"title":"((?:[^"\\]|\\.)*)","excerpt":"((?:[^"\\]|\\.)*)"', h, re.S):
        if m[1] in ids:
            continue
        ids.add(m[1])
        link = m[3].strip('"') if m[3] != "null" else f"https://claude.com/blog/{m[2].strip(chr(34))}"
        y, mo, d = map(int, m[4].split("-"))
        out.append(dict(source="Claude 블로그", id="blog:" + m[1], link=link, title=clean(m[5]),
                        summary=clean(m[6])[:300], when=dt.datetime(y, mo, d, 12, tzinfo=KST)))
    return out


def claude_code():
    """Claude Code CHANGELOG: 버전마다 새로 추가된 기능(Added)만"""
    t = get("https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md")
    out = []
    for m in list(re.finditer(r"^## (\S+)\n(.*?)(?=^## |\Z)", t, re.S | re.M))[:30]:
        added = [l[2:].strip() for l in m[2].splitlines() if l.startswith("- Added")]
        if not added:
            continue
        out.append(dict(source="Claude Code", id="cc:" + m[1],
                        link="https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md",
                        title=f"Claude Code {m[1]} 새 기능 {len(added)}개", added=len(added),
                        summary=" / ".join(added)[:600], when=None))
    return out


def hn_search(query_args):
    url = "https://hn.algolia.com/api/v1/search?tags=story&hitsPerPage=100&" + query_args
    return json.loads(get(url))["hits"]


def hn_item(h, kind):
    link = h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"
    return dict(source=f"Hacker News {h['points']}점", kind=kind, points=h["points"],
                id="hn:" + h["objectID"], link=link, title=h["title"],
                summary=f"토론: https://news.ycombinator.com/item?id={h['objectID']}",
                when=dt.datetime.fromtimestamp(h["created_at_i"], KST))


CASE_WORDS = re.compile(r"(I built|I made|we built|I shipped|built with|vibe ?cod|MRR|revenue|\$\d+[kK]?\b|"
                        r"without (knowing how to )?cod|non-?developer|no-?code)", re.I)
AI_WORDS = re.compile(r"\b(AI|LLM|Claude|GPT|ChatGPT|agent|vibe)\b", re.I)


def hackernews():
    """클로드 이름이 들어간 인기 글 + AI로 만든·번 사례"""
    since = int(time.time()) - 2 * 86400
    out, ids = [], set()
    for h in hn_search(f"numericFilters=points>150,created_at_i>{since}"):
        if HN_WORDS.search(h.get("title") or ""):
            out.append(hn_item(h, "클로드"))
            ids.add(h["objectID"])
    for q in ["built with Claude", "vibe coding", "Claude Code", "I built AI", "MRR AI"]:
        for h in hn_search(f"query={urllib.parse.quote(q)}&numericFilters=points>100,created_at_i>{since}"):
            t = h.get("title") or ""
            if h["objectID"] not in ids and CASE_WORDS.search(t) and AI_WORDS.search(t):
                out.append(hn_item(h, "사례"))
                ids.add(h["objectID"])
    return out


TOOL_WORDS = re.compile(r"\b(claude|mcp|skills?|agents?|anthropic)\b", re.I)
# 비개발자가 클로드로 눈에 보이는 결과를 만들거나 손해를 막는 도구만 남김 (2026-12-07 사용자: 쓸모없는 건 패스)
USEFUL = re.compile(r"(game|film|video|movie|reel|animat|3D|blender|pixel|\bart\b|design|website|web page|"
                    r"slides?|presentation|music|sound|image|photo|draw|sketch|house|sticker|privacy|"
                    r"data brokers?|SEO|marketing|instagram|youtube|tiktok|notion|excel|spreadsheet|pdf|"
                    r"resume|invoice|shop|store)", re.I)
DEV = re.compile(r"(typecheck|filesystem|\bSDK\b|\blint|refactor|clean(s)? up|project management|"
                 r"software teams|in Rust|pure-Rust|faster tool calls|gateway|self-host|robotics|sim2real|"
                 r"kubernetes|database|postgres|benchmark|compiler|downloader|pytrends|coding agent harness)", re.I)
FOREIGN = re.compile(r"([぀-ヿ一-鿿]|ção|ões|\bSeu\b|Grátis|\bpara\b|\bdel\b)")


def useful_tool(text):
    return bool(USEFUL.search(text)) and not DEV.search(text) and not FOREIGN.search(text)


def github_tools():
    """최근 2주 안에 만들어져 별 300개를 넘은, 클로드와 함께 쓰는 도구 저장소"""
    since = (dt.date.today() - dt.timedelta(days=14)).isoformat()
    out = []
    for q in [f"claude created:>{since} stars:>300", f"mcp created:>{since} stars:>300",
              f"skill agent created:>{since} stars:>300"]:
        url = ("https://api.github.com/search/repositories?sort=stars&per_page=30&q="
               + urllib.parse.quote(q))
        for r in json.loads(get(url)).get("items", []):
            text = " ".join([r["full_name"], r.get("description") or "", " ".join(r.get("topics") or [])])
            if not TOOL_WORDS.search(text) or not useful_tool(text) or any(o["id"] == "gh:" + r["full_name"] for o in out):
                continue
            out.append(dict(source=f"GitHub ★{r['stargazers_count']}", kind="도구",
                            stars=r["stargazers_count"], id="gh:" + r["full_name"], link=r["html_url"],
                            title=r["full_name"], summary=(r.get("description") or "")[:300],
                            when=dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).astimezone(KST)))
    return out


SKIP = re.compile(r"(enterprise|admin|owners?\b|organization|team plans?|compliance|HIPAA|SSO|"
                  r"AWS|Bedrock|Vertex|Foundry|Terraform|on premises|retired|retire|sensitivity label|"
                  r"inference hooks|business value)", re.I)


def suspicious_owner(login):
    """가짜 별 저장소 흔한 모양: 만든 지 90일 안 된 계정, 팔로워 10명 미만"""
    try:
        u = json.loads(get(f"https://api.github.com/users/{login}"))
    except Exception:
        return False
    if u.get("type") == "Organization":
        return False
    age = (dt.datetime.now(dt.timezone.utc)
           - dt.datetime.fromisoformat(u["created_at"].replace("Z", "+00:00"))).days
    return age < 90 and u.get("followers", 0) < 10


def vet_tool(it):
    """저장소가 실제로 괜찮은지 숫자로 확인: 참여자, 커밋, 이슈, 계정 나이, 해커뉴스 소개"""
    full = it["title"]
    owner = full.split("/")[0]
    try:
        contrib = len(json.loads(get(f"https://api.github.com/repos/{full}/contributors?per_page=100")))
        commits = len(json.loads(get(f"https://api.github.com/repos/{full}/commits?per_page=100")))
        issues = json.loads(get("https://api.github.com/search/issues?q="
                                + urllib.parse.quote(f"repo:{full} type:issue")))["total_count"]
        u = json.loads(get(f"https://api.github.com/users/{owner}"))
        age = (dt.datetime.now(dt.timezone.utc)
               - dt.datetime.fromisoformat(u["created_at"].replace("Z", "+00:00"))).days
        hn = [h for h in hn_search("restrictSearchableAttributes=url&query="
                                   + urllib.parse.quote(f'"github.com/{full}"'))
              if full.lower() in (h.get("url") or "").lower()]
        hn_pts = max([h.get("points") or 0 for h in hn], default=0)
    except Exception as e:
        it["summary"] += f"\n  검증 실패: {e}"
        return False
    org = u.get("type") == "Organization"
    trusted = (contrib >= 3 or commits >= 30) and (org or age >= 180) or hn_pts >= 100
    it["summary"] += (f"\n  검증: 참여자 {contrib}명, 커밋 {commits}{'+' if commits == 100 else ''}개, "
                      f"이슈 {issues}개, 계정 {age // 30}개월, 해커뉴스 {hn_pts}점"
                      f" → {'믿을 만함' if trusted else '직접 확인 필요'}")
    return trusted


def important(it):
    """휴대폰으로 바로 알릴 만큼 중요한가 (단어 기준이라 완벽하지 않음)"""
    text = it["title"] + " " + it.get("summary", "")
    kind = it.get("kind")
    if kind == "도구":
        if suspicious_owner(it["title"].split("/")[0]):
            it["suspect"] = True  # 가짜 별 의심: 목록에도 남기지 않음
            return False
        trusted = vet_tool(it)
        return trusted and it.get("stars", 0) >= 500
    if kind == "사례":
        return it.get("points", 0) >= 200
    if kind == "클로드":  # 해커뉴스
        return it.get("points", 0) >= 500
    if it["source"] == "Claude Code":
        return it.get("added", 0) >= 6
    if re.search(r"\b(Opus|Sonnet|Haiku|Fable|Mythos)\b", it["title"]) and not SKIP.search(it["title"]):
        return True
    return not SKIP.search(text)


def notify(new):
    """NTFY_TOPIC 환경변수가 있으면 중요한 소식만 휴대폰으로 알림 (여러 건은 하나로 묶음)"""
    topic = os.environ.get("NTFY_TOPIC")
    top = [it for it in new if it["important"]]
    if not topic or not top:
        return
    body = "\n\n".join(f"[{it['source']}] {it['title']}\n{it['link']}" for it in top[:8])
    title = f"클로디언 뉴스 {len(top)}건" if len(top) > 1 else top[0]["title"][:80]
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"),
                                 headers={"Title": title.encode("utf-8"), "Tags": "newspaper"})
    urllib.request.urlopen(req, timeout=30)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else None
    seen = json.loads(SEEN.read_text(encoding="utf-8")) if SEEN.exists() else {}
    first_run = not seen
    now = dt.datetime.now(KST)
    items, errors = [], []
    jobs = [("Anthropic", anthropic), ("Claude 업데이트", claude_changelog), ("Claude 블로그", claude_blog),
            ("Claude Code", claude_code), ("Hacker News", hackernews), ("GitHub", github_tools)]
    for name, fn in jobs:
        try:
            items += fn()
        except Exception as e:
            errors.append(f"{name}: {e}")

    new = []
    for it in items:
        if it["id"] in seen:
            continue
        seen[it["id"]] = now.isoformat(timespec="minutes")
        recent = it["when"] is None or days is None or (now - it["when"]).days < days
        if first_run and (days is None or not recent or it["when"] is None):
            continue  # 첫 실행: 예전 글은 본 것으로만 기록
        if not first_run and it["when"] and (now - it["when"]).days > 3 and it.get("kind") != "도구":
            continue  # 페이지에 예전 글이 다시 섞여 나온 경우 (블로그 추천 글 등)
        it["important"] = important(it)
        if it.get("suspect"):
            continue
        new.append(it)

    SEEN.write_text(json.dumps(seen, ensure_ascii=False, indent=0), encoding="utf-8")
    new.sort(key=lambda x: (not x["important"], -(x["when"] or now).timestamp()))
    if new:
        lines = [f"\n## {now:%Y-%m-%d %H:%M} 확인 — 새 소식 {len(new)}건\n"]
        for it in new:
            w = f"{it['when']:%m-%d %H:%M}" if it["when"] else "날짜 없음(처음 본 시각 기준)"
            star = "⭐ " if it["important"] else ""
            lines.append(f"- [ ] {star}**{it['title']}** — {it['source']}, {w}\n  {it['link']}\n"
                         + (f"  > {it['summary']}\n" if it["summary"] else ""))
        with INBOX.open("a", encoding="utf-8") as f:
            f.write("".join(lines))
    print(f"새 소식 {len(new)}건 (중요 {sum(i['important'] for i in new)}건) / 확인한 글 {len(items)}건")
    for it in new:
        print(f"- {'⭐' if it['important'] else '  '} [{it['source']}] {it['title']}\n    {it['link']}")
    for e in errors:
        print("오류:", e)
    try:
        notify(new)
    except Exception as e:
        print("알림 오류:", e)
    if errors and os.environ.get("NTFY_TOPIC") and now.hour == 9 and now.minute < 15:  # 실패 알림은 하루 한 번만
        try:
            urllib.request.urlopen(urllib.request.Request(
                f"https://ntfy.sh/{os.environ['NTFY_TOPIC']}", data="\n".join(errors).encode("utf-8"),
                headers={"Title": "클로디언 뉴스 확인 실패", "Priority": "low"}), timeout=30)
        except Exception:
            pass


if __name__ == "__main__":
    main()
