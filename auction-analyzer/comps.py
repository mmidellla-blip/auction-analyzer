# -*- coding: utf-8 -*-
"""
비슷한 낙찰 사례로 낙찰가 예측 + 백테스트

예측하는 값은 '낙찰가 ÷ 최저가' 배율입니다. 입찰자들은 최저가를 기준으로 쓰기 때문에
감정가 대비 비율보다 물건끼리 비교가 잘 됩니다.
비슷한 사례는 같은 단지 → 같은 동 → 같은 구 → 같은 시도 → 전국 순으로 좁혀 가고,
사례가 적은 단계는 위 단계 평균 쪽으로 당겨서(축소 추정) 몇 건에 휘둘리지 않게 합니다.
같은 분류(아파트/빌라/주택/토지), 같은 최저가율 구간, 특수물건 여부가 같은 것끼리만 비교합니다.
(이 묶음과 SHRINK 값은 2026-10 첫 수집분 백테스트로 골랐습니다. 데이터가 쌓이면 다시 비교해 볼 만합니다.)
"""
import csv
import math
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSV = HERE / "results" / "매각결과.csv"
CATS = ("아파트", "빌라", "주택", "토지")
SOLD = ("매각", "매각허가", "대금납부", "배당종결")
SHRINK = 4          # 사례가 이 정도 있으면 위 단계와 반반 섞음
LOG_CAP = math.log(3)
# 값이 크게 깎이는 권리상 문제만. 농지취득자격증명·제시외 건물·분묘·맹지는 토지에 흔해서 넣지 않음
SPECIAL_RE = re.compile(r"지분|유치권|법정지상권|대지권\s*미등기|대지권\s*없음|선순위|인수")


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def load(path=CSV):
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("감정가", "최저가", "낙찰가", "면적"):
            r[k] = num(r.get(k))
        r["유찰횟수"] = int(num(r.get("유찰횟수")))
    return rows


def special(r):
    return bool(SPECIAL_RE.search(r.get("비고") or ""))


def band(r):
    """최저가율 구간. 유찰 횟수보다 법원별 저감률(20%/30%) 차이를 덜 탑니다."""
    x = r["최저가"] / r["감정가"] if r["감정가"] else 1
    return 0 if x > .95 else 1 if x > .75 else 2 if x > .55 else 3 if x > .4 else 4


def levels(r):
    """넓은 것부터 좁은 것 순서의 비교 범위 키 (전국 → 시도 → 구 → 동 → 단지)."""
    g = (r["분류"], band(r), special(r))
    out = [g]
    if r.get("시도"):
        out.append(g + (r["시도"],))
        if r.get("시군구"):
            out.append(g + (r["시도"], r["시군구"]))
            if r.get("동"):
                out.append(g + (r["시도"], r["시군구"], r["동"]))
                if r.get("건물명") and r["분류"] in ("아파트", "빌라"):
                    out.append(g + (r["시도"], r["시군구"], r["동"], r["건물명"]))
    return out


def is_sold(r):
    return r["상태"] in SOLD and r["낙찰가"] > 0 and r["최저가"] > 0


def is_result(r):
    return r["상태"] in SOLD + ("유찰",) and r["최저가"] > 0


class Stats:
    """범위별 합계. 사건 하나를 빼고 다시 계산할 수 있게 더하기/빼기만 씁니다."""

    def __init__(self):
        self.s = defaultdict(lambda: [0, 0.0, 0, 0])    # [낙찰건수, log배율합, 결과건수, 낙찰건수(매각률용)]

    def add(self, r, sign=1):
        for key in levels(r):
            st = self.s[key]
            if is_sold(r):
                st[0] += sign
                st[1] += sign * min(LOG_CAP, max(0.0, math.log(r["낙찰가"] / r["최저가"])))
            if is_result(r):
                st[2] += sign
                st[3] += sign * is_sold(r)

    def estimate(self, r):
        """(예상 배율, 매각 확률, 근거 설명, 가장 좁은 범위의 사례 수)"""
        mu, p, used, n_used = None, None, "전국", 0
        names = ["전국", "시도", "구", "동", "단지"]
        for i, key in enumerate(levels(r)):
            n, sm, nr, ns = self.s.get(key, (0, 0.0, 0, 0))
            if mu is None:
                mu = sm / n if n else 0.05
                p = ns / nr if nr else 0.5
                n_used = n
                continue
            if n:
                mu = (sm + SHRINK * mu) / (n + SHRINK)
                used, n_used = names[i], n
            if nr:
                p = (ns + SHRINK * p) / (nr + SHRINK)
        return math.exp(mu), p, used, n_used


def comps_for(r, rows, limit=12):
    """보고서에 보여줄 비슷한 낙찰 사례 (가까운 범위부터)."""
    keys = levels(r)
    pool = [x for x in rows if is_sold(x) and x["사건번호"] != r.get("사건번호")]
    out = []
    for key in reversed(keys):
        for x in pool:
            if x not in out and key in levels(x):
                out.append(x)
        if len(out) >= limit:
            break
    return out[:limit]


