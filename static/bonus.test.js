// 실행: node static/bonus.test.js  (pytest에서도 같이 돌림)
const assert = require("node:assert/strict");
const { computeBonus, missingItems } = require("./bonus.js");

const ctx = {
  certs: ["컴퓨터활용능력 1급", "컴퓨터활용능력 2급", "정보처리기사", "한국사 1급", "한국사 2급"],
  implies: { "컴퓨터활용능력 1급": ["컴퓨터활용능력 2급"], "한국사 1급": ["한국사 2급"] },
};
const me = { certs: ["정보처리기사"], toeic: 750 };
const table = { max: 30, rows: [
  { name: "컴퓨터활용능력 1급", points: 20 },
  { name: "정보처리기사", points: 20 },
  { name: "한국사 1급", points: 10 },
] };

// 사용자 예시: 30점 중 20점, 한국사 1급 따면 +10으로 최대, 컴활 1급은 +10만 (최대 한도)
let r = computeBonus(table, me, ctx);
assert.deepEqual([r.score, r.max, r.pct], [20, 30, 67]);
assert.deepEqual(missingItems(table, me, ctx).map((m) => [m.name, m.gain]),
  [["컴퓨터활용능력 1급", 10], ["한국사 1급", 10]]);

// 최대를 넘으면 잘림
r = computeBonus(table, { certs: ["정보처리기사", "컴퓨터활용능력 1급", "한국사 1급"], toeic: 0 }, ctx);
assert.deepEqual([r.score, r.pct], [30, 100]);

// 같은 종류는 상위 1개만: 컴활 1급 20 / 2급 10 → 1급 보유자는 20 (30 아님)
const tiers = { max: 50, rows: [{ name: "컴퓨터활용능력 1급", points: 20 }, { name: "컴퓨터활용능력 2급", points: 10 }] };
assert.equal(computeBonus(tiers, { certs: ["컴퓨터활용능력 1급"], toeic: 0 }, ctx).score, 20);
assert.equal(computeBonus(tiers, { certs: ["컴퓨터활용능력 2급"], toeic: 0 }, ctx).score, 10);
// 표에 하위 자격만 있으면 상위 보유자도 인정 (한국사 1급 → 2급 항목)
assert.equal(computeBonus({ max: 10, rows: [{ name: "한국사 2급", points: 5 }] }, { certs: ["한국사 1급"], toeic: 0 }, ctx).score, 5);

// TOEIC 구간은 가장 높은 1개만
const eng = { max: 20, rows: [{ name: "TOEIC 900점 이상", points: 10 }, { name: "TOEIC 800점 이상", points: 5 }] };
assert.equal(computeBonus(eng, { certs: [], toeic: 950 }, ctx).score, 10);
assert.equal(computeBonus(eng, { certs: [], toeic: 850 }, ctx).score, 5);
assert.deepEqual(missingItems(eng, { certs: [], toeic: 850 }, ctx).map((m) => [m.name, m.gain]), [["TOEIC 900점 이상", 5]]);

// 사전에 없는 항목은 '보유' 체크로 판단
const custom = { max: 10, rows: [{ name: "봉사활동 50시간", points: 3, own: true }, { name: "청년 거주", points: 5 }] };
assert.equal(computeBonus(custom, me, ctx).score, 3);
assert.deepEqual(missingItems(custom, me, ctx).map((m) => m.gain), [5]);

// 최대를 안 적으면 합계를 최대로
assert.equal(computeBonus({ max: 0, rows: table.rows }, me, ctx).max, 50);
console.log("bonus.js ok");
