# -*- coding: utf-8 -*-
"""
매각결과 대시보드 만들기: results/매각결과.csv → results/대시보드.html
각 물건마다 '그 물건을 빼고(또는 그 날 이전 데이터만으로)' 예측한 값을 함께 넣어 백테스트를 볼 수 있게 합니다.
"""
import json
import webbrowser

import comps

HERE = comps.HERE
OUT = HERE / "results" / "대시보드.html"


def build(open_browser=True):
    rows = comps.load()
    if not rows:
        print("results/매각결과.csv 가 없습니다. 먼저 3_collect 를 실행하세요.")
        return None
    res, detail = comps.backtest(rows)
    pred = {d["key"]: d for d in detail}
    data = []
    for r in rows:
        if r["분류"] not in comps.CATS or not r["감정가"] or not r["최저가"]:
            continue
        p = pred.get(r["key"], {})
        data.append([
            r["매각기일"], r["분류"], r["법원"], r["사건번호"], r["물건번호"], r["상태"], r["용도"],
            r["시도"], r["시군구"], r["동"], r["주소"], round(r["감정가"] / 1e4), round(r["최저가"] / 1e4),
            round(r["낙찰가"] / 1e4), r["유찰횟수"], 1 if comps.special(r) else 0,
            round(p["예상가"] / 1e4) if p else 0, p.get("근거", ""), p.get("사례수", 0), r["비고"][:120],
        ])
    meta = {"방식": res["전체"]["방식"], "기간": [min(d[0] for d in data), max(d[0] for d in data)] if data else ["", ""],
            "구간": {k: v.get("구간") for k, v in res.items()}}
    tpl = (HERE / "dashboard_template.html").read_text(encoding="utf-8")
    js = "<script>window.__ROWS__=" + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + \
         ";window.__META__=" + json.dumps(meta, ensure_ascii=False) + ";</script>"
    OUT.write_text(tpl.replace("<!--DATA-->", js), encoding="utf-8")
    print(f"대시보드: {OUT}")
    if open_browser:
        webbrowser.open(OUT.as_uri())
    return OUT


if __name__ == "__main__":
    build()
