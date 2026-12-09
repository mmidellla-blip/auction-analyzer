# -*- coding: utf-8 -*-
"""
차량 경매 후보의 차명·연식·연료·보관 장소를 법원 사건 정보에서 가져와 results/차량정보.json 에 쌓습니다.
(매각결과 목록에는 차종·연식이 없어서 사건마다 한 번씩 조회합니다. 한 번 받은 사건은 다시 받지 않습니다.)

등록번호·차대번호·소유자 주소(사용본거지)는 저장하지 않습니다.
    python vehicles.py
"""
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import auction
import comps

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "차량정보.json"


def ymd(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def targets(rows):
    """다음 기일이 아직 안 지난 유찰 차량 (사건·물건별 최신 회차만)."""
    latest = {}
    for r in rows:
        if r["분류"] != "자동차":
            continue
        k = (r["key"].split("_")[0], r["사건번호"], r["물건번호"])
        if k not in latest or r["매각기일"] > latest[k]["매각기일"]:
            latest[k] = r
    today = date.today()
    return [(k, r) for k, r in latest.items()
            if r["상태"] == "유찰" and ymd(r["매각기일"]) + timedelta(days=35) >= today - timedelta(days=7)]


def parse(info, seq):
    objs = info.get("dlt_rletCsDspslObjctLst") or []
    goods = info.get("dlt_dspslGdsDspslObjctLst") or []
    g = next((x for x in goods if str(x.get("dspslGdsSeq")) == str(seq)), goods[0] if goods else {})
    o = next((x for x in objs if x.get("dspslObjctSeq") == g.get("dspslObjctSeq")), objs[0] if objs else {})
    dtl = o.get("bldDtlDts") or g.get("bldDtlDts") or ""
    year = re.search(r"연\s*식\s*:\s*(\d{4})", dtl)
    place = re.search(r"보관\s*장소\s*:\s*([^\n]+)", dtl)
    place = place.group(1).strip() if place else ""
    # 보관 장소는 시·군·구까지만 (개인 주소일 수 있어서) + 주차장·보관소인지 여부
    words = place.split()
    area = " ".join(words[:2]) if words else ""
    lot = bool(re.search(r"주차장|보관소|공영|견인|사업소|공터|야적장", place))
    rmk = g.get("dspslGdsRmk") or ""
    fuel = next((f for f in ("디젤", "경유", "휘발유", "가솔린", "LPG", "엘피지", "전기", "하이브리드") if f in rmk + dtl), "")
    return {
        "차명": (o.get("bldNm") or g.get("bldNm") or "").strip(),
        "연식": int(year.group(1)) if year else 0,
        "연료": fuel,
        "보관지역": area,
        "보관소": lot,
        "종류": o.get("auctnLstNm") or "",
        "사건": (info.get("dma_csBasInf") or {}).get("csNm") or "",
    }


def main():
    rows = comps.load()
    cache = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [(k, r) for k, r in targets(rows) if "|".join(map(str, k)) not in cache]
    print(f"차량 후보 {len(targets(rows))}건 중 새로 조회할 것 {len(todo)}건")
    for n, ((code, case_no, seq), r) in enumerate(todo, 1):
        info = auction.case_info(code, case_no)
        if info:
            cache["|".join(map(str, (code, case_no, seq)))] = parse(info, seq)
        print(f"\r  {n}/{len(todo)}", end="", flush=True)
        if n % 20 == 0:
            OUT.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
        time.sleep(1)                           # 법원 사이트에 부담 주지 않게
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"\n저장: {OUT} ({len(cache)}건)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"\n오류: {e}")
        sys.exit(1)
