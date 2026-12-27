"""Independent Korean EIA news briefing; no imports from the tender monitor."""
import argparse
import concurrent.futures
import datetime as dt
import difflib
import html
import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlparse, urlunparse, parse_qsl, urlencode
from zoneinfo import ZoneInfo
import requests

KST = ZoneInfo("Asia/Seoul")
# Existing feed names retain their saved cursors.
QUERIES = {
    "환경영향평가": "\"환경영향평가\" (협의 OR 제도 OR 개정 OR 위반 OR 판결 OR 지침 OR 취소)",
    "전략·소규모평가": "\"전략환경영향평가\" OR \"소규모환경영향평가\"",
    "사후조사": "\"사후환경영향조사\" OR \"환경영향평가\" \"협의내용 관리\"",
    "기후변화영향평가": "\"기후변화영향평가\"",
    "법령·제도": "\"환경영향평가법\" OR (\"환경영향평가\" (입법예고 OR 공포 OR 시행 OR 개정 OR 고시))",
    "환경기준": "(\"환경기준\" OR \"환경정책기본법\" OR \"토양오염우려기준\") (개정 OR 입법예고 OR 공포 OR 시행 OR 강화 OR 완화)",
    "시험·측정": "(\"공정시험기준\" OR \"환경측정\") (기준 개정 OR 고시 OR 지침 OR 입법예고)",
    "대기·수질·소음·악취": "(\"배출허용기준\" OR \"방류수 수질기준\" OR \"소음진동 기준\" OR \"악취 기준\") (개정 OR 고시 OR 입법예고 OR 강화 OR 완화)",
    "생태·보호종": "(\"생태자연도\" OR \"생태·자연도\" OR \"멸종위기 야생생물\" OR \"대체서식지\") (개정 OR 기준 OR 지침 OR 고시 OR 평가)",
    "기후·탄소 산정": "\"기후변화영향평가\" (배출계수 OR 탄소흡수량 OR 시나리오 OR 산정 OR 지침)",
    "평가기법·자료": "\"환경영향평가\" (예측 OR 매뉴얼 OR 가이드라인 OR 작성규정 OR 조사방법)",
    "판례·감사": "\"환경영향평가\" (판결 OR 감사 OR 행정처분 OR 소송 OR 위반)",
    "협의·개발사업": "\"환경영향평가\" (협의 취소 OR 협의 위반 OR 재협의 OR 부실 OR 반려 OR 법원)",
    "공식기관 보도": "(site:me.go.kr OR site:mcee.go.kr OR site:kei.re.kr OR site:eiaa.or.kr) (\"환경영향평가\" OR \"기후변화영향평가\")",
    "관련 법령 개정": "(\"대기환경보전법\" OR \"물환경보전법\" OR \"토양환경보전법\" OR \"소음진동관리법\" OR \"악취방지법\" OR \"자연환경보전법\" OR \"야생생물 보호 및 관리에 관한 법률\" OR \"환경정책기본법\") (입법예고 OR 공포 OR 시행 OR 개정)"
}
LAWS = ["환경영향평가법", "환경정책기본법", "기후위기 대응을 위한 탄소중립ㆍ녹색성장 기본법",
        "대기환경보전법", "물환경보전법", "하수도법", "토양환경보전법", "소음ㆍ진동관리법",
        "악취방지법", "자연환경보전법", "야생생물 보호 및 관리에 관한 법률",
        "습지보전법", "폐기물관리법", "환경보건법", "지하수의 수질보전 등에 관한 규칙"]
