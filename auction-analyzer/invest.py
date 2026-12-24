# -*- coding: utf-8 -*-
"""
투자 후보 + 수익 판단: results/매각결과.csv → results/투자판단.html

유찰된 물건은 보통 4~5주 뒤 최저가가 20~30% 내려간 채 다시 나옵니다.
그 '다음 기일' 물건마다
  1) 비슷한 낙찰 사례로 예상 낙찰가와 매각 확률을 구하고 (comps.py)
  2) 대출·취득세·보유비·매도 세금을 개인/매매사업자/법인으로 계산해 (invest_engine.js)
세후 순이익이 큰 순서로 보여 줍니다. 세금 계산은 브라우저에서 하므로 화면에서 가정을 바꾸면 바로 다시 계산됩니다.
"""
import json
import re
import webbrowser
from datetime import date, timedelta

import comps
import market

HERE = comps.HERE
OUT = HERE / "results" / "투자판단.html"
SITE = HERE.parent / "auction-site"      # Vercel 에 올리는 정적 사이트 폴더 (분석기 폴더 옆)
SHARE_WORD = "지분"
# 비고에 적힌 사람 이름은 가림 (웹에 올릴 수 있게)
NAME = re.compile(r"((?:임차인|임차권자|소유자|채무자|채권자|점유자|전차인)\s*:?\s*)(?!없음|있음|미상|불명|현황|조사|우선|전원|주택|한국|대한|본인|가족|일부|전부|겸|등)[가-힣]{2,3}(?=[\s,.)의으이은는과와(]|$)")
# 매수인이 보증금 등을 떠안을 수 있다는 문구 (comps.special 이 못 잡는 표현)
TAKEOVER = re.compile(r"대항할\s*수\s*있는|대항력\s*있는|대항력이\s*있는|매수인에게\s*인수|인수\s*(?:됨|됩니다|하여야|해야)")
# 임차인(보증기관)이 대항력을 포기해서 인수할 보증금이 없는 물건
WAIVED = re.compile(r"대항력[은을]?\s*포기")
# 토지 값을 크게 깎거나 되팔기 어렵게 만드는 표시들
LAND_DEFECT = re.compile(r"분묘|맹지|경계.{0,6}불분명|경계.{0,6}모호|측량을\s*요|법면|구거|현황\s*도로|도로.{0,4}이용\s*중|매각\s*제외|제시외\s*건물")


def reduction(r):
    """이 법원의 유찰 1회당 저감률(0.7 또는 0.8)을 최저가율에서 거꾸로 추정."""
    n, a, m = r["유찰횟수"], r["감정가"], r["최저가"]
    if n >= 1 and a and m:
        per = (m / a) ** (1 / n)
        return 0.7 if per < 0.75 else 0.8
    return 0.8


