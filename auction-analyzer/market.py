# -*- coding: utf-8 -*-
"""
주변 시세: 국토부 실거래가(매매 + 전월세)를 후보 물건이 있는 시군구·종류별로 받아 results/시세/ 에 쌓고,
물건마다 '비슷한 면적의 매매가·전세가·월세' 중앙값을 냅니다. (invest.py 가 사이트에 싣습니다)

필요한 공공데이터포털(data.go.kr) 활용신청 — config.txt 의 API_KEY 하나로 모두 씁니다:
  매매  : 아파트 RTMSDataSvcAptTrade, 연립다세대 RTMSDataSvcRHTrade, 오피스텔 RTMSDataSvcOffiTrade, 단독다가구 RTMSDataSvcSHTrade
  전월세: 아파트 RTMSDataSvcAptRent,  연립다세대 RTMSDataSvcRHRent,  오피스텔 RTMSDataSvcOffiRent,  단독다가구 RTMSDataSvcSHRent
신청이 안 된 서비스는 건너뛰고 마지막에 목록을 알려 줍니다.

    python market.py
"""
import csv
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
CACHE = HERE / "results" / "시세"
MONTHS = 6
SVC = {   # 분류: (매매, 전월세, 이름 태그, 면적 태그)
    "아파트": ("RTMSDataSvcAptTrade", "RTMSDataSvcAptRent", "aptNm", "excluUseAr"),
    "빌라": ("RTMSDataSvcRHTrade", "RTMSDataSvcRHRent", "mhouseNm", "excluUseAr"),
    "오피스텔": ("RTMSDataSvcOffiTrade", "RTMSDataSvcOffiRent", "offiNm", "excluUseAr"),
    "주택": ("RTMSDataSvcSHTrade", "RTMSDataSvcSHRent", "", "totalFloorAr"),
}


def months(n=MONTHS):
    t = date.today()
    y, m, out = t.year, t.month, []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def sgg_codes():
    rows = list(csv.DictReader(open(HERE / "sigungu.csv", encoding="utf-8")))
    return {(r["시도명"][:2], r["시군구명"].replace(" ", "")): r["시군구코드"] for r in rows}


# 표에 없는 이름 → 실거래가 신고에 쓰이는 옛 시군구 (2026년 새로 생긴 구는 옛 구 코드로 근사)
SGG_ALIAS = {("인천", "남구"): "미추홀구", ("인천", "제물포구"): "중구", ("인천", "영종구"): "중구",
             ("인천", "서해구"): "서구", ("인천", "검단구"): "서구", ("충청", "청원군"): "청주시청원구",
             ("경기", "화성시만세구"): "화성시", ("경기", "화성시병점구"): "화성시", ("경기", "화성시동탄구"): "화성시",
             ("경기", "화성시효행구"): "화성시"}


def code_of(codes, sido, sgg):
    s, g = (sido or "")[:2], (sgg or "").replace(" ", "")
    if s == "세종":
        return "36110"
    g = SGG_ALIAS.get((s, g), g)
    if (s, g) in codes:
        return codes[(s, g)]
    if sido == "전라북도":
        s = "전북"
    elif sido and sido.startswith("전남"):                # 전남광주통합특별시
        hit = codes.get(("전라", g)) or codes.get(("광주", g))
        if hit:
            return hit
    if (s, g) in codes:
        return codes[(s, g)]
    same = [v for (a, b), v in codes.items() if b == g]   # 시군구 이름이 하나뿐이면 그걸로
    return same[0] if len(same) == 1 else None


def num(v):
    try:
        return float(re.sub(r"[^\d.]", "", v or "") or 0)
    except ValueError:
        return 0.0


def fetch(key, svc, sgg, ym):
    """한 달치를 받아 [{...}] 로 돌려줌. 신청 안 된 서비스면 'denied'."""
    items, page = [], 1
    while True:
        r = requests.get(f"https://apis.data.go.kr/1613000/{svc}/get{svc}",
                         params={"serviceKey": key, "LAWD_CD": sgg, "DEAL_YMD": ym, "pageNo": page, "numOfRows": 1000},
                         timeout=30)
        if "SERVICE_KEY_IS_NOT_REGISTERED" in r.text or r.status_code in (401, 403):
            return "denied"
        root = ET.fromstring(r.text)
        code = (root.findtext(".//resultCode") or "").strip()
        if code not in ("00", "000", ""):
            raise RuntimeError(f"{svc} {code} {root.findtext('.//resultMsg')}")
        got = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
        items += got
        total = int(root.findtext(".//totalCount") or 0)
        if len(items) >= total or not got:
            return items
        page += 1