# A search match alone is not enough: use conservative title-based relevance.
EIA = re.compile(r"환경영향평가|기후변화영향평가|사후환경영향조사|환경영향(?:평가)?협의")
POLICY = re.compile(r"입법예고|행정예고|개정|제정|공포|시행령|시행규칙|시행\s*(?:예정|일|한다|된다)|고시|지침|매뉴얼|가이드라인|작성규정|제도|평가기법|예측기법|조사방법|산정방법|공정시험기준|기술인력|등록기준|평가업|대행계약|교육|조례|권한\s*이관|평가\s*체계|절차\s*간소화|신속해진다|신속화|합리화|유연성")
ENFORCEMENT = re.compile(r"판결|법원|재판|소송|감사|행정처분|위반|부실|거짓|허위|누락|불법|취소|반려|재협의|협의\s*거부|미이행|불이행|고발|수사|부동의|재검토")
CHANGE = re.compile(r"입법예고|행정예고|개정|제정|공포|고시|신설|폐지|강화|완화|개편|제도화|(?:기준|제도|지침|규정|산정방법|조사방법|평가기법)\s*(?:변경|개선|정비)|기준\s*(?:마련|도입|확정)|지침\s*(?:발간|배포|마련)|매뉴얼\s*(?:발간|배포|마련)")
STANDARDS = re.compile(r"환경기준|토양오염우려기준|토양오염대책기준|공정시험기준|배출허용기준|방류수\s*수질기준|소음[·ㆍ\s]*진동\s*기준|소음\s*기준|진동\s*기준|악취\s*기준|생태[·ㆍ\s]*자연도|멸종위기\s*야생생물|대체서식지|온실가스\s*배출계수|탄소흡수량|기후변화\s*시나리오")
ROUTINE = re.compile(r"주민설명회|주민공람|초안\s*공람|공청회|의견수렴|열람|수주|채용|인사발령|착공|준공|현장\s*방문")
LAW_NEWS = re.compile(r"입법예고|행정예고|법률안|법안|발의|국회\s*통과|본회의\s*통과|개정안|개정|제정|공포|시행(?!령|규칙|계획)")
def law_stage(title):
    # Reports are not confirmation of legal effect.
    if "입법예고" in title:
        return "입법예고 보도"
    if "행정예고" in title:
        return "행정예고 보도"
    if "공포" in title:
        return "공포 보도"
    if re.search(r"시행\s*(?:예정|앞둬|예고)|(?:부터|오는\s*\d+일)\s*시행", title):
        return "시행 예정·관련 보도"
    if re.search(r"시행(?!령|규칙|계획)", title):
        return "시행 관련 보도"
    if re.search(r"국회\s*통과|본회의\s*통과", title):
        return "법안 국회 통과 보도"
    if re.search(r"법률안|개정안|제정안|법안|발의", title):
        return "법안·개정안 보도"
    return "법령 변경 보도"

def classify(title, category):
    compact = norm(title)
    named_law = any(norm(name) in compact for name in LAWS)
    direct = bool(EIA.search(title) or any(x in compact for x in ("환경영향평가","기후변화영향평가","사후환경영향조사")))
    legal = named_law and bool(LAW_NEWS.search(title))
    # Standards must describe a formal/general rule change, not a permit or
    # voluntary agreement for a single project or facility.
    formal_standard = re.search(r"입법예고|행정예고|개정|제정|공포|고시|전국|법정|공정시험기준\s*(?:마련|신설|변경)", title)
    standard = bool(STANDARDS.search(title) and CHANGE.search(title) and formal_standard)
    substantive = bool(POLICY.search(title) or ENFORCEMENT.search(title) or re.search(r"(?:평가|협의)\s*(?:제도|절차|기준|방법)\s*(?:변경|개선|강화|완화)", title))
    if re.search(r"입찰공고|입찰\s*공고|용역업체\s*선정|업체\s*선정|낙찰|수주|채용|인사발령", title) and not (legal or ENFORCEMENT.search(title)):
        return None
    if legal:
        return law_stage(title), 6
    if ROUTINE.search(title) and not (ENFORCEMENT.search(title) or (POLICY.search(title) and CHANGE.search(title) and (direct or standard))):
        return None
    if direct and substantive:
        if re.search(r"입법예고|행정예고|공포|법률안|법안|개정안|국회\s*통과", title):
            return law_stage(title), 6
        if ENFORCEMENT.search(title):
            return "판례·감사·협의 쟁점", 4
        return ("기후변화영향평가" if "기후변화영향평가" in title else "평가 제도·실무"), 5
    if standard:
        if re.search(r"입법예고|행정예고|공포|법률안|개정안", title):
            return law_stage(title), 6
        return "실무 환경기준·측정 변경", 5
    return None

def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", "", s or ""))).strip()

def norm(s):
    return re.sub(r"[^가-힣a-z0-9]", "", s.lower())

