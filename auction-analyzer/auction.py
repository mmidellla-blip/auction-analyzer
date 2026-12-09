# -*- coding: utf-8 -*-
"""
법원경매 낙찰 분석기 (PC용)

1) 법원경매정보 사이트에서 물건 정보·매각물건명세서를 읽어오고
2) 국토교통부 실거래가 API로 같은 단지 시세를 가져와서
3) 권리분석 / 예상 낙찰가 / 최대 입찰가 보고서를 브라우저로 띄웁니다.

사용법은 'README.txt'를 보세요.
"""
import csv
import json
import math
import os
import re
import sys
import webbrowser
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from urllib.parse import unquote

try:
    import requests
except ImportError:
    print("필요한 프로그램이 설치되지 않았습니다. 먼저 '1_setup'를 실행하세요.")
    input("엔터를 누르면 닫힙니다.")
    sys.exit(1)

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases"
COURT_URL = "https://www.courtauction.go.kr"

# ---------------------------------------------------------------- 설정
def load_config():
    cfg = {"API_KEY": "", "시군구코드": "", "조회개월수": "12", "낙찰가율": "85",
           "목표수익률": "10", "부대비용률": "1.6", "명도수리비": "500"}
    p = HERE / "config.txt"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()
    key = cfg["API_KEY"]
    if "%" in key:          # 인코딩 키를 넣은 경우 디코딩 키로 변환
        key = unquote(key)
    cfg["API_KEY"] = key if key and "여기에" not in key else ""
    return cfg


# ---------------------------------------------------------------- 공통 유틸
DATE_RE = re.compile(r"((?:19|20)\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*\.?일?")

def norm_date(m):
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

def won_to_man(s):
    n = int(re.sub(r"[^\d]", "", s) or 0)
    return round(n / 10000)

def safe_name(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s).strip("_") or "case"


# ---------------------------------------------------------------- 1. 법원경매 사이트
AUTO_SEARCH_JS = r"""
([court, year, num]) => {
  const log = [];
  const vis = el => el && el.offsetParent !== null;
  // 법원 선택
  for (const sel of document.querySelectorAll('select')) {
    const opt = [...sel.options].find(o => o.text.replace(/\s/g,'').includes(court));
    if (opt) { sel.value = opt.value; sel.dispatchEvent(new Event('change', {bubbles:true})); log.push('court'); break; }
  }
  // 연도 선택
  for (const sel of document.querySelectorAll('select')) {
    const opt = [...sel.options].find(o => o.text.trim() === year || o.value === year);
    if (opt) { sel.value = opt.value; sel.dispatchEvent(new Event('change', {bubbles:true})); log.push('year'); break; }
  }
  // 사건번호 입력칸: '타경' 글자 근처의 보이는 입력칸
  const inputs = [...document.querySelectorAll('input[type=text],input:not([type])')].filter(vis);
  let target = inputs.find(i => /csNo|caseNo|sano|사건/i.test((i.id||'')+(i.name||'')+(i.title||'')+(i.placeholder||'')));
  if (!target) {
    const lab = [...document.querySelectorAll('span,label,td,th,div')].find(e => e.childElementCount===0 && e.textContent.trim()==='타경' && vis(e));
    if (lab) {
      const r = lab.getBoundingClientRect();
      target = inputs.map(i => [i, Math.abs(i.getBoundingClientRect().top - r.top) + Math.abs(i.getBoundingClientRect().left - r.right)])
                     .sort((a,b)=>a[1]-b[1])[0]?.[0];
    }
  }
  if (target) {
    target.focus(); target.value = num;
    target.dispatchEvent(new Event('input', {bubbles:true})); target.dispatchEvent(new Event('change', {bubbles:true}));
    log.push('num');
  }
  return log;
}
"""

def try_auto_search(page, court, year, num):
    """사이트 구조를 모르는 상태에서 시도하는 자동 검색. 실패해도 괜찮습니다."""
    try:
        page.get_by_text("경매사건검색", exact=False).first.click(timeout=6000)
        page.wait_for_timeout(2500)
    except Exception:
        return False
    done = []
    for fr in page.frames:
        try:
            done = fr.evaluate(AUTO_SEARCH_JS, [court.replace(" ", ""), year, num])
            if "num" in done:
                try:
                    fr.get_by_role("button", name=re.compile("검색|조회")).first.click(timeout=3000)
                except Exception:
                    try:
                        fr.get_by_text(re.compile("^(검색|조회)$")).first.click(timeout=3000)
                    except Exception:
                        pass
                return True
        except Exception:
            continue
    return False


def collect_text(context):
    parts = []
    for p in context.pages:
        for fr in p.frames:
            try:
                t = fr.evaluate("() => document.body ? document.body.innerText : ''")
                if t and len(t.strip()) > 50:
                    parts.append(t)
            except Exception:
                pass
    return "\n\n=====PAGE=====\n\n".join(parts)


def scrape(court, case_no):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("브라우저 자동화 도구가 없습니다. '1_setup'를 다시 실행하세요.")
        return ""
    m = re.match(r"(\d{4})\s*타경\s*(\d+)", case_no.replace(" ", ""))
    year, num = (m.group(1), m.group(2)) if m else ("", "")

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=False)
        except Exception:
            browser = pw.chromium.launch(headless=False, channel="chrome")
        ctx = browser.new_context(locale="ko-KR", viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        print("\n법원경매정보 사이트를 여는 중...")
        page.goto(COURT_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        ok = try_auto_search(page, court, year, num) if num else False
        print()
        print("=" * 64)
        if ok:
            print(" 자동으로 사건 검색을 시도했습니다. 열린 브라우저를 확인하세요.")
        else:
            print(" 열린 브라우저에서 직접 사건을 검색해 주세요.")
            print(f"   경매물건 > 경매사건검색 > 법원 [{court}] / 사건번호 [{case_no}]")
        print()
        print(" 확인할 것 (빠뜨리면 분석이 부정확해집니다)")
        print("   1. 물건 상세 화면이 보이게 둘 것 (감정가·최저가·소재지)")
        print("   2. [매각물건명세서] 버튼을 눌러 창을 열어둘 것 (임차인·최선순위)")
        print()
        print(" 다 열었으면 이 검은 창으로 돌아와 엔터를 누르세요.")
        print("=" * 64)
        input()
        text = collect_text(ctx)
        browser.close()
    return text


# ---------------------------------------------------------------- 1-1. 사건번호로 자동 조회
# 법원경매정보 사이트가 화면 뒤에서 쓰는 조회 API를 그대로 호출합니다.
USG_KIND = {"01": "아파트", "03": "연립다세대", "12": "연립다세대", "13": "연립다세대",
            "14": "연립다세대", "16": "오피스텔"}

_court = requests.Session()
_court.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json",
                       "Content-Type": "application/json;charset=UTF-8",
                       "Referer": COURT_URL + "/pgj/index.on"})