def predict(r, rows, stats=None):
    """r: 감정가·최저가·유찰횟수·분류·시도·시군구·동·건물명(·비고)이 든 dict (원 단위)."""
    if stats is None:
        stats = Stats()
        for x in rows:
            if x["사건번호"] != r.get("사건번호"):
                stats.add(x)
    m, p, used, n = stats.estimate(r)
    price = r["최저가"] * m
    return {"배율": m, "예상가": price, "감정가율": price / r["감정가"] * 100 if r["감정가"] else 0,
            "매각확률": p, "근거": used, "사례수": n}


# ---------------------------------------------------------------- 백테스트
def pct(a, q):
    if not a:
        return 0.0
    s = sorted(a)
    i = (len(s) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return s[lo] + (s[hi] - s[lo]) * (i - lo)


def backtest(rows, base_rate=85.0):
    """
    낙찰된 물건 하나하나를, 그 물건이 없다고 치고 예측해 실제와 비교합니다.
    매각기일이 4주 이상 쌓였으면 '그 날 이전 데이터만' 써서 예측합니다(실전과 같은 조건).
    """
    rows = [r for r in rows if r["분류"] in CATS and r["최저가"] > 0 and r["감정가"] > 0]
    dates = sorted({r["매각기일"] for r in rows})
    walk = bool(dates) and _weeks(dates) >= 4
    preds = []
    stats = Stats()
    if walk:
        by_date = defaultdict(list)
        for r in rows:
            by_date[r["매각기일"]].append(r)
        warm = dates[0]
        for d in dates:
            today = by_date[d]
            if _days(warm, d) >= 14:          # 처음 2주는 학습만
                for r in today:
                    if is_result(r):
                        preds.append((r, stats.estimate(r)))
            for r in today:
                stats.add(r)
    else:
        for r in rows:
            stats.add(r)
        by_case = defaultdict(list)
        for r in rows:
            by_case[r["사건번호"] + r["법원"]].append(r)
        for group in by_case.values():
            for r in group:
                stats.add(r, -1)
            for r in group:
                if is_result(r):
                    preds.append((r, stats.estimate(r)))
            for r in group:
                stats.add(r)

    # 전국 평균 배율 (기준선 2)
    nat = defaultdict(list)
    for r in rows:
        if is_sold(r):
            nat[r["분류"]].append(r["낙찰가"] / r["최저가"])
    nat = {k: pct(v, 0.5) for k, v in nat.items()}

    out, detail = {}, []
    for cat in CATS + ("전체",):
        ps = [(r, e) for r, e in preds if cat == "전체" or r["분류"] == cat]
        sold = [(r, e) for r, e in ps if is_sold(r)]
        res = {"방식": "시간순" if walk else "한 건씩 빼고", "결과수": len(ps), "낙찰수": len(sold)}
        if sold:
            errs = {"모델": [], "감정가×낙찰가율": [], "최저가×전국배율": []}
            logres = []
            for r, (m, p, used, n) in sold:
                actual = r["낙찰가"]
                model = r["최저가"] * m
                b1 = max(r["최저가"], r["감정가"] * base_rate / 100)
                b2 = r["최저가"] * nat.get(r["분류"], 1.1)
                errs["모델"].append((model - actual) / actual * 100)
                errs["감정가×낙찰가율"].append((b1 - actual) / actual * 100)
                errs["최저가×전국배율"].append((b2 - actual) / actual * 100)
                logres.append(math.log(actual / model))
                if cat == "전체":
                    detail.append({"key": r["key"], "예상가": round(model), "오차율": round((model - actual) / actual * 100, 1),
                                   "근거": used, "사례수": n, "매각확률": round(p * 100)})
            for k, e in errs.items():
                a = [abs(x) for x in e]
                res[k] = {"중앙오차": round(pct(a, .5), 1), "평균오차": round(sum(a) / len(a), 1),
                          "5%이내": round(sum(x <= 5 for x in a) / len(a) * 100), "10%이내": round(sum(x <= 10 for x in a) / len(a) * 100),
                          "치우침": round(pct(e, .5), 1)}
            res["구간"] = [round(math.exp(pct(logres, .1)), 3), round(math.exp(pct(logres, .9)), 3)]
            inside = sum(1 for r, (m, *_ ) in sold
                         if r["최저가"] * m * res["구간"][0] <= r["낙찰가"] <= r["최저가"] * m * res["구간"][1])
            res["구간적중"] = round(inside / len(sold) * 100)
        # 매각 여부 예측: 매각확률 50% 기준
        if ps:
            hit = sum(1 for r, e in ps if (e[1] >= 0.5) == is_sold(r))
            res["매각여부적중"] = round(hit / len(ps) * 100)
            res["실제매각률"] = round(len(sold) / len(ps) * 100)
        out[cat] = res
    return out, detail


def _days(a, b):
    from datetime import date
    da = date(int(a[:4]), int(a[4:6]), int(a[6:]))
    db = date(int(b[:4]), int(b[4:6]), int(b[6:]))
    return (db - da).days


def _weeks(dates):
    return _days(dates[0], dates[-1]) // 7 + 1


if __name__ == "__main__":
    import json
    rows = load()
    res, _ = backtest(rows)
    print(json.dumps(res, ensure_ascii=False, indent=1))