def canonical(url):
    p = urlparse(url)
    if p.scheme not in ("https", "http") or not p.netloc:
        return ""
    q = [(k,v) for k,v in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urlunparse((p.scheme, p.netloc.lower(), p.path, "", urlencode(q), ""))

def similar(a,b):
    a,b = norm(a),norm(b)
    return bool(a and b and (a == b or (min(len(a),len(b)) >= 18 and difflib.SequenceMatcher(None,a,b).ratio() >= .88)))

def get(url, **kwargs):
    r = requests.get(url, timeout=(5, 12), **kwargs)
    r.raise_for_status()
    return r

def news(category, query, since, now):
    # Google News RSS is a discovery feed, not guaranteed exhaustive or direct publisher URLs.
    days = min(30, max(5, (now-since).days+2))
    root = ET.fromstring(get("https://news.google.com/rss/search",
        params={"q":f"({query}) when:{days}d", "hl":"ko", "gl":"KR", "ceid":"KR:ko"}).content)
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("invalid RSS")
    result=[]
    for item in root.findall("./channel/item"):
        try:
            date=parsedate_to_datetime(item.findtext("pubDate")).astimezone(KST)
            if not since <= date <= now:
                continue
        except (TypeError,ValueError):
            continue
        title=clean(item.findtext("title"))
        source=clean(item.findtext("source"))
        if source and title.endswith(" - "+source):
            title=title[:-(len(source)+3)]
        url=canonical(item.findtext("link") or "")
        if not title or not url:
            continue
        classification=classify(title,category)
        if classification is None:
            continue
        label,score=classification
        result.append(dict(title=title,source=source or "Google 뉴스",url=url,date=date.isoformat(),
            category=label,score=score,key=url,detail="제목 기준 선별 · 법적 효력/확정 여부 원문 확인"))
    return result

def laws(since, now, oc):
    # Only confirmed/promulgated entries in the official list; no proposal is classified as law.
    root=ET.fromstring(get("https://www.law.go.kr/DRF/lawSearch.do",params={
        "OC":oc,"target":"law","type":"XML","ancYd":since.strftime("%Y%m%d")+"~"+now.strftime("%Y%m%d"),
        "display":100,"sort":"ddes","page":1}).content)
    total=int(root.findtext("totalCnt") or "-1")
    if total < 0:
        raise ValueError("invalid official law response")
    result=[]
    for page in range(1,min(20,(total+99)//100)+1):
        if page>1:
            root=ET.fromstring(get("https://www.law.go.kr/DRF/lawSearch.do",params={
                "OC":oc,"target":"law","type":"XML","ancYd":since.strftime("%Y%m%d")+"~"+now.strftime("%Y%m%d"),
                "display":100,"sort":"ddes","page":page}).content)
        for item in root.findall(".//law"):
            title=clean(item.findtext("법령명한글"))
            if not any(norm(title) in [norm(x),norm(x+" 시행령"),norm(x+" 시행규칙")] for x in LAWS):
                continue
            pub=item.findtext("공포일자") or ""
            eff=item.findtext("시행일자") or ""
            seq=item.findtext("법령일련번호") or ""
            if not seq or not re.fullmatch(r"\d{8}",pub):
                continue
            url="https://www.law.go.kr/법령/"+quote(title)
            result.append(dict(title=title+" "+clean(item.findtext("제개정구분명")),source="국가법령정보센터",
                url=url,date=dt.datetime.strptime(pub,"%Y%m%d").replace(tzinfo=KST).isoformat(),
                category="공포 법령",score=5,key="law:"+seq,detail=f"공포 {pub} / 시행 {eff or '원문 확인'} · 조문·별표 원문 확인"))
    if total>2000:
        raise ValueError("official list exceeds page limit")
    return result

def stage_key(item):
    title=item["title"]
    if LAW_NEWS.search(title) and any(norm(name) in norm(title) for name in LAWS):
        return law_stage(title)
    label=item.get("category","")
    return label if label.endswith("보도") and label != "뉴스 보도" else ""

def choose(items, seen):
    result=[]
    for item in sorted(items,key=lambda x:(x["score"],x["date"]),reverse=True):
        if item["key"] in seen or any(
            item["category"]!="공포 법령" and x["category"]!="공포 법령" and stage_key(item)==stage_key(x) and similar(item["title"],x["title"])
            for x in list(seen.values())+result):
            continue
        if any(x["key"]==item["key"] for x in result):
            continue
        result.append(item)
    return result

def render(items, failures, law_enabled):
    lines=["## 환경영향평가·기후변화영향평가 브리핑",
           f"신규 주요 소식 {len(items)}건 · 평가 실무 / 법령 단계별 보도",
           "뉴스 제목 기반 자동 선별이며 본문·법률적 효력은 원문 확인 필요.",
           "Google 뉴스 링크는 언론사로 연결되는 중간 링크일 수 있음."]
    if not law_enabled:
        lines.append("국가법령정보센터 직접 감시 미설정 (LAW_API_OC 필요). 관련 보도는 뉴스에 포함.")
    if failures:
        lines.append("일부 수집 실패: "+", ".join(failures)+" (다음 실행 재조회)")
    if not items:
        lines.append("신규 주요 소식 없음" if not failures else "성공한 수집원 기준 신규 주요 소식 없음")
    for item in items:
        lines.append(f"- **[{item['category']}] {item['title']}** | {item['date'][:10]} | {item['source']} | {item['detail']} | [기사/원문]({item['url']})")
    return "\n\n".join(lines)

def notify(items, failures, law_enabled):
    topic=os.environ.get("ENV_NEWS_NTFY_TOPIC","").strip()
    if not topic or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",topic):
        raise RuntimeError("Set ENV_NEWS_NTFY_TOPIC to the separate ntfy topic")
    run=os.environ.get("GITHUB_RUN_ID","")
    repo=os.environ.get("GITHUB_REPOSITORY","")
    click=f"https://github.com/{repo}/actions/runs/{run}" if run and repo else ""
    parts=[f"신규 주요 소식 {len(items)}건 · 환경영향평가 / 기후변화영향평가" if items else ("성공한 수집원 기준 신규 주요 소식 없음" if failures else "신규 주요 소식 없음")]
    if not law_enabled:
        parts.append("공포 법령 직접조회 미설정 (관련 뉴스 포함)")
    if failures:
        parts.append("일부 수집 실패: "+", ".join(failures))
    for i,item in enumerate(items,1):
        # All items are linked in the run summary; ntfy body has a 4 KiB ceiling.
        line=f"{i}. [{item['category']}] {item['title']} ({item['date'][:10]}, {item['source']})\n{item['url']}"
        if item["category"]=="공포 법령":
            line += "\n" + item["detail"]
        if len(("\n\n".join(parts+[line,"전체 기사: "+click])).encode())>3700:
            break
        parts.append(line)
    if click:
        parts.append("전체 기사·원문 링크: "+click)
    payload={"topic":topic,"title":"환경영향평가 뉴스 브리핑","message":"\n\n".join(parts),"tags":["newspaper"]}
    if click:
        payload["click"]=click
    r=requests.post("https://ntfy.sh",json=payload,timeout=(5,15))
    r.raise_for_status()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    now=dt.datetime.now(KST)
    db=sqlite3.connect("env_news.db")
    db.execute("CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, item TEXT NOT NULL, sent TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS cursors (name TEXT PRIMARY KEY, stamp TEXT NOT NULL)")
    db.execute("DELETE FROM seen WHERE sent < ?",((now-dt.timedelta(days=60)).isoformat(),))
    seen={k:json.loads(v) for k,v in db.execute("SELECT key,item FROM seen")}
    cursors=dict(db.execute("SELECT name,stamp FROM cursors"))
    def since(name):
        # Two-day overlap handles delayed indexing; retain failed feed's own cursor.
        return max(now-dt.timedelta(days=28),dt.datetime.fromisoformat(cursors[name])-dt.timedelta(days=2)) if name in cursors else now-dt.timedelta(days=4)
    jobs={name:(news,(name,q,since(name),now)) for name,q in QUERIES.items()}
    oc=os.environ.get("LAW_API_OC","").strip()
    if oc:
        jobs["공포 법령"]=(laws,(since("공포 법령"),now,oc))
    failures=[]; success=[]; items=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(fn,*params):name for name,(fn,params) in jobs.items()}
        for future in concurrent.futures.as_completed(futures):
            name=futures[future]
            try:
                items.extend(future.result())
                success.append(name)
            except Exception as exc:
                # Do not print URLs/API credentials from request exceptions.
                print(f"{name}: {type(exc).__name__}")
                failures.append(name)
    selected=choose(items,seen)
    report=render(selected,failures,bool(oc))
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f:
            f.write(report+"\n")
    if not success:
        raise RuntimeError("All sources failed")
    if not args.dry_run:
        notify(selected,failures,bool(oc))
        db.executemany("INSERT OR REPLACE INTO seen VALUES (?,?,?)",
            [(x["key"],json.dumps(x,ensure_ascii=False),now.isoformat()) for x in selected])
        db.executemany("INSERT OR REPLACE INTO cursors VALUES (?,?)",[(x,now.isoformat()) for x in success])
        db.commit()
    db.close()

if __name__=="__main__":
    main()