def court_api(path, body):
    try:
        r = _court.post(f"{COURT_URL}/pgj/{path}", json=body, timeout=20)
        return (r.json() or {}).get("data") or {}
    except Exception:
        return {}


def court_list():
    d = court_api("pgj002/selectCortOfcLst.on", {"cortExecrOfcDvsCd": "00079B"})
    return [(c["code"], c["name"]) for c in d.get("cortOfcLst", [])]


def case_info(court_code, case_no):
    d = court_api("pgj15A/selectAuctnCsSrchRslt.on",
                  {"dma_srchCsDtlInf": {"cortOfcCd": court_code, "csNo": case_no}})
    return d if d.get("dma_csBasInf") else None


GDS_SRCH_KEYS = ("rletDspslSpcCondCd rprsAdongSdCd rprsAdongSggCd rprsAdongEmdCd rdnmSdCd rdnmSggCd rdnmNo "
                 "mvprpDspslPlcAdongSdCd mvprpDspslPlcAdongSggCd mvprpDspslPlcAdongEmdCd rdDspslPlcAdongSdCd "
                 "rdDspslPlcAdongSggCd rdDspslPlcAdongEmdCd cortOfcCd jdbnCd execrOfcDvsCd lclDspslGdsLstUsgCd "
                 "mclDspslGdsLstUsgCd sclDspslGdsLstUsgCd cortAuctnMbrsId aeeEvlAmtMin aeeEvlAmtMax "
                 "lwsDspslPrcRateMin lwsDspslPrcRateMax flbdNcntMin flbdNcntMax objctArDtsMin objctArDtsMax "
                 "mvprpArtclKndCd mvprpArtclNm mvprpAtchmPlcTypCd lafjOrderBy bidBgngYmd bidEndYmd dspslDxdyYmd "
                 "fstDspslHm scndDspslHm thrdDspslHm fothDspslHm dspslPlcNm lwsDspslPrcMin lwsDspslPrcMax "
                 "grbxTypCd gdsVendNm fuelKndCd carMdyrMax carMdyrMin carMdlNm sideDvsCd").split()


def search_listed(case_no):
    """지금 매각 진행 중인 물건 중에서 사건번호로 검색 (법원 구분 없이 전국)."""
    info = {k: "" for k in GDS_SRCH_KEYS}
    info.update({"bidDvsCd": "000331", "mvprpRletDvsCd": "00031R", "cortAuctnSrchCondCd": "0004601",
                 "notifyLoc": "off", "pgmId": "PGJ151F01", "csNo": case_no, "cortStDvs": "1", "statNum": 1})
    d = court_api("pgjsearch/searchControllerMain.on", {
        "dma_pageInfo": {"pageNo": 1, "pageSize": 20, "bfPageNo": "", "startRowNo": "", "totalCnt": "",
                         "totalYn": "Y", "groupTotalCount": ""},
        "dma_srchGdsDtlSrchInfo": info})
    return [r for r in d.get("dlt_srchResult", []) if r.get("srnSaNo") == case_no]


def find_case(case_no, hint=""):
    """사건번호만으로 법원을 찾습니다. 진행 중 물건 검색 → 없으면 전국 법원을 하나씩 조회."""
    courts = court_list()
    names = dict(courts)
    found = {}
    for r in search_listed(case_no):
        addr = " ".join(x for x in (r.get("hjguSido"), r.get("hjguSigu"), r.get("hjguDong"),
                                    r.get("daepyoLotno"), r.get("buldNm")) if x)
        found.setdefault(r["boCd"], {"code": r["boCd"], "name": names.get(r["boCd"], r["boCd"]), "addr": addr})
    h = hint.replace(" ", "")
    if h and not any(h in c["name"] or h in c["addr"].replace(" ", "") for c in found.values()):
        found = {}   # 적어준 법원·지역과 맞는 게 없으면 전국 조회로
    if not found and courts:
        print(f"  진행 중 물건에서 못 찾아 전국 법원 {len(courts)}곳을 차례로 조회합니다", end="", flush=True)
        for code, name in courts:
            info = case_info(code, case_no)
            print(".", end="", flush=True)
            if info:
                g = (info.get("dlt_dspslGdsDspslObjctLst") or info.get("dlt_rletCsDspslObjctLst") or [{}])[0]
                found[code] = {"code": code, "name": name, "addr": (g.get("userSt") or "").strip(),
                               "status": (info["dma_csBasInf"].get("csNm") or "")}
        print()
    cands = list(found.values())
    if h:
        narrowed = [c for c in cands if h in c["name"] or h in c["addr"].replace(" ", "")]
        cands = narrowed or cands
    return cands


