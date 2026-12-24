// 사진을 먼저 받을 후보 순서를 정합니다 (photos.py 가 부릅니다).
//   node photo_rank.js <후보 rows JSON 파일>   →  [행 번호, ...] (먼저 받을 것부터)
// 화면의 기본 조건(invest_engine.js 의 ASSUME.mine)으로 등급을 매겨, 사이트를 열었을 때 위쪽에 보이는 물건부터 고릅니다.
"use strict";
const fs = require("fs");
const E = require("./invest_engine.js");

const rows = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const GR = E.GRADE_RANK, mine = E.ASSUME.mine;
const calc = [];
rows.forEach((r, i) => {
  if (r[20] || r[23]) return;                       // 특수권리·하자 토지는 기본 화면에서 숨김
  const c = E.compare(E.rowInput(r)), b = c.results[c.best];
  if (!(b.extractNet > 0)) return;                  // 손해 나는 물건도 숨김
  calc.push({ i, cat: r[5], g: GR[E.rowJudge(r, b).grade], annual: b.annual, cash: b.cash });
});
const byPick = (a, b) => b.g - a.g || b.annual - a.annual;      // 화면의 '추천순'과 같음
calc.sort(byPick);

const out = [], seen = new Set();
const push = x => { if (!seen.has(x.i)) { seen.add(x.i); out.push(x.i); } };
// 1) 종류별 첫 화면(60건)에 나오는 물건
const inCash = calc.filter(x => x.cash <= mine.cash);
inCash.slice(0, 60).forEach(push);
for (const cat of ["아파트", "빌라", "주택", "오피스텔", "토지", "기타", "자동차"]) inCash.filter(x => x.cat === cat).slice(0, 60).forEach(push);
// 2) 나머지는 등급 높은 순 (A → B → C)
calc.filter(x => x.g >= GR.C).forEach(push);
process.stdout.write(JSON.stringify(out));
