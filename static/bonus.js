// 가산점 계산: 사용자가 공고문을 보고 입력한 가산점 표 + 내 스펙 → 점수, 비율, 더 채울 것
// 표는 이 브라우저(localStorage)에만 저장. 서버에는 보내지 않음.

const TOEIC_RE = /(?:TOEIC|토익)(?!\s*(?:스피킹|speaking))\D{0,6}(\d{3})/i;

function rowKind(name, certs) {
  if (certs.includes(name)) return "cert";
  if (TOEIC_RE.test(name)) return "toeic";
  return "custom"; // 사전에 없는 항목: 사용자가 '보유' 체크
}

function holds(row, profile, ctx) {
  const kind = rowKind(row.name, ctx.certs);
  if (kind === "cert") {
    return profile.certs.includes(row.name) ||
      profile.certs.some((c) => (ctx.implies[c] || []).includes(row.name));
  }
  if (kind === "toeic") return profile.toeic >= Number(row.name.match(TOEIC_RE)[1]);
  return Boolean(row.own);
}

// table = {max, rows: [{name, points, own}]}, profile = {certs, toeic}, ctx = {certs: 전체 자격증 이름, implies}
function computeBonus(table, profile, ctx) {
  const rows = table.rows.filter((r) => r.name && r.points > 0);
  const held = rows.filter((r) => holds(r, profile, ctx));
  // 같은 종류는 가장 높은 1개만 인정: 표에 있는 상위 자격(컴활 1급)이 있으면 하위(컴활 2급)는 빼고, TOEIC 구간은 최고 1개만
  const counted = held.filter((r) => !held.some((h) => h !== r && (ctx.implies[h.name] || []).includes(r.name)));
  const toeic = counted.filter((r) => rowKind(r.name, ctx.certs) === "toeic");
  const best = toeic.reduce((a, b) => (b.points > (a ? a.points : -1) ? b : a), null);
  const final = counted.filter((r) => rowKind(r.name, ctx.certs) !== "toeic" || r === best);
  const sum = final.reduce((s, r) => s + r.points, 0);
  // shortcut: 최대를 안 적으면 표 전체 합계를 최대로 봄 (같은 종류 중복은 안 뺌)
  const max = table.max > 0 ? table.max : rows.reduce((s, r) => s + r.points, 0);
  const score = Math.min(sum, max);
  return { score, max, pct: max ? Math.round((score / max) * 100) : 0, counted: final.map((r) => r.name) };
}

// 아직 없는 항목마다 '따면 몇 점 오르는지' (같은 종류 중복·최대 한도까지 반영해서 다시 계산)
function missingItems(table, profile, ctx) {
  const base = computeBonus(table, profile, ctx).score;
  return table.rows
    .filter((r) => r.name && r.points > 0 && !holds(r, profile, ctx))
    .map((r) => {
      const kind = rowKind(r.name, ctx.certs);
      const p = { ...profile, certs: [...profile.certs] };
      let t = table;
      if (kind === "cert") p.certs.push(r.name);
      else if (kind === "toeic") p.toeic = Number(r.name.match(TOEIC_RE)[1]);
      else t = { ...table, rows: table.rows.map((x) => (x === r ? { ...x, own: true } : x)) };
      return { name: r.name, points: r.points, gain: computeBonus(t, p, ctx).score - base };
    })
    .sort((a, b) => b.gain - a.gain || b.points - a.points);
}

if (typeof module !== "undefined") module.exports = { computeBonus, missingItems, rowKind };

// ---------- 화면 (브라우저에서만) ----------
const KEY = (id) => "bonus:" + id;

function loadTable(id) {
  try {
    const t = JSON.parse(localStorage.getItem(KEY(id)));
    return t && Array.isArray(t.rows) ? t : null;
  } catch (e) { return null; }
}

function saveTable(id, table) {
  try { localStorage.setItem(KEY(id), JSON.stringify(table)); } catch (e) { /* 저장 불가 환경이면 이번 화면에서만 사용 */ }
}

function el(tag, attrs, text) {
  const e = document.createElement(tag);
  Object.assign(e, attrs || {});
  if (text !== undefined) e.textContent = text; // 사용자가 쓴 글은 항상 글자로만 넣음
  return e;
}

// 공고 목록: 표를 입력해 둔 공고 카드에 '가산점 20/30점 (67%)' 표시
function annotateList(gm) {
  document.querySelectorAll("[data-job]").forEach((card) => {
    const t = loadTable(card.dataset.job);
    const slot = card.querySelector(".bonus-slot");
    if (!t || !slot) return;
    const r = computeBonus(t, gm.profile, gm);
    slot.replaceChildren(el("span", { className: "chip " + (r.score >= r.max ? "y" : "n") },
      `가산점 ${r.score}/${r.max}점 (${r.pct}%)`));
  });
}