def fetch_spec_text(court_name, year, num, seq):
    """매각물건명세서 원문을 보이지 않는 브라우저로 열어 텍스트로 가져옵니다. (text, 실패사유)"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "", [], "브라우저 자동화 도구가 없습니다. '1_setup'를 다시 실행하세요."
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception:
            browser = pw.chromium.launch(headless=True, channel="chrome")
        try:
            ctx = browser.new_context(locale="ko-KR", viewport={"width": 1400, "height": 900})
            page = ctx.new_page()
            docs = []
            ctx.on("request", lambda r: docs.append(r.url)
                   if re.search(r"/streamdocs/v4/documents/[^/]+/document$", r.url) else None)
            for attempt in range(2):
                try:
                    page.goto(COURT_URL, wait_until="domcontentloaded", timeout=60000)
                    page.get_by_text("경매사건검색").first.wait_for(state="attached", timeout=30000)
                    break
                except Exception:
                    if attempt:
                        raise
            page.wait_for_timeout(2000)
            page.evaluate("() => document.querySelectorAll('.w2popup_window, .w2modal').forEach(e => e.remove())")
            page.get_by_text("경매사건검색").first.click(timeout=10000, force=True)
            page.wait_for_selector("#mf_wfm_mainFrame_ibx_auctnCsSrchCsNo", timeout=20000)
            page.select_option("#mf_wfm_mainFrame_sbx_auctnCsSrchCortOfc", label=court_name)
            page.select_option("#mf_wfm_mainFrame_sbx_auctnCsSrchCsYear", year)
            page.fill("#mf_wfm_mainFrame_ibx_auctnCsSrchCsNo", num)
            page.click("#mf_wfm_mainFrame_btn_auctnCsSrchBtn")
            page.wait_for_selector("[id$='_btn_gdsSpcfc']", timeout=20000)
            page.wait_for_timeout(1000)
            btn = page.evaluate("""(seq) => {
                const rows = [...document.querySelectorAll("[id*='gen_gdsDts_'][id$='_spn_temp']")];
                const row = rows.find(e => e.innerText.trim() === String(seq)) || rows[0];
                const id = row ? row.id.replace(/_spn_temp$/, '_btn_gdsSpcfc') : '';
                const b = document.getElementById(id);
                return b ? {id, disabled: b.disabled} : null;
            }""", seq)
            if not btn:
                return "", [], "사건 화면에서 매각물건명세서 버튼을 찾지 못했습니다."
            if btn["disabled"]:
                return "", [], "매각물건명세서가 아직 공개되지 않았습니다 (보통 매각기일 1주 전 공개)."
            page.click("#" + btn["id"])
            for _ in range(60):
                if docs:
                    break
                page.wait_for_timeout(500)
            if not docs:
                return "", [], "매각물건명세서 창이 열리지 않았습니다."
            base = docs[0].rsplit("/document", 1)[0]
            for _ in range(20):
                frs = [f for p in ctx.pages for f in p.frames if "/streamdocs/" in f.url]
                if frs:
                    break
                page.wait_for_timeout(500)
            if not frs:
                return "", [], "매각물건명세서 뷰어를 찾지 못했습니다."
            get = "async (u) => { const r = await fetch(u, {credentials: 'include'}); return r.ok ? await r.text() : ''; }"
            text = frs[0].evaluate(get, base + "/texts")
            pages = []   # 쪽별 글자 위치 (표의 칸을 나누는 데 씀)
            for i in range(10):
                try:
                    pg = json.loads(frs[0].evaluate(get, f"{base}/texts/{i}") or "null")
                except ValueError:
                    pg = None
                if not isinstance(pg, list):
                    break
                pages.append(pg)
            return text, pages, ("" if text.strip() else "매각물건명세서 내용을 읽지 못했습니다.")
        except Exception as e:
            return "", [], f"매각물건명세서를 가져오는 중 오류: {str(e).splitlines()[0]}"
        finally:
            browser.close()


SPEC_COLS = [("name", "점유자"), ("part", "부분"), ("src", "점유정보출처"), ("title", "점유의"),
             ("period", "임대차기간"), ("dep", "보 증 금"), ("rent", "차 임"), ("moveIn", "전입신고일자"),
             ("fixed", "확정일자"), ("claim", "요구여부")]


def money_to_man(s):
    """'225,000,000' / '2억2천5백만원' / '90만원' 중 가장 큰 금액(만원)."""
    vals = [int(x.replace(",", "")) // 10000 for x in re.findall(r"\d[\d,]{5,}", s)]
    for seg in re.findall(r"[\d억천백십만]*\d\s*(?:억|천|백|십|만)[\d억천백십만]*", s):
        unit = {"억": 10000, "천": 1000, "백": 100, "십": 10, "만": 1}
        vals.append(sum(int(n) * unit[u] for n, u in re.findall(r"(\d+)(억|천|백|십|만)", seg)))
    return max(vals, default=0)


def parse_spec_tenants(pages):
    """명세서 PDF의 글자 좌표로 점유자 표를 칸별로 나눠 읽습니다. 표를 못 찾으면 None."""
    def ymid(r):
        return (r["top"] + r["bottom"]) / 2

    def tokens(item):
        out, cur = [], []
        for ch, r in zip(item["text"], item["rect"]):
            if ch.isspace():
                if cur:
                    out.append(cur)
                cur = []
            else:
                cur.append((ch, r))
        if cur:
            out.append(cur)
        return [("".join(c for c, _ in t), (t[0][1]["left"] + t[-1][1]["right"]) / 2, ymid(t[0][1])) for t in out]

    items = [it for it in (pages[0] if pages else []) if it.get("text") and len(it.get("rect", [])) == len(it["text"])]
    top = next((it for it in items if "점유정보출처" in it["text"]), None)
    if not top:
        return None
    y_top = ymid(top["rect"][0])
    bottom = next((it for it in items if "신청일자" in it["text"] and ymid(it["rect"][0]) < y_top), None)
    if not bottom:
        return None
    y_bot = ymid(bottom["rect"][0])
    header = [it for it in items if y_bot - 2 <= ymid(it["rect"][0]) <= y_top + 25]
    cols = []
    for key, label in SPEC_COLS:
        for it in header:
            i = it["text"].find(label)
            if i >= 0:
                rs = it["rect"][i:i + len(label)]
                cols.append((key, (rs[0]["left"] + rs[-1]["right"]) / 2))
                break
    if len(cols) < 6:
        return None

    # 표 본문: 머리글 아래 ~ <비고> 위 (다음 쪽으로 넘어가면 이어서)
    toks = []
    for pi, page in enumerate(pages[:2]):
        lines = [it for it in page if it.get("text") and len(it.get("rect", [])) == len(it["text"])]
        start = y_bot if pi == 0 else 10 ** 6
        end_it = next((it for it in lines if re.match(r"\s*(<비고>|※|등기된\s*부동산)", it["text"])
                       and ymid(it["rect"][0]) < start), None)
        end = ymid(end_it["rect"][0]) if end_it else -1
        for it in lines:
            y = ymid(it["rect"][0])
            if end < y < start - 2:
                for t, x, ty in tokens(it):
                    col = min(cols, key=lambda c: abs(c[1] - x))[0]
                    toks.append((pi, -ty, x, col, t))
        if end_it:
            break
    body = " ".join(t[4] for t in toks)
    if not toks or re.search(r"조사된\s*임차\s*내역\s*없음", body):
        return []

    # 점유자 이름(여러 줄로 쪼개진 이름은 붙임)을 기준으로 행 묶기
    toks.sort()
    names = []
    for pi, ny, x, col, t in toks:
        if col != "name":
            continue
        if names and names[-1]["pi"] == pi and ny - names[-1]["ys"][-1] < 15:
            names[-1]["text"] += t
            names[-1]["ys"].append(ny)
        else:
            names.append({"pi": pi, "text": t, "ys": [ny]})
    tenants = []
    for i, n in enumerate(names):
        c = sum(n["ys"]) / len(n["ys"])
        lo = (sum(names[i - 1]["ys"]) / len(names[i - 1]["ys"]) + c) / 2 if i and names[i - 1]["pi"] == n["pi"] else -10 ** 6
        hi = (sum(names[i + 1]["ys"]) / len(names[i + 1]["ys"]) + c) / 2 if i + 1 < len(names) and names[i + 1]["pi"] == n["pi"] else 10 ** 6
        cell = {}
        for pi, ny, x, col, t in toks:
            if pi == n["pi"] and lo <= ny < hi:
                cell[col] = (cell.get(col, "") + " " + t).strip()
        mi = DATE_RE.search(cell.get("moveIn", ""))
        fx = DATE_RE.search(cell.get("fixed", ""))
        cl = cell.get("claim", "")
        tenants.append({"name": n["text"], "moveIn": norm_date(mi) if mi else "", "fixed": norm_date(fx) if fx else "",
                        "dep": money_to_man(cell.get("dep", "")),
                        "claim": bool(DATE_RE.search(cl) or re.search(r"있음|신청|^O$", cl))})
    return tenants


def parse_case_api(info, detail, seq):
    """사이트 API 응답(JSON)에서 바로 쓸 수 있는 값들을 뽑습니다."""
    d = {}
    gx = (detail or {}).get("dspslGdsDxdyInfo") or {}
    g0 = next((g for g in info.get("dlt_dspslGdsDspslObjctLst", []) if g.get("dspslGdsSeq") == seq), {})
    objs = (detail or {}).get("gdsDspslObjctLst") or [g0]
    o = next((x for x in objs if x.get("bldNm") or x.get("pjbBuldList")), objs[0])
    d["addr"] = (o.get("userPrintSt") or o.get("userSt") or "").strip()
    d["appraisal"] = round((gx.get("aeeEvlAmt") or g0.get("aeeEvlAmt") or 0) / 10000)
    d["minPrice"] = round((gx.get("fstPbancLwsDspslPrc") or g0.get("fstPbancLwsDspslPrc") or 0) / 10000)
    if gx.get("flbdNcnt") is not None:
        d["fails"] = int(gx["flbdNcnt"])
    ymd = gx.get("dspslDxdyYmd") or g0.get("dspslDxdyYmd") or ""
    d["saleDate"] = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}" if len(ymd) == 8 else ""
    d["kind"] = USG_KIND.get(gx.get("auctnGdsUsgCd") or g0.get("auctnGdsUsgCd") or "", "")
    areas = [float(a) for a in re.findall(r"(\d{1,3}(?:\.\d{1,4})?)\s*㎡", o.get("pjbBuldList") or "")]
    d["area"] = next((a for a in reversed(areas) if 10 <= a <= 300), 0.0)
    d["sgg"] = (o.get("rprsAdongSdCd") or "") + (o.get("rprsAdongSggCd") or "")
    d["dong"], d["jibun"], d["cname"] = o.get("adongEmdNm") or "", o.get("rprsLtnoAddr") or "", o.get("bldNm") or ""
    d["sido"], d["sggNm"] = o.get("adongSdNm") or "", o.get("adongSggNm") or ""
    d["lcl"], d["scl"] = o.get("lclDspslGdsLstUsgCd") or "", o.get("sclDspslGdsLstUsgCd") or ""
    base = gx.get("tprtyRnkHypthcStngDts") or ""
    m = DATE_RE.search(base)
    if m:
        word = base[m.end():].strip()
        btype = next((v for k, v in RIGHT_MAP if k in word), "근저당")
        d["base"] = {"date": norm_date(m), "type": btype, "label": word or btype}
    return {k: v for k, v in d.items() if v or k == "fails"}


def auto_fetch(case_no, seq, hint):
    """사건번호로 법원·물건을 찾아 (법원명, 물건번호, API값, 명세서텍스트, 원자료) 를 돌려줍니다."""
    print("\n사건을 찾는 중...")
    cands = find_case(case_no, hint)
    if not cands:
        return None
    if len(cands) > 1:
        print(f"\n'{case_no}' 사건이 여러 법원에 있습니다.")
        for i, c in enumerate(cands, 1):
            print(f"  {i}. {c['name']:<10} {c['addr']}")
        i = ask("번호를 고르세요", "1")
        c = cands[int(i) - 1] if i.isdigit() and 1 <= int(i) <= len(cands) else cands[0]
    else:
        c = cands[0]
    info = case_info(c["code"], case_no)
    if not info:
        return None
    goods = {}
    for g in info.get("dlt_dspslGdsDspslObjctLst", []):
        st, dtl = (g.get("userSt") or "").strip(), g.get("bldDtlDts") or ""
        goods.setdefault(g["dspslGdsSeq"], st if dtl in st else f"{st} {dtl}")
    if not seq:
        if len(goods) > 1:
            print("\n물건이 여러 개입니다.")
            for k, v in sorted(goods.items()):
                print(f"  {k}. {v}")
            s = ask("물건번호를 고르세요", str(min(goods)))
            seq = int(s) if s.isdigit() and int(s) in goods else min(goods)
        else:
            seq = min(goods) if goods else 1
    print(f"  {c['name']} {case_no} 물건 {seq}: {goods.get(seq, c['addr'])}")
    detail = court_api("pgj15B/selectAuctnCsSrchRslt.on", {"dma_srchGdsDtlSrch": {
        "csNo": info["dma_csBasInf"]["csNo"], "cortOfcCd": c["code"], "dspslGdsSeq": seq,
        "pgmId": "PGJ15AF01", "srchInfo": {"menuNm": "경매사건검색", "sideDvsCd": "2"}}}).get("dma_result")
    print("매각물건명세서를 가져오는 중... (30초 정도)")
    year, num = re.match(r"(\d{4})타경(\d+)", case_no).groups()
    spec, pages, why = fetch_spec_text(c["name"], year, num, seq)
    return {"court": c["name"], "seq": seq, "api": parse_case_api(info, detail, seq),
            "spec": spec, "pages": pages, "specNote": why, "raw": {"case": info, "detail": detail}}


# ---------------------------------------------------------------- 2. 텍스트 해석
def find_money_after(text, pattern):
    m = re.search(pattern + r"[^\d\n]{0,25}([\d,]{6,})\s*원?", text)
    return won_to_man(m.group(1)) if m else 0


RIGHT_MAP = [("근저당", "근저당"), ("담보가등기", "담보가등기"), ("가압류", "가압류"),
             ("압류", "압류"), ("저당", "저당"), ("경매개시", "경매개시결정"),
             ("강제경매", "경매개시결정"), ("임의경매", "경매개시결정"), ("전세권", "전세권")]

def parse_tenants(text):
    tenants, notes = {}, []
    if re.search(r"조사된\s*임차\s*내역\s*없음|임대차\s*관계\s*없음", text):
        notes.append("매각물건명세서: 조사된 임차내역 없음")
    start = None
    for mm in re.finditer(r"점유자\s*성\s*명|점유자의?\s*성명|점유자", text):
        start = mm.end()
        break
    if start is None:
        return [], notes
    seg = text[start:start + 6000]
    stop = re.search(r"등기된\s*부동산에\s*관한|※\s*최선순위|매각에\s*따라\s*설정된", seg)
    if stop:
        seg = seg[:stop.start()]
    for line in seg.splitlines():
        if not DATE_RE.search(line):
            continue
        cells = [c.strip() for c in re.split(r"\t|\s{2,}", line) if c.strip()]
        name = next((c for c in cells if re.fullmatch(r"[가-힣○＊*xX]{2,6}(\(주\))?", c)
                     and c not in ("주거", "점포", "전부", "일부", "현황조사", "권리신고", "등기사항",
                                   "주거용", "임차인", "미상", "배당", "없음")), None)
        # 임대차기간(날짜~날짜) 제거
        clean = re.sub(DATE_RE.pattern + r"\s*[~\-]\s*(?:" + DATE_RE.pattern + r"|현재|미상)?", " ", line)
        money = [won_to_man(x) for x in re.findall(r"([\d,]{6,})\s*원?", clean.replace(" ", " "))]
        money = [x for x in money if x >= 10]
        dates = [norm_date(x) for x in DATE_RE.finditer(clean)]
        if not name or not dates:
            continue
        t = tenants.setdefault(name, {"name": name, "moveIn": "", "fixed": "", "dep": 0, "claim": False})
        if money:
            t["dep"] = max(t["dep"], money[0])
        if dates:
            if not t["moveIn"] or dates[0] < t["moveIn"]:
                t["moveIn"] = dates[0]
        if len(dates) >= 2 and not t["fixed"]:
            t["fixed"] = dates[1]
        if len(dates) >= 3 or re.search(r"배당요구\s*[:(]?\s*(?:19|20)\d{2}", line):
            t["claim"] = True
    return list(tenants.values()), notes


def parse_court_text(text):
    d = {"notes": []}
    d["appraisal"] = find_money_after(text, r"감\s*정\s*(?:평\s*가\s*)?(?:액|가)")
    d["minPrice"] = find_money_after(text, r"최\s*저\s*(?:매\s*각\s*)?가\s*격?")

    # 유찰 횟수: 감정가 대비 최저가 비율로 역산 (20%/30% 저감 중 맞는 쪽)
    d["fails"], d["cut"] = 0, "20"
    if d["appraisal"] and d["minPrice"] and d["minPrice"] < d["appraisal"]:
        ratio = d["minPrice"] / d["appraisal"]
        best = None
        for cut in (0.2, 0.3):
            k = round(math.log(ratio) / math.log(1 - cut))
            err = abs((1 - cut) ** k - ratio)
            if k >= 0 and (best is None or err < best[0]):
                best = (err, k, str(int(cut * 100)))
        if best:
            d["fails"], d["cut"] = best[1], best[2]

    m = re.search(r"소\s*재\s*지\s*[:：]?\s*\t?\s*([^\n\t]{6,80})", text)
    d["addr"] = m.group(1).strip() if m else ""
    m = re.search(r"매\s*각\s*기\s*일[^\d\n]{0,15}" + DATE_RE.pattern, text)
    d["saleDate"] = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""

    kind = "아파트"
    for k, v in (("오피스텔", "오피스텔"), ("다세대", "연립다세대"), ("연립", "연립다세대"),
                 ("빌라", "연립다세대"), ("아파트", "아파트")):
        if k in text[:5000]:
            kind = v
            break
    d["kind"] = kind

    area = 0.0
    for mm in re.finditer(r"(전용|전유|건물|주거)[^\n]{0,40}?(\d{1,3}(?:\.\d{1,4})?)\s*(?:㎡|m2|제곱미터)", text):
        v = float(mm.group(2))
        if 10 <= v <= 300:
            area = v
            break
    if not area:
        for mm in re.finditer(r"(\d{1,3}\.\d{1,4})\s*㎡", text):
            v = float(mm.group(1))
            if 15 <= v <= 250:
                area = v
                break
    d["area"] = area

    # 최선순위 설정 (매각물건명세서)
    d["base"] = None
    m = re.search(r"최선순위\s*설정\s*(?:일자)?[^\d\n]{0,20}" + DATE_RE.pattern + r"\s*([가-힣()]{0,20})", text)
    if m:
        bdate = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        word = m.group(4) or ""
        btype = next((v for k, v in RIGHT_MAP if k in word), "근저당")
        d["base"] = {"date": bdate, "type": btype, "label": word or btype}
    else:
        d["notes"].append("매각물건명세서에서 '최선순위 설정일자'를 찾지 못했습니다. 명세서 창을 열었는지 확인하세요.")

    # 소멸되지 않는 권리 (인수)
    d["heavy"] = ""
    m = re.search(r"소멸되지\s*아니하는\s*것[^\n]*\n?([^\n]{0,200})", text)
    if m:
        body = m.group(1).strip()
        if body and not re.search(r"^(해당\s*사항\s*없음|없음|-|매각에\s*따라\s*설정된|비고란)", body):
            d["heavy"] = body[:200]

    d["flags"] = {
        "lien": bool(re.search(r"유치권", text)),
        "superficies": bool(re.search(r"법정지상권", text)),
        "share": bool(re.search(r"지분\s*매각|공유자\s*우선\s*매수", text)),
        "landRight": bool(re.search(r"대지권\s*미등기|대지권\s*없음", text)),
        "violation": bool(re.search(r"위반\s*건축물", text)),
        "unknownOcc": bool(re.search(r"폐문\s*부재|점유자\s*미상|점유관계\s*미상", text)),
    }
    d["tenants"], tn = parse_tenants(text)
    d["notes"] += tn
    return d


# ---------------------------------------------------------------- 3. 실거래가
API = {
    "아파트": [("RTMSDataSvcAptTradeDev", "getRTMSDataSvcAptTradeDev"), ("RTMSDataSvcAptTrade", "getRTMSDataSvcAptTrade")],
    "연립다세대": [("RTMSDataSvcRHTrade", "getRTMSDataSvcRHTrade")],
    "오피스텔": [("RTMSDataSvcOffiTrade", "getRTMSDataSvcOffiTrade")],
}
NAME_TAG = {"아파트": "aptNm", "연립다세대": "mhouseNm", "오피스텔": "offiNm"}


def find_sigungu(addr):
    rows = list(csv.DictReader(open(HERE / "sigungu.csv", encoding="utf-8")))
    a = addr.replace(" ", "")
    cands = [r for r in rows if r["시군구명"].replace(" ", "") in a]
    if not cands:
        return None, None
    sido_tok = addr.split()[0] if addr.split() else ""
    def score(r):
        s = len(r["시군구명"].replace(" ", ""))
        if sido_tok and (r["시도명"].startswith(sido_tok[:2]) or sido_tok.startswith(r["시도명"][:2])):
            s += 100
        return s
    best = max(cands, key=score)
    return best["시군구코드"], best["시군구명"]


def parse_addr(addr, sgg_name):
    rest = addr.replace(" ", "")
    if sgg_name:
        i = rest.find(sgg_name.replace(" ", ""))
        rest = addr[addr.find(sgg_name.split()[-1]) + len(sgg_name.split()[-1]):] if i >= 0 else addr
    m = re.search(r"([가-힣0-9]+(?:동|가|리|읍|면))\s*(?:([\d]+(?:-\d+)?))?", rest)
    dong = m.group(1) if m else ""
    jibun = m.group(2) if m and m.group(2) else ""
    nm = re.search(r"([가-힣A-Za-z0-9]+(?:아파트|빌라|맨션|타워|팰리스|오피스텔|하이츠|빌|캐슬|자이|힐스테이트|푸르지오|래미안|e편한세상|아이파크|더샵))", rest)
    return dong, jibun, (nm.group(1) if nm else "")


def months_back(n):
    today = date.today()
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def fetch_trades(key, sgg, kind, months):
    items, err = [], None
    for svc, op in API.get(kind, API["아파트"]):
        items, err = [], None
        for ym in months:
            url = f"https://apis.data.go.kr/1613000/{svc}/{op}"
            try:
                r = requests.get(url, params={"serviceKey": key, "LAWD_CD": sgg, "DEAL_YMD": ym,
                                              "pageNo": 1, "numOfRows": 1000}, timeout=20)
            except Exception as e:
                err = f"인터넷 연결 오류: {e}"
                break
            txt = r.text
            if "SERVICE_KEY_IS_NOT_REGISTERED" in txt or "SERVICE ACCESS DENIED" in txt or r.status_code in (401, 403):
                err = "API 키가 등록되지 않았거나 이 서비스 활용신청이 안 되어 있습니다 (승인까지 1~2시간 걸릴 수 있음)."
                break
            try:
                root = ET.fromstring(txt)
            except ET.ParseError:
                err = f"응답을 읽지 못했습니다: {txt[:120]}"
                break
            code = (root.findtext(".//resultCode") or "").strip()
            if code not in ("00", "000", ""):
                err = f"API 오류 {code}: {root.findtext('.//resultMsg')}"
                break
            for it in root.iter("item"):
                items.append({c.tag: (c.text or "").strip() for c in it})
        if not err:
            return items, None
    return items, err


def pick_trades(items, kind, dong, jibun, cname, area):
    name_tag = NAME_TAG.get(kind, "aptNm")
    rows = []
    for it in items:
        if (it.get("cdealType") or "").upper() == "O":   # 해제된 거래 제외
            continue
        try:
            amt = int(re.sub(r"[^\d]", "", it.get("dealAmount", "")) or 0)
            ar = float(it.get("excluUseAr") or 0)
        except ValueError:
            continue
        rows.append({"amt": amt, "area": ar, "y": int(it.get("dealYear") or 0), "m": int(it.get("dealMonth") or 0),
                     "d": int(it.get("dealDay") or 0), "floor": it.get("floor", ""), "dong": it.get("umdNm", ""),
                     "jibun": it.get("jibun", ""), "name": it.get(name_tag, "")})
    tol = max(3.0, area * 0.05) if area else 999
    same_dong = [r for r in rows if not dong or r["dong"] == dong]
    near = [r for r in same_dong if abs(r["area"] - area) <= tol] if area else same_dong
    exact = []
    if jibun:
        exact = [r for r in near if r["jibun"] == jibun or r["jibun"].split("-")[0] == jibun.split("-")[0]]
    if not exact and cname:
        core = re.sub(r"(아파트|오피스텔)$", "", cname)
        exact = [r for r in near if core and (core in r["name"] or r["name"] in cname)]
    if len(exact) >= 2:
        src = f"같은 단지({exact[0]['name']}) 전용 {area}㎡ 근처"
        chosen = exact
    else:
        src = f"{dong or '같은 구'} 비슷한 면적(±{tol:.0f}㎡) 거래 — 같은 단지 거래가 부족해 범위를 넓힘"
        chosen = near
    chosen.sort(key=lambda r: (r["y"], r["m"], r["d"]), reverse=True)
    return chosen[:40], src


# ---------------------------------------------------------------- 3-1. 비슷한 낙찰 사례 (results/매각결과.csv)
def comp_estimate(case_no, d):
    """3_collect 로 모은 매각결과에서 비슷한 사례를 찾아 예상 낙찰가를 냅니다. 데이터가 없으면 None."""
    import comps
    rows = comps.load()
    if not rows or not d.get("appraisal") or not d.get("minPrice"):
        return None
    votes = {}
    for r in rows:
        if d.get("scl") and r["소분류코드"] == d["scl"]:
            votes[r["분류"]] = votes.get(r["분류"], 0) + 1
    cat = max(votes, key=votes.get) if votes else \
        ("토지" if d.get("lcl") == "10000" else {"아파트": "아파트", "연립다세대": "빌라"}.get(d.get("kind"), ""))
    if cat not in comps.CATS:
        return None
    f = d.get("flags") or {}
    note = " ".join(w for k, w in (("lien", "유치권"), ("superficies", "법정지상권"), ("share", "지분"),
                                   ("landRight", "대지권미등기")) if f.get(k)) + (" 선순위" if d.get("heavy") else "")
    t = {"분류": cat, "사건번호": case_no, "시도": d.get("sido", ""), "시군구": d.get("sggNm", ""),
         "동": d.get("dong", ""), "건물명": d.get("cname", ""), "비고": note,
         "감정가": d["appraisal"] * 1e4, "최저가": d["minPrice"] * 1e4, "유찰횟수": d.get("fails", 0)}
    p = comps.predict(t, rows)
    band = (comps.backtest(rows)[0].get(cat) or {}).get("구간") or [0.93, 1.08]
    lst = [{"date": r["매각기일"], "case": r["사건번호"], "addr": r["주소"], "A": round(r["감정가"] / 1e4),
            "M": round(r["최저가"] / 1e4), "P": round(r["낙찰가"] / 1e4), "fails": r["유찰횟수"]}
           for r in comps.comps_for(t, rows, 10)]
    return {"cat": cat, "mult": round(p["배율"], 4), "price": round(p["예상가"] / 1e4), "prob": round(p["매각확률"] * 100),
            "basis": p["근거"], "n": p["사례수"], "band": band, "list": lst,
            "period": [min(r["매각기일"] for r in rows), max(r["매각기일"] for r in rows)]}


# ---------------------------------------------------------------- 4. 보고서
def build_state(court, case_no, d, trades, cfg, comp=None):
    rights = []
    if d.get("base"):
        b = d["base"]
        rights.append({"date": b["date"], "type": b["type"], "holder": f"최선순위 ({b['label']})", "amt": "", "claim": False})
    if d.get("heavy"):
        rights.append({"date": "", "type": "가처분", "holder": "명세서: 소멸되지 않는 권리 있음 (내용 확인)", "amt": "", "claim": False})
    lines = [f"{t['y']}.{t['m']:02d} {t['floor']}층 {t['amt']:,}" for t in trades]
    return {
        "c": {"caseNo": case_no, "court": court, "addr": d.get("addr", ""), "appraisal": d.get("appraisal") or "",
              "fails": d.get("fails", 0), "cut": d.get("cut", "20"), "area": d.get("area") or "",
              "saleDate": d.get("saleDate", ""), "resale": "0"},
        "rights": rights or [{"date": "", "type": "근저당", "holder": "", "amt": "", "claim": False}],
        "tenants": d.get("tenants", []),
        "trades": "\n".join(lines),
        "o": {"rate": float(cfg["낙찰가율"]), "comp": "mid", "costRate": float(cfg["부대비용률"]),
              "extra": float(cfg["명도수리비"]), "margin": float(cfg["목표수익률"]), "execCost": 300, "marketOverride": ""},
        "f": d.get("flags", {}),
        "comp": comp,
    }


def write_report(state, folder):
    tpl = (HERE / "template.html").read_text(encoding="utf-8")
    js = "<script>window.__CASE__=" + json.dumps(state, ensure_ascii=False).replace("</", "<\\/") + ";</script>"
    out = folder / "보고서.html"
    out.write_text(tpl.replace("<!--CASE_DATA-->", js), encoding="utf-8")
    return out


# ---------------------------------------------------------------- main
def ask(prompt, default=""):
    v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    return v or default


def main():
    print("=" * 64)
    print("  법원경매 낙찰 분석기")
    print("=" * 64)
    cfg = load_config()
    if not cfg["API_KEY"]:
        print("\n※ config.txt에 API 키가 없습니다. 시세 없이 권리분석만 진행합니다.")

    while True:
        entry = ask("\n사건번호 (예: 2026타경10234 / 물건번호가 있으면 2026타경10234-2)")
        m = re.search(r"(\d{4})\s*타\s*경\s*(\d+)(?:\s*[-(]\s*(\d+)\s*\)?)?", entry)
        if m:
            break
        print("  '2026타경10234' 형식으로 입력하세요.")
    case_no = f"{m.group(1)}타경{m.group(2)}"
    seq = int(m.group(3)) if m.group(3) else 0
    hint = (entry[:m.start()] + entry[m.end():]).strip()   # 앞뒤에 적은 법원·지역 이름 (선택)

    got = auto_fetch(case_no, seq, hint)
    if got:
        court, api = got["court"], got["api"]
        folder = CASES / safe_name(f"{court}_{case_no}" + (f"-{got['seq']}" if got["seq"] > 1 else ""))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "사이트내용.txt").write_text(got["spec"], encoding="utf-8")
        (folder / "사이트원자료.json").write_text(json.dumps(got["raw"], ensure_ascii=False, indent=1), encoding="utf-8")
        d = parse_court_text(got["spec"])
        tn = parse_spec_tenants(got["pages"])
        if tn is not None:
            d["tenants"] = tn
        if api.get("base"):
            d["notes"] = [n for n in d["notes"] if "최선순위" not in n]
        elif not got["spec"]:
            d["notes"] = [n for n in d["notes"] if "최선순위" not in n] + ["최선순위 설정일자를 사이트에서 찾지 못했습니다."]
        if got["specNote"]:
            d["notes"].append(got["specNote"] + " 임차인 정보는 보고서에서 직접 확인·입력하세요.")
        text_kind = d["kind"] if re.search(r"오피스텔|다세대|연립|빌라|아파트", got["spec"][:5000]) else ""
        d.update(api)
        if not api.get("kind"):
            d["kind"] = text_kind or "아파트"
        if d.get("appraisal") and d.get("minPrice") and d.get("fails"):
            ratio = d["minPrice"] / d["appraisal"]
            d["cut"] = min(("20", "30"), key=lambda c: abs((1 - int(c) / 100) ** d["fails"] - ratio))
    else:
        print("\n사건번호로 자동 조회를 못 했습니다. 직접 찾는 방식으로 진행합니다.")
        court = ask("법원 이름 (예: 서울북부지방법원)")
        folder = CASES / safe_name(f"{court}_{case_no}")
        folder.mkdir(parents=True, exist_ok=True)
        raw = folder / "사이트내용.txt"
        text = ""
        if raw.exists() and ask("이전에 가져온 내용이 있습니다. 다시 쓸까요? (y/n)", "y").lower().startswith("y"):
            text = raw.read_text(encoding="utf-8")
        if not text:
            text = scrape(court, case_no)
            raw.write_text(text, encoding="utf-8")
        if len(text) < 200:
            print("\n사이트에서 읽은 내용이 거의 없습니다. 물건 상세 화면을 띄운 상태에서 엔터를 눌렀는지 확인하세요.")
        d = parse_court_text(text)
    if not d["addr"]:
        d["addr"] = ask("소재지를 찾지 못했습니다. 주소를 입력하세요 (예: 서울 노원구 상계동 123 ○○아파트)")

    print("\n[읽어온 내용]")
    print(f"  소재지      {d['addr']}")
    print(f"  용도/면적   {d['kind']} / {d['area'] or '?'}㎡")
    print(f"  감정가      {d['appraisal']:,}만원   최저가 {d['minPrice']:,}만원   유찰 {d['fails']}회")
    print(f"  최선순위    {d['base']['date'] + ' ' + d['base']['label'] if d['base'] else '찾지 못함'}")
    print(f"  임차인      {len(d['tenants'])}명")
    for n in d["notes"]:
        print(f"  ! {n}")

    trades = []
    if cfg["API_KEY"]:
        sgg, sgg_name = (cfg["시군구코드"], "") if cfg["시군구코드"] else (d.get("sgg"), "") if d.get("sgg") else find_sigungu(d["addr"])
        if not sgg:
            print("\n주소에서 시·군·구를 찾지 못했습니다. config.txt의 '시군구코드'에 5자리 코드를 넣으면 됩니다.")
        else:
            dong, jibun, cname = (d["dong"], d.get("jibun", ""), d.get("cname", "")) if d.get("dong") else parse_addr(d["addr"], sgg_name)
            n = int(cfg["조회개월수"] or 12)
            print(f"\n실거래가 조회 중... (지역코드 {sgg}, {dong or '전체'}, 최근 {n}개월)")
            items, err = fetch_trades(cfg["API_KEY"], sgg, d["kind"], months_back(n))
            if err:
                print(f"  ! {err}")
            else:
                trades, src = pick_trades(items, d["kind"], dong, jibun, cname, d["area"])
                print(f"  {len(trades)}건 사용: {src}")

    comp = None
    try:
        comp = comp_estimate(case_no, d)
    except Exception as e:
        print(f"  ! 비슷한 낙찰 사례 분석 중 오류: {e}")
    if comp:
        print(f"\n비슷한 낙찰 사례 ({comp['basis']} {comp['n']}건 기준): 예상 낙찰가 {comp['price']:,}만원 "
              f"(최저가 × {comp['mult']:.3f}), 이번 회차 낙찰 확률 {comp['prob']}%")
    elif not (HERE / "results" / "매각결과.csv").exists():
        print("\n※ 낙찰 사례 데이터가 없습니다. 3_collect 를 실행하면 비슷한 사례로 예상 낙찰가를 냅니다.")

    state = build_state(court, case_no, d, trades, cfg, comp)
    (folder / "data.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    out = write_report(state, folder)
    print(f"\n보고서를 열었습니다: {out}")
    print("보고서 화면에서 값을 고치면 바로 다시 계산됩니다. 등기부의 근저당 금액 등은 직접 보충하세요.")
    webbrowser.open(out.as_uri())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"\n오류가 났습니다: {e}")
        print("이 화면을 캡처해서 Claude에게 보여주시면 고쳐드릴게요.")
    input("\n엔터를 누르면 닫힙니다.")
