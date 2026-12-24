# -*- coding: utf-8 -*-
"""
권리분석 보조 자료: 다음 기일 후보 사건마다 법원 사건 정보에서 '이해관계인 종류'를 세어 results/권리정보.json 에 쌓습니다.
(임차인·임차권자·전세권자·가등기권자·가처분권자·유치권자 등이 있는지로 위험 신호를 냅니다.)
지분 매각 사건은 '공유자'가 몇 명인지 보려고 하자 여부와 상관없이 모두 조회합니다.
한 번 받은 사건은 다시 받지 않습니다. 이름은 저장하지 않습니다.

    python rights.py          # 과다유찰·하자 토지·자동차를 뺀 후보 사건과 지분 사건 전부 (보통 수천 건, 1건 1~2초)
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

import auction
import comps
import invest

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "권리정보.json"


def parse(info):
    base = info.get("dma_csBasInf") or {}
    kinds = Counter((x.get("auctnIntrpsDvsNm") or "").strip() for x in info.get("dlt_rletCsIntrpsLst") or [])
    kinds.pop("", None)
    return {
        "사건": base.get("csNm") or "",                       # 부동산임의경매 / 부동산강제경매
        "청구액": round((base.get("clmAmt") or 0) / 1e4),       # 만원
        "관계인": dict(kinds),
        "중복": len(info.get("dlt_dpcnMrgTrnscsCsRlet") or []),   # 중복·병합 사건 수
    }


def main():
    rows = comps.load()
    code_of = {(r["법원"], r["사건번호"]): r["key"].split("_")[0] for r in rows}   # key 앞부분이 법원 코드
    cand = invest.candidates(rows)
    cache = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    want = sorted({(r[2], r[3]) for r in cand
                   if r[5] != "자동차" and (r[19] or (r[12] / r[11] >= .25 and not r[23]))})   # 지분은 공유자 수를 보려고 모두 조회
    todo = [k for k in want if "|".join(k) not in cache and code_of.get(k)]
    share = {(r[2], r[3]) for r in cand if r[19]}
    todo.sort(key=lambda k: k not in share)          # 지분 사건부터 (공유자 수가 급함)
    print(f"후보 사건 {len(want)}건 중 새로 조회할 것 {len(todo)}건 (그중 지분 {sum(k in share for k in todo)}건 먼저)")
    OUT.parent.mkdir(exist_ok=True)
    for n, (court, case_no) in enumerate(todo, 1):
        try:
            info = auction.case_info(code_of[(court, case_no)], case_no)
        except Exception:
            info = None
        if info:
            cache[court + "|" + case_no] = parse(info)
        if n % 25 == 0:
            OUT.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            print(f"  {n}/{len(todo)}", flush=True)
        time.sleep(0.8)                         # 법원 사이트에 부담 주지 않게
    OUT.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    print(f"저장: {OUT} ({len(cache)}건)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"\n오류: {e}")
        sys.exit(1)