def slim(kind, svc, items):
    """필요한 칸만: [동, 단지, 면적, 금액(매매) | 보증금, 월세]"""
    _, rent, name, area = SVC[kind]
    out = []
    for it in items:
        if (it.get("cdealType") or "").upper() == "O":       # 해제된 거래
            continue
        base = [it.get("umdNm", ""), it.get(name, "") if name else "", num(it.get(area))]
        if svc == rent:
            out.append(base + [num(it.get("deposit")), num(it.get("monthlyRent"))])
        else:
            out.append(base + [num(it.get("dealAmount"))])
    return out


def main():
    sys.path.insert(0, str(HERE))
    import auction, comps, invest
    key = auction.load_config()["API_KEY"]
    if not key:
        print("config.txt 에 API_KEY 가 없습니다.")
        return
    codes = sgg_codes()
    want = sorted({(r[5], code_of(codes, r[7], r[8])) for r in invest.candidates(comps.load())
                   if r[5] in SVC and code_of(codes, r[7], r[8])})
    CACHE.mkdir(parents=True, exist_ok=True)
    yms, cur = months(), months(2)              # 이번 달·지난달은 신고가 계속 들어와서 매번 다시 받음
    denied = set()
    jobs = [(k, s, svc, ym) for k, s in want for svc in SVC[k][:2] for ym in yms]
    jobs = [j for j in jobs if j[3] in cur or not (CACHE / f"{j[2]}_{j[1]}_{j[3]}.json").exists()]
    print(f"시군구·종류 {len(want)}곳, 받을 것 {len(jobs)}건")
    for n, (kind, sgg, svc, ym) in enumerate(jobs, 1):
        if svc in denied:
            continue
        try:
            got = fetch(key, svc, sgg, ym)
        except Exception as e:
            print(f"\n  {svc} {sgg} {ym}: {e}")
            continue
        if got == "denied":
            denied.add(svc)
            print(f"\n  ! {svc} 활용신청이 안 되어 있어 건너뜁니다.")
            continue
        (CACHE / f"{svc}_{sgg}_{ym}.json").write_text(json.dumps(slim(kind, svc, got), ensure_ascii=False), encoding="utf-8")
        if n % 20 == 0:
            print(f"  {n}/{len(jobs)}", flush=True)
        time.sleep(0.15)
    print("완료.")
    if denied:
        print("\n공공데이터포털(data.go.kr)에서 아래 서비스를 '활용신청' 하세요 (보통 바로 승인, 반영까지 1~2시간):")
        for s in sorted(denied):
            print("  -", s)


# ------------------------------------------------------------------ invest.py 에서 쓰는 부분
class Market:
    """캐시를 읽어 물건마다 매매·전세·월세 중앙값을 냅니다."""
    def __init__(self):
        self.codes = sgg_codes()
        self.data = {}
        if CACHE.exists():
            keep = set(months())
            for f in CACHE.glob("*.json"):
                svc, sgg, ym = f.stem.rsplit("_", 2)
                if ym in keep:
                    try:
                        self.data.setdefault((svc, sgg), []).extend(json.loads(f.read_text(encoding="utf-8")))
                    except ValueError:
                        pass

    def stats(self, r):
        """r = 매각결과.csv 의 한 줄(dict)"""
        kind = r["분류"] if r["분류"] in SVC else None
        sgg = code_of(self.codes, r["시도"], r["시군구"]) if kind else None
        if not sgg:
            return None
        trade, rent = SVC[kind][:2]
        area, dong = r["면적"] or 0, r.get("동") or ""
        bld = re.sub(r"\s|아파트$", "", r.get("건물명") or "")

        def pick(rows):
            """같은 단지 → 같은 동 → 시군구 순으로, 면적 ±25% 안에서 3건 이상인 첫 범위"""
            if area:
                rows = [x for x in rows if x[2] and abs(x[2] - area) <= area * 0.25] or []
            tiers = []
            if bld:
                tiers.append(("같은 단지", [x for x in rows if x[1] and x[0] == dong and
                                            (lambda n: n and (n in bld or bld in n))(re.sub(r"\s|아파트$", "", x[1]))]))
            if dong:
                tiers.append((f"{dong}", [x for x in rows if x[0] == dong]))
            tiers.append((r["시군구"], rows))
            for name, xs in tiers:
                if len(xs) >= 3:
                    return name, xs
            return None, []

        med = lambda v: sorted(v)[len(v) // 2]
        out = {}
        sc, xs = pick(self.data.get((trade, sgg), []))
        if xs:
            out["매매"] = [round(med([x[3] for x in xs])), len(xs), sc]
        rows = self.data.get((rent, sgg), [])
        sc, xs = pick([x for x in rows if x[4] == 0])
        if xs:
            out["전세"] = [round(med([x[3] for x in xs])), len(xs), sc]
        sc, xs = pick([x for x in rows if x[4] > 0])
        if xs:
            out["월세"] = [round(med([x[3] for x in xs])), round(med([x[4] for x in xs])), len(xs), sc]
        return out or None


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