def ymd(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def load_json(name):
    f = HERE / "results" / name
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def nearby_index(rows):
    """낙찰된 사례를 (분류, 시도, 시군구) 와 (분류, 시도) 로 묶어 둠. 최근 것부터."""
    idx = {}
    for r in rows:
        if comps.is_sold(r) and r["감정가"]:
            idx.setdefault((r["분류"], r["시도"], r["시군구"]), []).append(r)
            idx.setdefault((r["분류"], r["시도"], ""), []).append(r)
            idx.setdefault((r["분류"], "", ""), []).append(r)
    for v in idx.values():
        v.sort(key=lambda x: x["매각기일"], reverse=True)
    return idx


def nearby(r, idx, limit=6):
    """주변 낙찰 사례: 같은 건물 → 같은 동 → 같은 시군구 → 같은 시도 (차량은 감정가가 비슷한 전국 차량).
    사례: [매각기일, 위치, 감정가, 낙찰가, 유찰횟수, 면적, 범위]
    요약: [범위, 건수, 낙찰가율(감정가 대비) 중앙값 %, 최저가 대비 배율 중앙값]"""
    me = lambda xs: [x for x in xs if x["key"] != r["key"]]
    if r["분류"] == "자동차":
        a = r["감정가"]
        pool = sorted((x for x in me(idx.get(("자동차", "", ""), [])) if 0.6 * a <= x["감정가"] <= 1.6 * a),
                      key=lambda x: abs(x["감정가"] - a))
        tiers, summary = [("감정가 비슷한 차량", pool)], ("감정가 비슷한 전국 차량", pool[:40])
    else:
        sgg = me(idx.get((r["분류"], r["시도"], r["시군구"]), []))
        sido = me(idx.get((r["분류"], r["시도"], ""), []))
        tiers = []
        if r.get("건물명"):
            tiers.append(("같은 건물", [x for x in sgg if x.get("건물명") == r["건물명"] and x.get("동") == r.get("동")]))
        if r.get("동"):
            tiers.append(("같은 동", [x for x in sgg if x.get("동") == r["동"]]))
        city = (r["시군구"] or "").split(" ")[0]          # '고양시 덕양구' → '고양시'
        same_city = [x for x in sido if (x.get("시군구") or "").split(" ")[0] == city] if city else []
        tiers += [(r["시군구"] or r["시도"], sgg), (city, same_city), (r["시도"], sido)]
        summary = ((r["시군구"], sgg[:40]) if len(sgg) >= 5 else (city, same_city[:40]) if len(same_city) >= 5
                   else (r["시도"], sido[:40]))
    out, seen = [], set()
    for name, xs in tiers:
        for x in xs:
            if len(out) >= limit:
                break
            if x["key"] in seen:
                continue
            seen.add(x["key"])
            loc = x.get("시군구", "") if r["분류"] == "자동차" else (x.get("건물명") or x.get("동") or x.get("시군구") or "")
            out.append([x["매각기일"], loc, round(x["감정가"] / 1e4), round(x["낙찰가"] / 1e4), x["유찰횟수"],
                        round(x["면적"], 1) if x["면적"] else 0, name])
    scope, pool = summary
    med = lambda v: sorted(v)[len(v) // 2] if v else 0
    return out, [scope, len(pool), round(med([x["낙찰가"] / x["감정가"] for x in pool]) * 100),
                 round(med([x["낙찰가"] / x["최저가"] for x in pool if x["최저가"]]), 3)]


# 법원 소분류코드 끝 두 자리 = 지목 (공간정보관리법의 28개 지목 순서)
JIMOK = dict(zip((f"{i:02d}" for i in range(1, 29)), (
    "전", "답", "과수원", "목장용지", "임야", "광천지", "염전", "대지", "공장용지", "학교용지", "주차장", "주유소용지", "창고용지", "도로",
    "철도용지", "제방", "하천", "구거", "유지", "양어장", "수도용지", "공원", "체육용지", "유원지", "종교용지", "사적지", "묘지", "잡종지")))


def jimok(r):
    """토지의 지목. 법원이 적은 용도가 한 가지로 분명하면 그것을, 아니면 소분류코드를 씁니다."""
    if r["분류"] != "토지":
        return ""
    code = str(r.get("소분류코드") or "")
    jm = JIMOK.get(code[-2:], "") if code.startswith("101") else ""
    use = r.get("용도") or ""
    if use in ("임야", "대지"):
        return use
    if use == "전답" and jm not in ("전", "답", "과수원"):
        return "전답"
    return jm


def candidates(rows):
    stats = comps.Stats()
    for r in rows:
        stats.add(r)
    idx = nearby_index(rows)
    rights, cars = load_json("권리정보.json"), load_json("차량정보.json")
    mk = market.Market()
    latest = {}
    for r in rows:
        k = (r["법원"], r["사건번호"], r["물건번호"])
        if k not in latest or r["매각기일"] > latest[k]["매각기일"]:
            latest[k] = r
    out = []
    for r in latest.values():
        if r["상태"] != "유찰" or not r["감정가"] or not r["최저가"]:
            continue
        if ymd(r["매각기일"]) + timedelta(days=35) < date.today() - timedelta(days=7):
            continue                                  # 다음 기일이 이미 지난 물건은 뺌
        cut = reduction(r)
        nxt = dict(r, 최저가=r["최저가"] * cut, 유찰횟수=r["유찰횟수"] + 1)
        m, p, used, n = stats.estimate(nxt)
        exp = nxt["최저가"] * m
        bigo = NAME.sub(lambda m: m.group(1) + "○○○", r.get("비고") or "")
        near, near_sum = nearby(r, idx)
        car = cars.get("|".join((r["key"].split("_")[0], r["사건번호"], str(r["물건번호"])))) if r["분류"] == "자동차" else None
        addr = r["주소"]
        if r["분류"] == "자동차":                       # 주소 칸은 소유자 사용본거지라서 쓰지 않음
            addr = " ".join(x for x in ((car or {}).get("차명", ""), f"{car['연식']}년식" if car and car.get("연식") else "") if x) or "차량"
        out.append([
            r["매각기일"], (ymd(r["매각기일"]) + timedelta(days=35)).strftime("%Y%m%d"),
            r["법원"], r["사건번호"], r["물건번호"], r["분류"], r["용도"], r["시도"], r["시군구"], r["동"], addr,
            round(r["감정가"] / 1e4), round(nxt["최저가"] / 1e4), round(exp / 1e4), round(p * 100), used, n,
            nxt["유찰횟수"], int(cut * 100), 1 if SHARE_WORD in bigo else 0,
            1 if (comps.special(r) and SHARE_WORD not in bigo) or (TAKEOVER.search(bigo) and not WAIVED.search(bigo)) else 0,
            round(r["면적"], 1) if r["면적"] else 0, bigo[:160],
            ",".join(sorted(set(m.group(0)[:6] for m in LAND_DEFECT.finditer(bigo)))),
            1 if WAIVED.search(bigo) else 0,
            1 if "재매각" in bigo else 0,
            near, near_sum,                                   # 26 주변 낙찰 사례, 27 요약
            rights.get(r["법원"] + "|" + r["사건번호"]),      # 28 이해관계인 종류 (rights.py)
            car,                                              # 29 차량 정보 (vehicles.py)
            mk.stats(r),                                      # 30 주변 매매·전세·월세 실거래 (market.py)
            "_".join(r["key"].split("_")[:2]),                # 31 사진 id = 법원코드_사건 (photos.py). build() 가 사진 없는 것은 0 으로 바꿈
            jimok(r),                                         # 32 지목 (대표 필지)
        ])
    return out


def build(open_browser=True):
    rows = comps.load()
    if not rows:
        print("results/매각결과.csv 가 없습니다. 먼저 3_collect 를 실행하세요.")
        return None
    data = candidates(rows)
    have = {f.stem for f in (SITE / "photos").glob("*.jpg")}      # photos.py 가 받아 둔 사진
    for row in data:
        if row[31] not in have:
            row[31] = 0
    dates = sorted({r["매각기일"] for r in rows})
    meta = {"기간": [dates[0], dates[-1]], "만든날": date.today().strftime("%Y%m%d"), "후보수": len(data)}
    tpl = (HERE / "invest_template.html").read_text(encoding="utf-8")
    engine = (HERE / "invest_engine.js").read_text(encoding="utf-8")
    js = ("<script>" + engine + "</script><script>window.__ROWS__=" +
          json.dumps(data, ensure_ascii=False).replace("</", "<\\/") +
          ";window.__META__=" + json.dumps(meta, ensure_ascii=False) + ";</script>")
    OUT.write_text(tpl.replace("<!--DATA-->", js), encoding="utf-8")
    # 웹사이트판: 페이지와 데이터를 나눠서 Vercel 정적 사이트로 올릴 수 있게
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "index.html").write_text(tpl.replace("<!--DATA-->", "<script>" + engine + "</script>"), encoding="utf-8")
    (SITE / "rows.json").write_text(json.dumps({"meta": meta, "rows": data}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"투자판단: {OUT}  (후보 {len(data):,}건)")
    print(f"웹사이트판: {SITE}")
    if open_browser:
        webbrowser.open(OUT.as_uri())
    return OUT


if __name__ == "__main__":
    build()
