// 말풍선 하나와 그 아래 카드(교정, 도움말, 번역). 대화 화면과 기록 화면이 같이 쓴다.
// 영어 문장은 단어마다 <span class="w">로 나눠 그린다: 미니 사전(마우스 올리기)과 단어장 점선 밑줄에 쓴다.
import { h } from "./dom.js";
import { doneCheck } from "./motion.js";

// ----- 단어장 표현(점선 밑줄) -----
let TERM_FORMS = [];   // [[단어, 단어…], …] 긴 것부터

/** 단어장 표현 목록을 바꾼다. terms = [{text, forms}] (forms = 소문자 변화형) */
export function setTerms(terms) {
  const seen = new Set();
  TERM_FORMS = [];
  for (const t of terms || []) {
    for (const f of t.forms || []) {
      if (seen.has(f)) continue;
      seen.add(f);
      TERM_FORMS.push(f.split(/\s+/));
    }
  }
  TERM_FORMS.sort((a, b) => b.length - a.length);
}

const TOKEN = /[A-Za-z]+(?:['’][A-Za-z]+)*|[^A-Za-z]+/g;
const isWord = (s) => /^[A-Za-z]/.test(s);

/** 영어 문장 → 단어 span들. changed = 밑줄 칠 단어 순번(0부터, 단어만 센다) */
function words(text, changed = null) {
  const tokens = text.match(TOKEN) || [];
  const wordIdx = [];          // 단어 토큰의 위치
  tokens.forEach((t, i) => { if (isWord(t)) wordIdx.push(i); });
  const lower = wordIdx.map((i) => tokens[i].toLowerCase().replace("’", "'"));

  // 점선 범위 찾기: 단어 순번 [시작, 끝)
  const marks = [];
  for (let k = 0; k < lower.length;) {
    const hit = TERM_FORMS.find((f) => f.every((w, j) => lower[k + j] === w));
    if (hit) { marks.push([k, k + hit.length]); k += hit.length; } else k += 1;
  }

  const out = [];
  let wi = -1;
  let mark = null;       // 열려 있는 점선 span
  let markEnd = -1;
  tokens.forEach((t, i) => {
    let node;
    if (isWord(t)) {
      wi += 1;
      const m = marks.find(([s]) => s === wi);
      if (m) { mark = h("span", { class: "vocab-mark" }); markEnd = m[1]; out.push(mark); }
      node = h("span", { class: "w" + (changed && changed.has(wi) ? " diff" : ""), text: t });
      (mark || { append: (n) => out.push(n) }).append(node);
      if (mark && wi + 1 === markEnd) mark = null;
    } else {
      node = document.createTextNode(t);
      // 구 안의 띄어쓰기는 점선 안에 둔다
      if (mark && i + 1 < tokens.length) mark.append(node); else out.push(node);
    }
  });
  return out;
}

/** 단어로 나뉜 영어 문장 요소. 원문은 data-raw에 둬서 단어장이 바뀌면 다시 그린다. */
export function enText(text, { tag = "div", cls = "", changed = null } = {}) {
  const el = h(tag, { class: `en en-text ${cls}`.trim(), tabindex: "0" }, words(text, changed));
  el.dataset.raw = text;
  if (changed) el.dataset.changed = [...changed].join(",");
  return el;
}

/** root 안의 영어 문장들을 지금 단어장 기준으로 다시 그린다 (점선 갱신). */
export function refreshMarks(root) {
  if (!root) return;
  for (const el of root.querySelectorAll(".en-text")) {
    const changed = el.dataset.changed ? new Set(el.dataset.changed.split(",").map(Number)) : null;
    el.replaceChildren(...words(el.dataset.raw, changed));
  }
}

// ----- 교정 문장에서 바뀐 단어 찾기 (최장 공통 부분열) -----
export function changedWords(original, corrected) {
  const norm = (s) => (s.match(/[A-Za-z]+(?:['’][A-Za-z]+)*/g) || []).map((w) => w.toLowerCase().replace("’", "'"));
  const a = norm(original || "");
  const b = norm(corrected || "");
  const dp = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const keep = new Set();
  for (let i = 0, j = 0; i < a.length && j < b.length;) {
    if (a[i] === b[j]) { keep.add(j); i++; j++; } else if (dp[i + 1][j] >= dp[i][j + 1]) i++; else j++;
  }
  const changed = new Set();
  b.forEach((_, j) => { if (!keep.has(j)) changed.add(j); });
  return changed.size === b.length ? new Set() : changed;   // 다 바뀌었으면 밑줄은 의미가 없다
}

// 펼친 카드 ↔ 작은 버튼. 처음엔 펼쳐져 있다.
function foldCard(kind, name, chipText, body, note = null) {
  const wrap = h("div", { class: `fold ${kind}` });
  const chip = h("button", { class: "fold-chip", text: chipText, "aria-expanded": "false" });
  const noteEl = h("span", { class: "fold-note", text: note ? `· ${note}` : "" });
  const panel = h("div", { class: "fold-body" },
    h("div", { class: "fold-head" }, h("span", { class: "fold-name", text: name }), noteEl,
      h("button", { class: "fold-close", text: "접기 ▲", "aria-label": `${name} 접기`, onclick: () => set(false) })),
    body);
  function set(open) {
    panel.hidden = !open;
    chip.hidden = open;
  }
  chip.addEventListener("click", () => set(true));
  wrap.append(panel, chip);
  set(true);
  wrap.dataset.kind = kind;
  wrap.setNote = (t) => { noteEl.textContent = t ? `· ${t}` : ""; };
  return wrap;
}

function correctionCard(c, original, { onSpeak, onSave, saved }) {
  const extra = c.alt || c.native;     // 듣기·저장 대상: 다른 표현이 있으면 그것, 없으면 교정 문장
  const actions = h("div", { class: "fold-actions" });
  if (onSpeak) actions.append(h("button", { class: "btn small", onclick: () => onSpeak(extra) }, "▶ 듣기"));
  if (onSave) {
    const b = h("button", { class: "btn small", text: "+ 이 문장도 저장" });
    b.addEventListener("click", async () => {
      b.disabled = true;
      const ok = await onSave(extra, c);
      if (ok) doneCheck(b, "저장됨");
      else b.textContent = "+ 이 문장도 저장";
      b.disabled = ok;
    });
    actions.append(b);
  }
  return foldCard("fix", "원어민은 이렇게 말해요", "원어민 표현 보기 ▼", [
    enText(c.native, { cls: "fold-main", changed: changedWords(original, c.native) }),
    c.why_ko ? h("div", { class: "fold-why", text: c.why_ko }) : null,
    c.alt ? [h("div", { class: "fold-sep" }), h("div", { class: "fold-sub", text: "이렇게도 말해요" }),
      enText(c.alt, { cls: "fold-alt" })] : null,
    c.extend ? [h("div", { class: "fold-sep" }), h("div", { class: "fold-sub", text: "이렇게 이어 말할 수도 있어요" }),
      enText(c.extend)] : null,
    actions.childElementCount ? actions : null,
  ], saved ? "단어장에 자동 저장됨" : null);
}

function helpCard(text) {
  return foldCard("help", "도움말", "도움말 보기 ▼", h("div", { text }));
}

/**
 * @param msg  Message(JSON): role, text, via_voice, correction, help_ko, translation_ko
 * @param opts onSpeak(text): 듣기 (없으면 버튼 없음), onSave(text, correction): '+ 이 문장도 저장',
 *             saved: 교정이 단어장에 자동 저장됐는지, pending: 보내는 중 표시
 */
export function renderMessage(msg, { onSpeak = null, onSave = null, saved = false, pending = false } = {}) {
  if (msg.role === "user") {
    const text = (msg.via_voice ? "🎤 " : "") + msg.text;
    return h("div", { class: "msg user" },
      h("div", { class: "bubble" + (pending ? " pending" : ""), text }),
      msg.correction ? correctionCard(msg.correction, msg.text, { onSpeak, onSave, saved }) : null,
      msg.help_ko ? helpCard(msg.help_ko) : null);
  }

  const actions = h("div", { class: "msg-actions" });
  if (onSpeak) actions.append(h("button", { text: "▶ 다시 듣기", onclick: () => onSpeak(msg.text) }));
  let trans = null;
  if (msg.translation_ko) {
    trans = h("div", { class: "trans", text: msg.translation_ko, hidden: true });
    const toggle = h("button", { class: "sub", "aria-expanded": "false" });
    const sync = () => {
      toggle.textContent = trans.hidden ? "한국어 번역 ▼" : "번역 접기 ▲";
      toggle.setAttribute("aria-expanded", String(!trans.hidden));
    };
    toggle.addEventListener("click", () => { trans.hidden = !trans.hidden; sync(); });
    sync();
    actions.append(toggle);
  }
  const bubble = h("div", { class: "bubble" }, enText(msg.text), trans, actions.childElementCount ? actions : null);
  return h("div", { class: "msg ai" }, h("div", { class: "msg-row" }, h("div", { class: "avatar", text: "AI" }), bubble));
}

export function typingBubble() {
  return h("div", { class: "msg ai" }, h("div", { class: "msg-row" }, h("div", { class: "avatar", text: "AI" }),
    h("div", { class: "bubble typing", text: "…", "aria-label": "AI가 답장을 쓰는 중" })));
}