// 공고 상세: 가산점 표 입력 + 결과
function initBonusEditor(root, jobId, gm) {
  let table = loadTable(jobId) || { max: 0, rows: [{ name: "", points: 0 }] };
  const rowsBox = root.querySelector(".bonus-rows");
  const maxInput = root.querySelector(".bonus-max");
  const result = root.querySelector(".bonus-result");
  maxInput.value = table.max || "";

  const clean = (n, hi) => Math.max(0, Math.min(hi, Number(n) || 0));

  function update() {
    table.max = clean(maxInput.value, 1000);
    saveTable(jobId, table);
    renderResult();
  }

  function renderRows() {
    rowsBox.replaceChildren();
    table.rows.forEach((row, i) => {
      const line = el("div", { className: "bonus-row" });
      const name = el("input", { type: "text", value: row.name, placeholder: "예: 정보처리기사, TOEIC 800점 이상", maxLength: 40 });
      name.setAttribute("list", "bonus-items");
      name.setAttribute("aria-label", `${i + 1}번 항목 이름`);
      const pts = el("input", { type: "number", value: row.points || "", min: 0, max: 100, placeholder: "점수" });
      pts.setAttribute("aria-label", `${i + 1}번 항목 가산점`);
      const own = el("label", { className: "own" });
      const ownBox = el("input", { type: "checkbox", checked: Boolean(row.own) });
      own.append(ownBox, document.createTextNode(" 보유"));
      const del = el("button", { type: "button", className: "ghost" }, "삭제");
      del.setAttribute("aria-label", `${i + 1}번 항목 삭제`);
      const showOwn = () => { own.hidden = rowKind(row.name, gm.certs) !== "custom" || !row.name; };
      showOwn();
      name.addEventListener("input", () => { row.name = name.value.trim(); showOwn(); update(); });
      pts.addEventListener("input", () => { row.points = clean(pts.value, 100); update(); });
      ownBox.addEventListener("change", () => { row.own = ownBox.checked; update(); });
      del.addEventListener("click", () => { table.rows.splice(i, 1); renderRows(); update(); });
      line.append(name, pts, own, del);
      rowsBox.append(line);
    });
  }

  function renderResult() {
    const filled = table.rows.some((r) => r.name && r.points > 0);
    if (!filled) {
      result.replaceChildren(el("p", { className: "why" }, "공고문의 가산점 항목을 입력하면 내 점수를 계산해요."));
      return;
    }
    const r = computeBonus(table, gm.profile, gm);
    const missing = missingItems(table, gm.profile, gm);
    const head = el("p", { className: "bonus-score" }, `현재 ${r.score}점 / 최대 ${r.max}점 (${r.pct}%)`);
    const bar = el("div", { className: "bar" });
    bar.append(el("i", { style: `width:${r.pct}%` }));
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", `최대 가산점의 ${r.pct}% 채움`);
    const parts = [head, bar];
    parts.push(el("p", { className: "why" }, r.counted.length ? "인정되는 항목: " + r.counted.join(", ") : "아직 인정되는 항목이 없어요."));
    if (r.score >= r.max) {
      parts.push(el("p", { className: "done" }, "최대 가산점을 다 채웠어요."));
    } else if (missing.length) {
      parts.push(el("p", { className: "sub" }, `최대까지 ${r.max - r.score}점 남았어요. 더 채울 수 있는 항목:`));
      const ul = el("ul", { className: "todo" });
      missing.forEach((m) => ul.append(el("li", {},
        m.gain > 0 ? `${m.name} → +${m.gain}점${r.score + m.gain >= r.max ? " (최대 도달)" : ""}`
                   : `${m.name} → 추가 점수 없음 (같은 종류를 이미 인정받았거나 최대 초과)`)));
      parts.push(ul);
    }
    result.replaceChildren(...parts);
  }

  root.querySelector(".bonus-add").addEventListener("click", () => {
    table.rows.push({ name: "", points: 0 });
    renderRows();
    rowsBox.lastElementChild.querySelector("input").focus();
  });
  root.querySelector(".bonus-clear").addEventListener("click", () => {
    table = { max: 0, rows: [{ name: "", points: 0 }] };
    maxInput.value = "";
    try { localStorage.removeItem(KEY(jobId)); } catch (e) { /* 무시 */ }
    renderRows();
    renderResult();
  });
  maxInput.addEventListener("input", update);
  renderRows();
  renderResult();
}
