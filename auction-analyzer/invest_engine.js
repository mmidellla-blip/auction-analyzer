/* 1인 회사 투자 판단 엔진: 대출 한도 + 취득세 + 보유비 + 매도 세금(개인 / 매매사업자 / 법인) → 세후 순이익
 *
 * 규칙은 2026-12 기준으로 조사한 내용입니다. 바뀌면 RULES 만 고치면 됩니다.
 * 확인이 덜 된 항목은 note 에 "확인 필요"로 적어 두었습니다. 입찰 전 세무사·은행에 꼭 확인하세요.
 * 금액 단위: 만원
 */
(function (root) {
  "use strict";

  const RULES = {
    asOf: "2026-12",
    // 10.15 대책(2025) 규제지역 = 조정대상·투기과열·토지거래허가. 서울 전역 + 경기 12곳
    regulated: {
      "서울특별시": "*",
      "경기도": ["과천시", "광명시", "성남시 분당구", "성남시 수정구", "성남시 중원구", "수원시 영통구", "수원시 장안구",
                 "수원시 팔달구", "안양시 동안구", "용인시 수지구", "의왕시", "하남시"],
    },
    capital: ["서울특별시", "경기도", "인천광역시"],
    // 기본세율(종합소득·양도 공통): [과표 상한(만원), 세율, 누진공제(만원)]
    brackets: [[1400, .06, 0], [5000, .15, 126], [8800, .24, 576], [15000, .35, 1544], [30000, .38, 1994],
               [50000, .40, 2594], [100000, .42, 3594], [Infinity, .45, 6594]],
    corpBrackets: [[20000, .10], [2000000, .20], [Infinity, .22]],   // 2026년 법인세율(10/20/22) — 확인 필요
    corpExtra: { 주택: .20, 토지: .10 },        // 토지등양도소득 추가과세(비사업용토지 2027년 20%로 인상안 — 확인 필요)
    shortRate: { 주택: [.70, .60], 비주택: [.50, .40], 토지: [.50, .40] },   // [1년 미만, 2년 미만]
    multiSurcharge: { 2: .20, 3: .30 },        // 규제지역 다주택 중과 (2026-05-10 양도분부터 다시 적용)
    basicDeduction: 250,                       // 양도소득 기본공제
    localTax: .10,                             // 지방소득세
    dividendTax: .154,                         // 법인 이익을 배당으로 꺼낼 때(2천만 이하 분리과세)
    // 비주택 LTV: 규제지역(토지거래허가구역)은 40%, 그 밖 70%. 2금융 경락대출은 80%까지 나오기도 함 — 은행 확인
    ltv: {
      지분: 0,
      비주택: { reg: 40, other: 70 },
      토지: { reg: 40, other: 50 },             // 전·답·임야는 은행 감정이 낮아 낙찰가의 50% 안팎 — 대지는 더 나옴
      주택: { none: { reg: 40, other: 70 }, own: { capital: 0, reg: 0, other: 60 } },
      capitalHouseCap: 60000,                  // 수도권 주담대 최대 6억
    },
  };

  const HOUSE = ["아파트", "빌라", "주택"];

  function isRegulated(sido, sigungu) {
    const r = RULES.regulated[sido];
    if (!r) return false;
    if (r === "*") return true;
    return r.some(x => (sigungu || "").startsWith(x));
  }
  const isCapital = sido => RULES.capital.includes(sido);

  function progressive(base, brackets) {
    if (base <= 0) return 0;
    for (const [cap, rate, ded] of brackets) if (base <= cap) return base * rate - ded;
    return 0;
  }
  function corpTax(base) {
    if (base <= 0) return 0;
    let tax = 0, prev = 0;
    for (const [cap, rate] of RULES.corpBrackets) {
      const part = Math.min(base, cap) - prev;
      if (part <= 0) break;
      tax += part * rate;
      prev = cap;
    }
    return tax;
  }

  /* 자산 종류: 주택 / 비주택(상가·공장·오피스텔·기타 건물) / 토지 */
  function assetKind(d) {
    if (HOUSE.includes(d.type)) return "주택";
    if (d.type === "자동차") return "차량";
    if (d.type === "토지") return "토지";
    return "비주택";
  }

  /* 취득 단계 세금: [{k, r(%)}] — 취득세 + 지방교육세 + 농어촌특별세(근사치) */
  function acqParts(d) {
    const kind = assetKind(d), big = (d.area || 0) > 85;
    const P = (t, edu, farm, note) => ({ parts: [{ k: "취득세", r: t }, { k: "지방교육세", r: edu }, { k: "농어촌특별세", r: farm }], note });
    if (kind === "차량" && /선박|건설기계|중기/.test(d.vehicleKind || "")) return { parts: [{ k: "취득세", r: 3 }, { k: "지방교육세", r: 0.2 }, { k: "농어촌특별세", r: 0 }],
      note: `${d.vehicleKind}: 취득세 2~3% 안팎(근사치). 종류별로 다르니 위택스에서 확인하세요` };
    if (kind === "차량") return { parts: [{ k: "취득세", r: 7 }, { k: "지방교육세", r: 0 }, { k: "농어촌특별세", r: 0 }],
      note: "비영업용 승용차 7% (승합·화물 5%, 경차 4%이고 75만 원까지 면제). 등록할 때 공채 매입도 따로 있습니다" };
    if (kind === "토지") return d.farmland ? P(3, 0.2, 0.2, "농지") : P(4, 0.4, 0.2, "토지 일반");
    if (kind === "비주택") return d.entity === "법인" && d.dense ? P(8, 1.2, 0.2, "과밀억제권역 신설 법인 중과(근사)") : P(4, 0.4, 0.2, "상가·오피스텔 등 비주택");
    if (d.cheapHouse) return P(1, 0.1, big ? 0.2 : 0, "공시가 1억 이하 주택: 중과 제외");
    if (d.entity === "법인") return P(12, 0.4, big ? 1.0 : 0, "법인 주택 중과");
    const n = d.housesOwned + 1;                           // 이번에 사면 몇 주택인지
    const eok = d.price / 10000;
    const t = eok <= 6 ? 1 : eok <= 9 ? eok * 2 / 3 - 3 : 3;
    const basic = P(t, t / 10, big ? 0.2 : 0, `${n}주택 일반세율`);
    if (n === 1) return basic;
    if (n === 2) return d.regulated ? P(8, 0.4, big ? 0.6 : 0, "규제지역 2주택 중과") : basic;
    if (n === 3) return d.regulated ? P(12, 0.4, big ? 1.0 : 0, "규제지역 3주택 중과") : P(8, 0.4, big ? 0.6 : 0, "3주택 중과");
    return P(12, 0.4, big ? 1.0 : 0, "4주택 이상 중과");
  }
  const acqRate = d => acqParts(d).parts.reduce((a, x) => a + x.r, 0);

  function bracketOf(base, brackets) {
    for (const b of brackets) if (base <= b[0]) return b;
    return brackets[brackets.length - 1];
  }
  const pct = r => `${+(r * 100).toFixed(1)}%`;

  /* 은행이 줄 만한 LTV(%)와 이유 */
  function suggestLtv(d) {
    if (d.share) return [RULES.ltv.지분, "지분은 담보로 거의 안 받아줍니다. 현금으로 준비하세요."];
    const kind = assetKind(d);
    if (kind === "차량") return [0, "경매 차량은 담보대출이 거의 안 나옵니다. 현금으로 준비하세요."];
    if (kind === "토지") {
      const v = d.regulated ? RULES.ltv.토지.reg : RULES.ltv.토지.other;
      return [v, d.regulated ? "규제지역(토지거래허가구역) 토지는 40%입니다." : "토지 경락대출은 보통 낙찰가의 50% 안팎입니다(대지는 더 나오고, 맹지·임야는 덜 나옵니다)."];
    }
    if (kind !== "주택") {
      const v = d.regulated ? RULES.ltv.비주택.reg : RULES.ltv.비주택.other;
      return [v, d.regulated ? "규제지역(토지거래허가구역) 비주택은 40%입니다." : "비주택 경락대출은 보통 낙찰가의 70%이고, 2금융은 80%까지 나오기도 합니다."];
    }
    if (d.entity !== "개인") {
      const blocked = d.regulated || d.capital;
      return [blocked ? 0 : 60, blocked ? "수도권·규제지역은 주택매매·임대사업자(법인 포함) 주담대가 막혀 있습니다(LTV 0%)." : "지방 비규제지역 사업자 주택대출은 60% 안팎입니다. 은행에 확인하세요."];
    }
    if (d.housesOwned === 0) {
      let v = d.regulated ? RULES.ltv.주택.none.reg : RULES.ltv.주택.none.other;
      if (d.capital) v = Math.min(v, RULES.ltv.capitalHouseCap / d.price * 100);
      return [Math.round(v), "무주택자 기준입니다." + (d.capital ? " 수도권은 최대 6억까지만 됩니다." : "")];
    }
    if (d.capital || d.regulated) return [0, "집이 있으면 수도권·규제지역 주택은 대출이 막혀 있습니다(LTV 0%)."];
    return [RULES.ltv.주택.own.other, "지방 비규제지역은 집이 있어도 60% 안팎까지 나옵니다. DSR 한도 안에서만 됩니다."];
  }

  /* 개인 양도세: { tax(지방세 포함), base, how(적용 세율 설명), national } */
  function personalTransferTax(d, gain) {
    const kind = assetKind(d), m = d.months;
    if (kind === "차량") return { tax: 0, national: 0, base: 0, how: "개인이 쓰던 차를 파는 건 양도소득세 대상이 아닙니다" };
    const base = Math.max(0, gain - RULES.basicDeduction);
    const [, br, ded] = bracketOf(base, RULES.brackets);
    const prog = progressive(base, RULES.brackets);
    const opts = [];
    const progHow = `기본세율 ${pct(br)}${ded ? ` − 누진공제 ${Math.round(ded).toLocaleString("ko-KR")}만` : ""}`;
    if (kind === "주택") {
      if (m < 12) opts.push([RULES.shortRate.주택[0] * base, `1년 미만 단기 ${pct(RULES.shortRate.주택[0])}`]);
      else if (m < 24) opts.push([RULES.shortRate.주택[1] * base, `2년 미만 단기 ${pct(RULES.shortRate.주택[1])}`]);
      else opts.push([prog, progHow]);
      const n = d.housesOwned + 1;
      const sur = d.regulated && n >= 2 ? RULES.multiSurcharge[Math.min(n, 3)] : 0;
      if (sur) opts.push([prog + base * sur, `${progHow} + 다주택 중과 ${pct(sur)}`]);
    } else {
      const extra = kind === "토지" && d.idleLand ? .10 : 0;   // 비사업용 토지 +10%p
      const r = RULES.shortRate[kind];
      const genHow = progHow + (extra ? " + 비사업용 토지 10%" : "");
      opts.push([prog + base * extra, genHow]);
      if (m < 12) opts.push([r[0] * base, `1년 미만 단기 ${pct(r[0])}`]);
      else if (m < 24) opts.push([r[1] * base, `2년 미만 단기 ${pct(r[1])}`]);
    }
    const [national, how] = opts.reduce((a, b) => (b[0] > a[0] ? b : a));
    return { tax: national * (1 + RULES.localTax), national, base, how };
  }

  /* 매매사업자가 비교과세(양도세와 비교)를 받는 자산인지 */
  function comparisonTaxed(d) {
    const kind = assetKind(d);
    if (kind === "토지" && d.idleLand) return true;
    if (kind === "주택" && d.regulated && d.housesOwned + 1 >= 2) return true;
    return false;
  }

  /*
   * d = { type, share, sido, sigungu, regulated, capital, housesOwned, entity('개인'|'매매사업자'|'법인'),
   *       price(낙찰가), sale(매도가), months, ltv(%), rate(%), repairs(명도·수리), buyCost(%), sellFee(%),
   *       holdMonthly(월 보유비), prepay(%), otherIncome(다른 종합소득 과표), cheapHouse, idleLand, farmland, dense,
   *       vatBuild(%: 매도가 중 건물분 부가세가 비용이 되는 비율), corpFixed(법인 연 고정비),
 *       area(㎡: 85 초과 주택은 농특세), minBid(최저가: 입찰보증금 계산), redeposit(재매각: 보증금 20%) }
   */
  function prepare(input) {
    const d = Object.assign({
      share: false, housesOwned: 1, entity: "개인", months: 12, rate: 5.5, repairs: 300, buyCost: 1.0, sellFee: 0.5,
      holdMonthly: 15, prepay: 0.7, otherIncome: 0, cheapHouse: false, idleLand: true, farmland: false, dense: false,
      vatBuild: 0, corpFixed: 300,
    }, input);
    if (d.regulated === undefined) d.regulated = isRegulated(d.sido, d.sigungu);
    if (d.capital === undefined) d.capital = isCapital(d.sido);
    const [ltvSug, ltvWhy] = suggestLtv(d);
    if (d.ltv === undefined || d.ltv === null || d.ltv === "") d.ltv = ltvSug;
    d._ltvSug = ltvSug; d._ltvWhy = ltvWhy;
    return d;
  }

  /* detail=true 이면 정산서에 그릴 줄 단위 내역(cashLines, taxLines, resultLines)도 만듭니다. */
  function core(d, detail) {
    const ltvSug = d._ltvSug, ltvWhy = d._ltvWhy, kind = assetKind(d);
    const AP = acqParts(d), aRate = AP.parts.reduce((a, x) => a + x.r, 0);

    const loan = d.price * d.ltv / 100;
    const acq = d.price * aRate / 100;
    const buyCost = d.price * d.buyCost / 100;
    const interest = loan * d.rate / 100 * d.months / 12;
    const prepay = d.months < 36 ? loan * d.prepay / 100 * (1 - d.months / 36) : 0;
    const hold = d.holdMonthly * d.months;
    const sellFee = d.sale * d.sellFee / 100;
    const vat = d.entity !== "개인" ? d.sale * d.vatBuild / 100 / 11 : 0;
    const years = Math.max(1, d.months / 12);
    const fixed = d.entity === "법인" ? d.corpFixed * years : d.entity === "매매사업자" ? 50 * years : 0;
    const cash = d.price - loan + acq + buyCost + d.repairs + interest + hold + prepay + fixed;

    // 양도세 방식 차익: 이자·명도비·보유비는 필요경비가 안 됨(수리비 중 자본적지출만 됨 → 절반만 인정으로 근사)
    const transferCost = acq + buyCost + sellFee + d.repairs * 0.5;
    const transferGain = d.sale - d.price - transferCost;
    // 사업소득 방식: 실제 쓴 돈 전부 경비
    const bizCost = acq + buyCost + sellFee + d.repairs + interest + prepay + hold + vat + fixed;
    const bizProfit = d.sale - d.price - bizCost;

    let tax = 0, taxNote = "", taxLines = [];
    const L = (k, v, op, note) => ({ k, v, op: op || "", note: note || "" });
    if (d.entity === "개인") {
      const T = personalTransferTax(d, transferGain);
      tax = T.tax;
      taxNote = kind === "차량" ? "개인 중고차 매도: 양도소득세 없음" : "개인 양도소득세(지방소득세 포함)";
      if (detail && kind === "차량") taxLines = [
        L("매도가", d.sale), L("낙찰가", d.price, "−"), L("차익", d.sale - d.price, "="),
        L("양도소득세", 0, "", "차량은 양도소득세 대상 자산이 아닙니다. 다만 1년에 여러 대를 사고팔면 중고차 매매업(사업소득)으로 봅니다"),
        L("매도 세금", 0, "="),
      ];
      else if (detail) taxLines = [
        L("양도가액", d.sale), L("취득가액(낙찰가)", d.price, "−"),
        L("필요경비", transferCost, "−", "취득세·법무사·중개수수료·수리비 일부. 이자·명도비는 안 됨"),
        L("양도차익", transferGain, "="), L("기본공제", Math.min(RULES.basicDeduction, Math.max(0, transferGain)), "−"),
        L("과세표준", T.base, "="), L("양도소득세", T.national, "×", T.how),
        L("지방소득세", T.national * RULES.localTax, "+", "양도소득세의 10%"), L("매도 세금", tax, "="),
      ];
    } else if (d.entity === "매매사업자") {
      const profit = Math.max(0, bizProfit);
      const before = progressive(d.otherIncome, RULES.brackets), after = progressive(d.otherIncome + profit, RULES.brackets);
      const [, br] = bracketOf(d.otherIncome + profit, RULES.brackets);
      const inc = (after - before) * (1 + RULES.localTax);
      const cmp = comparisonTaxed(d), T = cmp ? personalTransferTax(d, transferGain) : null;
      tax = cmp ? Math.max(inc, T.tax) : inc;
      taxNote = cmp ? "비교과세: 종합소득세와 양도세 방식 중 큰 금액" : "종합소득세(다른 소득과 합산, 6~45%)";
      if (detail) {
        taxLines = [
          L("매도가", d.sale), L("낙찰가", d.price, "−"),
          L("경비", bizCost, "−", "취득세·법무사·중개·명도·수리·이자·보유비·기장료 모두 인정"),
          L("사업소득", bizProfit, "="),
          L("다른 소득 과세표준", d.otherIncome, "", "근로소득 등. 위쪽 '다른 소득'에서 바꿀 수 있습니다"),
          L("합산 과세표준", d.otherIncome + profit, "=", `이 거래에 붙는 한계세율 ${pct(br)}`),
          L("늘어나는 종합소득세", after - before, "", "합산 후 세액 − 합산 전 세액"),
          L("지방소득세", (after - before) * RULES.localTax, "+", "종합소득세의 10%"),
        ];
        if (cmp) taxLines.push(L("양도세 방식으로 계산하면", T.tax, "", `비교과세 대상(${T.how}). 둘 중 큰 금액을 냅니다`));
        taxLines.push(L("매도 세금", tax, "="));
      }
    } else {
      const extra = kind === "주택" ? RULES.corpExtra.주택 : kind === "토지" && d.idleLand ? RULES.corpExtra.토지 : 0;
      const ct = corpTax(Math.max(0, bizProfit)), ex = Math.max(0, transferGain) * extra;
      tax = (ct + ex) * (1 + RULES.localTax);
      taxNote = "법인세" + (extra ? ` + 토지등양도소득 추가 ${pct(extra)}` : "") + "(이익은 법인에 남음)";
      if (detail) {
        taxLines = [
          L("매도가", d.sale), L("낙찰가", d.price, "−"), L("손금(경비)", bizCost, "−", "이자·보유비·기장료 포함 모두 인정"),
          L("법인 과세표준", bizProfit, "="), L("법인세", ct, "×", "2억까지 10%, 넘는 부분 20%"),
        ];
        if (extra) taxLines.push(L("토지등양도소득 추가과세", ex, "+", `${kind === "주택" ? "주택" : "비사업용 토지"} 양도차익의 ${pct(extra)}`));
        taxLines.push(L("지방소득세", (ct + ex) * RULES.localTax, "+", "법인세의 10%"), L("매도 세금", tax, "="));
      }
    }

    // 실제로 손에 남는 돈 = 매도가 - 대출상환 - 투입현금 - 매도비용 - 세금
    const net = d.sale - sellFee - vat - loan - cash - tax;
    const roi = cash > 0 ? net / cash * 100 : 0;
    const annual = roi * 12 / Math.max(1, d.months);
    const dividend = d.entity === "법인" ? Math.max(0, net) * RULES.dividendTax : 0;
    const extractNet = net - dividend;
    const taxTotal = acq + tax + dividend;

    const warn = [];
    if (d.share) warn.push("지분: 공유자 우선매수권으로 낙찰을 뺏길 수 있고, 공유물분할 소송이 1년을 넘길 수 있습니다.");
    if (kind === "주택" && d.entity === "개인" && d.months < 24) warn.push("개인 주택을 2년 안에 팔면 양도세 60~70%입니다. 단기 매도는 매매사업자로 하세요.");
    if (kind === "주택" && d.entity === "법인" && !d.cheapHouse) warn.push("법인 주택: 취득세 12% + 추가과세 20%라서 거의 남지 않습니다.");
    if (d.entity === "매매사업자") warn.push("매매사업자는 '계속·반복' 거래가 있어야 인정됩니다. 1년에 1~2건이면 양도세로 다시 매길 수 있습니다. 매도 후 2개월 안에 토지등매매차익 예정신고를 해야 합니다.");
    if (d.entity === "법인" && kind !== "주택" && !d.dense) warn.push("본점과 물건이 모두 과밀억제권역(서울 등)이면 설립 5년 안에 취득세가 9.4%로 중과됩니다. 해당하면 체크하세요.");
    if (d.ltv > ltvSug + 0.5) warn.push(`LTV ${d.ltv}%는 제안값 ${ltvSug}%보다 높습니다. 대출이 실제로 나오는지 먼저 확인하세요.`);
    if (kind === "차량") warn.push("차량은 낙찰 후 직접 인수해야 합니다. 보관 장소에 차가 없거나 열쇠·서류가 없을 수 있고, 사고·침수 이력과 주행거리는 입찰 전에 확인할 방법이 거의 없습니다. 압류·저당은 매각으로 말소됩니다.");
    if (d.regulated && kind === "주택") warn.push("규제지역 주택은 실거주 의무와 대출 조건을 따로 확인하세요(경매 취득은 토지거래허가가 면제됩니다).");

    const r = {
      ltv: d.ltv, ltvSuggested: ltvSug, ltvWhy, regulated: d.regulated, capital: d.capital, kind,
      acqRate: aRate, acqNote: AP.note, loan, acq, buyCost, interest, prepay, hold, sellFee, vat, fixed, cash,
      transferGain, bizProfit, tax, taxNote, net, roi, annual, dividend, extractNet, taxTotal, warn,
      verdict: verdict(net, annual, d),
    };
    if (detail) {
      const deposit = (d.minBid || d.price) * (d.redeposit ? 0.2 : 0.1);
      r.deposit = deposit;
      r.cashLines = [
        L("낙찰가", d.price), L(`경락대출 (LTV ${Math.round(d.ltv)}%)`, loan, "−", ltvWhy),
        L("잔금 때 내 돈", d.price - loan, "="),
        ...AP.parts.filter(x => x.r > 0).map(x => L(`${x.k} ${+x.r.toFixed(2)}%`, d.price * x.r / 100, "+", x.k === "취득세" ? AP.note : "")),
        L("법무사·등기 비용", buyCost, "+", `낙찰가의 ${d.buyCost}%`),
        L("명도·수리·소송비", d.repairs, "+"),
        L(`대출 이자 ${d.months}개월`, interest, "+", `연 ${d.rate}%`),
        L("관리비·재산세 등", hold, "+", `월 ${d.holdMonthly}만 × ${d.months}개월`),
        ...(prepay ? [L("중도상환수수료", prepay, "+", `${d.prepay}%, 3년 안 상환`)] : []),
        ...(fixed ? [L(d.entity === "법인" ? "법인 유지비(기장·설립)" : "사업자 기장료", fixed, "+")] : []),
        L("최소 현금", cash, "="),
      ];
      r.taxLines = taxLines;
      r.taxSummary = [
        L(`취득할 때 (${+aRate.toFixed(2)}%)`, acq, "", AP.note),
        L("팔 때", tax, "+", taxNote),
        ...(dividend ? [L("법인에서 배당으로 꺼낼 때", dividend, "+", "15.4% 분리과세(연 2천만 이하)")] : []),
        L("세금 합계", taxTotal, "="),
      ];
      r.resultLines = [
        L("매도가", d.sale), L("매도 중개수수료", sellFee, "−"),
        ...(vat ? [L("건물분 부가세", vat, "−")] : []),
        L("대출 상환", loan, "−"), L("넣었던 현금", cash, "−"), L("매도 세금", tax, "−"),
        ...(dividend ? [L("세후 순익(법인 안)", net, "="), L("배당소득세", dividend, "−")] : []),
        L("손에 쥐는 돈", extractNet, "="),
      ];
    }
    return r;
  }

  function analyze(input, detail) {
    const d = prepare(input);
    const r = core(d, detail);
    if (!detail) return r;                  // 목록 계산은 빠르게: 손익분기는 정산서에서만
    // 손익분기 매도가(순이익 0)
    let lo = 0, hi = d.price * 3;
    for (let i = 0; i < 50; i++) {
      const mid = (lo + hi) / 2;
      if (core(Object.assign({}, d, { sale: mid })).net < 0) lo = mid; else hi = mid;
    }
    r.breakeven = hi;
    return r;
  }

  /* 내 판단 기준: 1인 회사 목돈 만들기 단계라서 '연환산 수익률'과 '절대 금액'을 같이 봅니다. */
  function verdict(net, annual, d) {
    if (net <= 0) return { grade: "X", text: "손실입니다. 입찰하지 마세요." };
    if (annual >= 40 && net >= 1000) return { grade: "A", text: "적극 검토: 권리분석과 임장을 해 볼 가치가 있습니다." };
    if (annual >= 20 && net >= 500) return { grade: "B", text: "검토: 매도가를 보수적으로 다시 확인하세요." };
    if (annual >= 10) return { grade: "C", text: "애매함: 예금보다 낫지만 위험 대비 수익이 작습니다." };
    return { grade: "D", text: "비추천: 위험 대비 수익이 작습니다." };
  }

  /* 같은 딜을 세 구조로 비교해서 가장 많이 남는 구조를 고릅니다. */
  function compare(input, detail) {
    const out = {};
    for (const e of ["개인", "매매사업자", "법인"]) out[e] = analyze(Object.assign({}, input, { entity: e }), detail);
    const best = Object.keys(out).reduce((a, b) => (out[b].extractNet > out[a].extractNet ? b : a));
    return { results: out, best };
  }

  /* 연 임대소득세(지방세 포함). costYear = 그 해 이자·보유비(개인 비주택만 경비로 뺌) */
  function rentTax(d, rentYear, costYear, entity) {
    if (rentYear <= 0) return { tax: 0, how: "" };
    if (entity === "법인") return { tax: rentYear * 0.11, how: "법인세 10% + 지방세(이자 등 경비는 매도 쪽에서 이미 뺌)" };
    if (assetKind(d) === "주택") {
      if (d.housesOwned === 0) return { tax: 0, how: "1주택 월세는 비과세(기준시가 12억 이하)" };
      if (rentYear <= 2000) {
        const ded = d.otherIncome <= 2000 ? 200 : 0;
        return { tax: Math.max(0, rentYear * 0.5 - ded) * 0.14 * 1.1,
                 how: `연 2천만 이하 분리과세: (월세 × 50% 경비${ded ? " − 200만" : ""}) × 14% + 지방세` };
      }
      const inc = rentYear * 0.5;
      return { tax: (progressive(d.otherIncome + inc, RULES.brackets) - progressive(d.otherIncome, RULES.brackets)) * 1.1,
               how: "연 2천만 초과: 다른 소득과 합산(경비 50% 추정)" };
    }
    const inc = Math.max(0, rentYear - costYear);
    return { tax: (progressive(d.otherIncome + inc, RULES.brackets) - progressive(d.otherIncome, RULES.brackets)) * 1.1,
             how: "다른 소득과 합산(이자·관리비는 경비). 상가 월세 부가세 10%는 세입자에게 받아서 내므로 뺐습니다" };
  }

  /*
   * 수익화 전략 비교: ① 단기 매도 ② 월세 놓고 보유 후 매도 ③ 전세로 투자금 회수 후 매도
   * opt = { rentYield: 연 월세 수익률(팔 가격 대비 %), depositPct: 월세 보증금(팔 가격 대비 %),
   *         jeonsePct: 전세가율(팔 가격 대비 %, 0이면 전세 안 함), holdMonths: 임대 보유 개월 }
   * 각 전략: { key, name, entity, months, upfront(잔금 때 현금), locked(세입자 들인 뒤 묶이는 돈), peak, monthly(월 현금흐름),
   *           taxTotal, net(손에 쥐는 돈), annual, lines, notes }
   */
  function plans(input, opt) {
    opt = Object.assign({ rentYield: 0, depositPct: 10, jeonsePct: 0, holdMonths: 25, short: null }, opt);
    // 실거래 월세·전세가 있으면 그 금액(만원), 없으면 팔 가격 대비 비율 가정
    const rentOf = d => opt.rentMonthly > 0
      ? { m: opt.rentMonthly, dep: opt.rentDeposit || 0, src: opt.rentSrc || "주변 실거래 월세 중앙값" }
      : { m: d.sale * opt.rentYield / 100 / 12, dep: d.sale * opt.depositPct / 100, src: `팔 가격의 연 ${opt.rentYield}% 가정` };
    const jeonseOf = d => opt.jeonse > 0
      ? { v: opt.jeonse, src: opt.jeonseSrc || "주변 실거래 전세 중앙값" }
      : { v: d.sale * opt.jeonsePct / 100, src: `팔 가격의 ${opt.jeonsePct}% 가정` };
    const L = (k, v, op, note) => ({ k, v, op: op || "", note: note || "" });
    const out = [];
    const sc = compare(input, true), s = sc.results[sc.best];
    const sd = prepare(Object.assign({}, input, { entity: sc.best }));
    const up = r => sd.price - r.loan + r.acq + r.buyCost + sd.repairs;
    out.push({
      key: "sell", name: "단기 매도", entity: sc.best, months: sd.months, upfront: up(s), locked: s.cash, peak: s.cash,
      monthly: -(s.interest + s.hold) / sd.months, taxTotal: s.taxTotal, net: s.extractNet, annual: s.annual, breakeven: s.breakeven,
      lines: s.resultLines, notes: ["낙찰 후 명도·수리하고 바로 팝니다. 위쪽 정산서와 같은 계산입니다."],
    });
    const kind = assetKind(sd);
    if (sd.share || kind === "토지" || kind === "차량") return { plans: out, best: "sell" };
    const H = Math.max(opt.holdMonths, 1);

    // ② 월세
    if (opt.rentYield > 0 || opt.rentMonthly > 0) {
      let best = null;
      for (const e of ["개인", "법인"]) {
        const d = prepare(Object.assign({}, input, { entity: e, months: H }));
        const b = analyze(Object.assign({}, input, { entity: e, months: H }), false);
        const RO = rentOf(d), rentM = RO.m, deposit = RO.dep;
        const vacancy = rentM * 1.5;                      // 공실 1개월 + 임대 중개수수료
        const rentTotal = rentM * H - vacancy;
        const RT = rentTax(d, rentM * 12, (b.interest + b.hold) / H * 12, e);
        const rtax = RT.tax * H / 12;
        const rdiv = e === "법인" ? Math.max(0, rentTotal - rtax) * RULES.dividendTax : 0;
        const upfront = d.price - b.loan + b.acq + b.buyCost + d.repairs;
        const monthly = rentM - (b.interest + b.hold) / H - RT.tax / 12;
        const locked = upfront - deposit;
        const peak = Math.max(upfront, locked + Math.max(0, -monthly) * H);
        const net = b.extractNet + rentTotal - rtax - rdiv;
        const cand = {
          key: "rent", name: `월세 놓고 ${H}개월 뒤 매도`, entity: e, months: H, upfront, locked, peak, monthly,
          taxTotal: b.taxTotal + rtax + rdiv, net, annual: peak > 0 ? net / peak * 100 * 12 / H : 0,
          lines: [
            L(`매도 손익 (${H}개월 보유)`, b.extractNet, "", `이자·관리비·취득세를 다 뺀 값. 매도 세금 ${Math.round(b.tax).toLocaleString("ko-KR")}만 (${e === "개인" && kind === "주택" ? "2년 넘으면 단기 세율 대신 기본세율" : "보유 기간 반영"})`),
            L(`월세 ${Math.round(rentM).toLocaleString("ko-KR")}만 × ${H}개월`, rentM * H, "+", `${RO.src}, 보증금 ${Math.round(deposit).toLocaleString("ko-KR")}만`),
            L("공실 1개월·임대 중개수수료", vacancy, "−"),
            L("임대소득세", rtax, "−", RT.how),
            ...(rdiv ? [L("월세 이익 배당소득세", rdiv, "−", "15.4%")] : []),
            L("손에 쥐는 돈", net, "="),
          ],
          notes: [
            `세입자 보증금 ${Math.round(deposit).toLocaleString("ko-KR")}만을 받아 묶이는 돈을 줄입니다. 보증금은 팔 때 돌려줍니다.`,
            monthly >= 0 ? `월세로 이자와 관리비를 내고도 매달 ${Math.round(monthly).toLocaleString("ko-KR")}만이 남습니다.`
                         : `월세로 이자를 다 못 내서 매달 ${Math.round(-monthly).toLocaleString("ko-KR")}만을 더 넣어야 합니다.`,
          ],
        };
        if (!best || cand.net > best.net) best = cand;
      }
      out.push(best);
    }

    // ③ 전세: 경락대출로 잔금 → 전세 보증금으로 대출 상환·투자금 회수 → 보유 후 매도
    if (opt.jeonsePct > 0 || opt.jeonse > 0) {
      let best = null;
      for (const e of ["개인", "법인"]) {
        const d = prepare(Object.assign({}, input, { entity: e, months: H }));
        const b = analyze(Object.assign({}, input, { entity: e, months: H, ltv: 0 }), false);
        const JO = jeonseOf(d), loan = d.price * d.ltv / 100, jeonse = JO.v, jRate = jeonse / d.sale * 100;
        const bridge = loan * d.rate / 100 * 3 / 12, prepay = loan * d.prepay / 100 * (1 - 3 / 36);
        const leaseFee = jeonse * 0.003;
        const upfront = d.price - loan + b.acq + b.buyCost + d.repairs;
        const locked = d.price + b.acq + b.buyCost + d.repairs + bridge + prepay - jeonse;
        const peak = Math.max(upfront + bridge, locked + b.hold + b.fixed);
        const costs = b.acq + b.buyCost + d.repairs + bridge + prepay + b.hold + b.fixed + b.sellFee + b.vat + leaseFee;
        const pre = d.sale - d.price - costs - b.tax;
        const div = e === "법인" ? Math.max(0, pre) * RULES.dividendTax : 0;
        const net = pre - div;
        const cand = {
          key: "jeonse", name: `전세 놓고 ${H}개월 뒤 매도`, entity: e, months: H, upfront, locked, peak, monthly: -b.hold / H,
          taxTotal: b.acq + b.tax + div, net, annual: peak > 0 ? net / peak * 100 * 12 / H : 0,
          lines: [
            L("매도가", d.sale), L("낙찰가", d.price, "−"),
            L("취득세·법무사·명도", b.acq + b.buyCost + d.repairs, "−"),
            L("잔금 대출 3개월 이자·중도상환", bridge + prepay, "−", loan ? `전세금 받으면 대출 ${Math.round(loan).toLocaleString("ko-KR")}만을 갚습니다` : "대출이 막혀 있어 잔금은 현금으로 냅니다"),
            L(`재산세·관리 ${H}개월`, b.hold + b.fixed, "−"), L("중개수수료(전세·매도)", leaseFee + b.sellFee + b.vat, "−"),
            L("매도 세금", b.tax, "−", b.taxNote), ...(div ? [L("배당소득세", div, "−", "15.4%")] : []),
            L("손에 쥐는 돈", net, "="),
          ],
          notes: [
            `전세 ${Math.round(jeonse).toLocaleString("ko-KR")}만(${JO.src}, 팔 가격의 ${Math.round(jRate)}%)을 받으면 묶이는 돈은 ${locked > 0 ? Math.round(locked).toLocaleString("ko-KR") + "만" : "0원(오히려 남음)"}입니다.`,
            "매도할 때 세입자 보증금을 돌려줘야 합니다. 전세가가 떨어지면(역전세) 차액을 현금으로 채워야 합니다.",
            ...(jRate > 80 ? ["전세가율 80% 초과는 깡통전세 위험이 커서 세입자가 잘 들어오지 않고 보증보험 가입도 어렵습니다."] : []),
          ],
        };
        if (!best || cand.net > best.net) best = cand;
      }
      out.push(best);
    }
    // ④ 삼삼엠투(주 단위 단기임대): 가구를 넣고 월세보다 비싸게 주·월 단위로 빌려줌
    const S = opt.short;
    if (S && S.on) {
      let best = null;
      for (const e of ["개인", "법인"]) {
        const d = prepare(Object.assign({}, input, { entity: e, months: H }));
        const b = analyze(Object.assign({}, input, { entity: e, months: H }), false);
        const RO = rentOf(d);
        const gross = RO.m * S.premium * S.occupancy / 100;          // 월 매출(가동률 반영)
        const fee = gross * S.fee / 100;
        const opex = S.opex;                                         // 공과금·인터넷·청소·소모품(집주인 부담)
        const RT = rentTax(d, (gross - fee) * 12, (b.interest + b.hold) / H * 12 + opex * 12, e);
        const monthly = gross - fee - opex - (b.interest + b.hold) / H - RT.tax / 12;
        const income = (gross - fee - opex) * H - RT.tax * H / 12;
        const resale = S.setup * 0.2;                                // 팔 때 가구·가전 일부 회수
        const div = e === "법인" ? Math.max(0, income - S.setup + resale) * RULES.dividendTax : 0;
        const net = b.extractNet + income - S.setup + resale - div;
        const upfront = d.price - b.loan + b.acq + b.buyCost + d.repairs + S.setup;
        const peak = upfront + Math.max(0, -monthly) * H;
        const cand = {
          key: "short", name: `삼삼엠투(단기임대) ${H}개월 뒤 매도`, entity: e, months: H, upfront, locked: upfront, peak, monthly,
          taxTotal: b.taxTotal + RT.tax * H / 12 + div, net, annual: peak > 0 ? net / peak * 100 * 12 / H : 0,
          lines: [
            L(`매도 손익 (${H}개월 보유)`, b.extractNet, "", "이자·관리비·취득세를 다 뺀 값"),
            L(`월 매출 ${Math.round(gross).toLocaleString("ko-KR")}만 × ${H}개월`, gross * H, "+",
              `월세 ${Math.round(RO.m).toLocaleString("ko-KR")}만 × ${S.premium}배 × 가동률 ${S.occupancy}%`),
            L("플랫폼 수수료", fee * H, "−", `매출의 ${S.fee}%`),
            L("공과금·청소·소모품", opex * H, "−", `월 ${opex}만 (단기임대는 집주인이 냅니다)`),
            L("가구·가전 세팅비", S.setup - resale, "−", `${S.setup}만 들이고 팔 때 20% 회수`),
            L("임대소득세", RT.tax * H / 12, "−", RT.how),
            ...(div ? [L("배당소득세", div, "−", "15.4%")] : []),
            L("손에 쥐는 돈", net, "="),
          ],
          notes: [
            "보증금이 거의 없어서 묶이는 돈이 줄지 않습니다. 대신 월 현금흐름이 가장 큽니다.",
            "삼삼엠투는 숙박업이 아니라 1주 이상 '단기 임대차'로 운영해야 합니다. 매일 손님을 받거나 호텔식 서비스를 하면 미신고 숙박업으로 처벌받을 수 있습니다.",
            "아파트는 관리규약으로 단기임대를 막는 곳이 많고, 오피스텔·도시형 원룸이 가동률이 높습니다. 역·대학·병원 근처가 아니면 가동률을 낮춰 잡으세요.",
          ],
        };
        if (!best || cand.net > best.net) best = cand;
      }
      out.push(best);
    }
    const bestKey = out.reduce((a, b) => (b.net > a.net ? b : a)).key;
    return { plans: out, best: bestKey };
  }

  /* ---- 후보 행(rows.json 한 줄) → 계산 입력. 화면(invest_template.html)과 사진 순위(photo_rank.js)가 같이 씁니다 ---- */
  const ASSUME = {
    recov:  {아파트: 95, 빌라: 85, 주택: 80, 오피스텔: 85, 토지: 75, 기타: 75, 지분: 70, 자동차: 75},   // 팔 가격 = 감정가의 %
    markup: {아파트: 25, 빌라: 25, 주택: 30, 오피스텔: 25, 토지: 30, 기타: 30, 지분: 75, 자동차: 20},   // 낙찰가 대비 최대 상승률 %
    months: {아파트: 8, 빌라: 10, 주택: 10, 오피스텔: 10, 토지: 18, 기타: 12, 지분: 12, 자동차: 2},
    repairs:{아파트: 300, 빌라: 300, 주택: 500, 오피스텔: 200, 토지: 100, 기타: 500, 지분: 400, 자동차: 80},
    tradeCut: 95,                              // 실거래 매매 중앙값의 몇 %에 팔 수 있다고 볼지
    trap: 25, long: 5,                         // 과다유찰(최저가율 % 미만), 장기유찰(회 이상)
    mine: { houses: 1, cash: 5000, rate: 5.5, other: 3000 },   // 화면 '내 조건' 기본값
  };
  const GRADE_RANK = {A: 4, B: 3, C: 2, D: 1, X: 0};
  function rowInput(r, mine, A) {
    A = A || ASSUME; mine = mine || ASSUME.mine;
    const cat = r[5], share = r[19], key = share ? "지분" : cat;
    const type = ["아파트", "빌라", "주택", "토지", "자동차"].includes(cat) ? cat : "기타";
    const price = Math.max(r[13], r[12]);
    return {
      type, share: !!share, sido: r[7], sigungu: r[8], area: r[21] || 0, minBid: r[12], redeposit: !!r[25],
      housesOwned: mine.houses, rate: mine.rate, otherIncome: mine.other, price,
      sale: Math.min(r[11] * (A.recov[key] ?? 75) / 100, price * (1 + (A.markup[key] ?? 30) / 100),
                     !share && r[30]?.매매?.[1] >= 3 ? r[30].매매[0] * A.tradeCut / 100 : Infinity),
      months: A.months[key] ?? 12, repairs: A.repairs[key] ?? 300,
      ...(cat === "자동차" ? { holdMonthly: 5, vehicleKind: r[29]?.종류 || "자동차" } : {}),
      cheapHouse: ["빌라", "주택"].includes(cat) && r[11] <= 10000,
    };
  }
  function rowJudge(r, b, A) {               // 계산 등급 위에 덧씌우는 보수적 판단
    A = A || ASSUME;
    const g = GRADE_RANK[b.verdict.grade];
    if (/선박|건설기계|중기/.test(r[29]?.종류 || "") && g > GRADE_RANK.C)
      return { grade: "C", text: `${r[29].종류}입니다. 면허·전문 매매처가 있어야 되팔 수 있고 상태 확인이 어렵습니다.` };
    if (r[12] / r[11] * 100 < A.trap && g > GRADE_RANK.D)
      return { grade: "D", text: `최저가가 감정가의 ${A.trap}% 미만입니다. 감정가를 믿기 어렵거나 숨은 하자가 있을 수 있습니다.` };
    if (r[17] >= A.long && g > GRADE_RANK.C)
      return { grade: "C", text: `${r[17]}회째 유찰된 물건입니다. 여러 번 외면받은 이유부터 찾으세요.` };
    if (r[5] === "기타" && !(r[30]?.매매?.[1] >= 3) && g > GRADE_RANK.C)      // 상가: 실거래 근거 없이 팔 가격을 가정했으면 C까지만
      return { grade: "C", text: "팔 가격이 가정입니다. 상가는 실거래 자료가 없어서, 받을 수 있는 월세를 현장에서 확인하기 전에는 이 수익을 믿지 마세요." };
    return b.verdict;
  }


  const API = { RULES, ASSUME, GRADE_RANK, rowInput, rowJudge, plans, rentTax, analyze, compare, isRegulated, isCapital, acqRate, acqParts, suggestLtv, assetKind, progressive, corpTax };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else root.InvestEngine = API;
})(this);
