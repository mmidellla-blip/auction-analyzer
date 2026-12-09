# -*- coding: utf-8 -*-
"""
법원경매 매각결과 수집기

법원경매정보 사이트의 '매각결과검색'은 최근 1주일 정도만 보여줍니다.
이 스크립트를 일주일에 한 번 이상 돌리면 results/매각결과.csv 에 결과가 계속 쌓입니다.
(토지·건물·자동차. 같은 물건·같은 매각기일은 한 줄로 합칩니다.)
"""
import csv
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "매각결과.csv"
URL = "https://www.courtauction.go.kr/pgj/pgjsearch/selectDspslSchdRsltSrch.on"
PAGE = 50
STAT = {"02": "매각", "03": "유찰", "04": "매각허가", "05": "매각불허가", "06": "대금납부",
        "07": "배당종결", "08": "취하", "09": "취소", "10": "기각", "11": "정지", "12": "변경"}

FIELDS = ["key", "매각기일", "법원", "사건번호", "물건번호", "상태", "용도", "분류", "대분류코드", "중분류코드", "소분류코드",
          "시도", "시군구", "동", "지번", "건물명", "주소", "면적", "감정가", "최저가", "낙찰가", "유찰횟수",
          "최저가율", "낙찰가율", "비고", "x", "y"]

S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json",
                  "Content-Type": "application/json;charset=UTF-8",
                  "Referer": "https://www.courtauction.go.kr/pgj/index.on"})


def query(page, lcl):
    info = {k: "" for k in ("cortOfcCd jdbnCd csNo rprsAdongSdCd rprsAdongSggCd rprsAdongEmdCd rdnmSdCd rdnmSggCd "
                            "rdnmNo auctnGdsStatCd mclDspslGdsLstUsgCd sclDspslGdsLstUsgCd dspslAmtMin dspslAmtMax "
                            "aeeEvlAmtMin aeeEvlAmtMax flbdNcntMin flbdNcntMax lafjOrderBy").split()}
    info.update({"statNum": "3", "pgmId": "PGJ158M01", "cortStDvs": "1", "lclDspslGdsLstUsgCd": lcl})
    body = {"dma_pageInfo": {"pageNo": page, "pageSize": PAGE, "bfPageNo": "", "startRowNo": "", "totalCnt": "",
                             "totalYn": "Y", "groupTotalCount": ""}, "dma_srchGdsDtlSrchInfo": info}
    for wait in (2, 10, 30, 60):
        try:
            d = S.post(URL, json=body, timeout=30).json().get("data")
            if d:
                return int(d["dma_pageInfo"]["totalCnt"] or 0), d.get("dlt_srchResult") or []
        except Exception:
            pass
        time.sleep(wait)     # 사이트가 "잠시 후 다시" 하면 점점 길게 기다림
    raise RuntimeError(f"{page}쪽을 받지 못했습니다. 잠시 뒤 다시 실행하세요.")


def category(r):
    """아파트 / 빌라 / 주택 / 토지 / 오피스텔 / 자동차 / 기타"""
    nm = r.get("dspslUsgNm") or ""
    if r.get("lclsUtilCd") == "30000" or nm.startswith("자동차"):
        return "자동차"
    if "아파트" in nm:
        return "아파트"
    if any(k in nm for k in ("다세대", "연립", "빌라", "도시형")):
        return "빌라"
    if any(k in nm for k in ("단독", "다가구", "주택")):
        return "주택"
    if "오피스텔" in nm:
        return "오피스텔"
    if any(k in nm for k in ("상가", "근린", "자동차", "중기")):
        return "기타"
    if r.get("lclsUtilCd") == "10000" or any(k in nm for k in ("대지", "임야", "전답")):
        return "토지"
    return "기타"


def to_row(r):
    n = lambda k: int(r.get(k) or 0)
    A, M, P = n("gamevalAmt"), n("minmaePrice"), n("maeAmt")
    try:
        area = float((r.get("areaList") or "").split("㎡")[0].replace(",", "").split()[-1])
    except (ValueError, IndexError):
        area = ""
    return {
        "key": f"{r['boCd']}_{r['saNo']}_{r['maemulSer']}_{r['maeGiil']}",
        "매각기일": r["maeGiil"], "법원": r.get("jiwonNm", ""), "사건번호": r["srnSaNo"], "물건번호": r["maemulSer"],
        "상태": STAT.get(r.get("mulStatcd"), r.get("mulStatcd")), "용도": r.get("dspslUsgNm", ""), "분류": category(r),
        "대분류코드": r.get("lclsUtilCd", ""), "중분류코드": r.get("mclsUtilCd", ""), "소분류코드": r.get("sclsUtilCd", ""),
        "시도": r.get("hjguSido", ""), "시군구": r.get("hjguSigu", ""), "동": r.get("hjguDong", ""),
        "지번": r.get("daepyoLotno", ""), "건물명": (r.get("buldNm") or "").strip(),
        "주소": (r.get("printSt") or "").strip(), "면적": area,
        "감정가": A, "최저가": M, "낙찰가": P, "유찰횟수": n("yuchalCnt"),
        "최저가율": round(M / A * 100, 1) if A else "", "낙찰가율": round(P / A * 100, 1) if A and P else "",
        "비고": " ".join((r.get("mulBigo") or "").split())[:300],
        "x": r.get("xCordi", ""), "y": r.get("yCordi", ""),
    }


def main():
    OUT.parent.mkdir(exist_ok=True)
    old = {}
    if OUT.exists():
        with open(OUT, encoding="utf-8-sig", newline="") as f:
            old = {row["key"]: row for row in csv.DictReader(f)}
    new = {}
    kinds = [("10000", "토지"), ("20000", "건물"), ("30000", "자동차")]
    if len(sys.argv) > 1:                           # 예: python collect_results.py 자동차
        kinds = [k for k in kinds if k[1] in sys.argv[1:]]
    for lcl, name in kinds:
        total, rows = query(1, lcl)
        pages = (total + PAGE - 1) // PAGE
        print(f"{name}: {total:,}건 ({pages}쪽)")
        for p in range(1, pages + 1):
            if p > 1:
                time.sleep(1)
                _, rows = query(p, lcl)
            for r in rows:
                row = to_row(r)
                new.setdefault(row["key"], row)    # 목록이 여러 줄이면 첫 줄만
            print(f"\r  {p}/{pages}쪽", end="", flush=True)
        print()
    added = sum(1 for k in new if k not in old)
    old.update(new)                                 # 상태가 바뀐 건(매각→허가 등)은 최신으로
    rows = sorted(old.values(), key=lambda r: (r["매각기일"], r["key"]), reverse=True)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\n새로 {added:,}건 추가, 전체 {len(rows):,}건 → {OUT}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"\n오류: {e}")
        sys.exit(1)
