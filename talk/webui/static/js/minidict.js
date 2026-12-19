// 미니 사전: 단어에 마우스를 올리거나(0.35초) 길게 누르면 뜻 카드가 뜬다. 여러 단어를 드래그하면 구로 찾는다.
// have to처럼 묶어서 봐야 하는 표현의 한 단어면 AI가 표현 전체(phrase)를 알려 주고, 그 단어들을 함께 표시한다.
// 키보드: 영어 문장에 초점을 두고 ←/→로 단어를 고르고 Enter로 연다. Esc로 닫는다.
import { call } from "./bridge.js";
import { h, fill, icon } from "./dom.js";
import { doneCheck } from "./motion.js";

const HOVER_MS = 350;
const LONG_PRESS_MS = 500;
const CLOSE_MS = 250;
const MARGIN = 8;

const cache = new Map();   // "text||sentence" → 결과

/**
 * @param root      단어가 들어 있는 영역 (이벤트 위임)
 * @param onSpeak   발음 듣기 (없으면 버튼 없음)
 * @param onSaved   단어장에 추가한 뒤 (점선 갱신)
 * @param go        화면 이동 (사전에서 자세히)
 * @returns 정리 함수
 */
export function attachMiniDict(root, { onSpeak = null, onSaved = () => {}, go = () => {} }) {
  let card = null;
  let anchorEl = null;     // 지금 카드가 가리키는 단어 span
  let hoverJob = null;
  let closeJob = null;
  let pressJob = null;
  let pressAt = null;
  let reqId = 0;

  const sentenceOf = (el) => el.closest(".en-text")?.dataset.raw || "";

  function clearActive() {
    root.querySelectorAll(".w.active").forEach((w) => w.classList.remove("active"));
  }

  function close() {
    clearTimeout(closeJob);
    reqId += 1;
    if (card) card.remove();
    card = null;
    anchorEl = null;
    clearActive();
  }

  function place(rect) {
    const w = card.offsetWidth;
    const hgt = card.offsetHeight;
    let left = Math.min(Math.max(MARGIN, rect.left), window.innerWidth - w - MARGIN);
    let top = rect.bottom + 6;
    if (top + hgt > window.innerHeight - MARGIN) top = rect.top - hgt - 6;   // 아래가 모자라면 위로
    top = Math.max(MARGIN, Math.min(top, window.innerHeight - hgt - MARGIN));
    card.style.left = `${Math.max(MARGIN, left)}px`;
    card.style.top = `${top}px`;
  }

  async function open(text, sentence, rect, el = null) {
    text = text.replace(/\s+/g, " ").trim();
    if (!text) return;
    close();
    anchorEl = el;
    if (el) el.classList.add("active");
    const mine = ++reqId;
    card = h("div", { class: "minidict", role: "dialog", "aria-label": `${text} 뜻` });
    card.addEventListener("pointerenter", () => clearTimeout(closeJob));
    card.addEventListener("pointerleave", scheduleClose);
    fill(card, h("div", { class: "md-head" }, h("span", { class: "md-word", text })),
      h("div", { class: "md-loading" }, h("span", { class: "spinner" }), h("span", { text: "뜻을 찾는 중…" })));
    document.body.append(card);
    place(rect);

    const key = `${text.toLowerCase()}||${sentence}`;
    let r = cache.get(key);
    if (!r) {
      try {
        r = await call("mini_dict", text, sentence);
      } catch (e) {
        r = { error: "뜻을 찾지 못했어요." };
      }
      if (!r.error) cache.set(key, r);
    }
    if (mine !== reqId || !card) return;
    if (r.phrase && el) markPhrase(r.phrase, el);
    drawCard(r, text, sentence);
    place(rect);
  }

  // 문장에서 고른 단어를 품은 표현의 단어들을 모두 켠다 (have + to)
  function markPhrase(phrase, el) {
    const host = el.closest(".en-text");
    if (!host) return;
    const norm = (t) => t.toLowerCase().replace(/\u2019/g, "'").replace(/[^a-z0-9']/g, "");
    const want = phrase.split(/\s+/).map(norm).filter(Boolean);
    const ws = [...host.querySelectorAll(".w")];
    const at = ws.indexOf(el);
    for (let start = Math.max(0, at - want.length + 1); start <= at; start += 1) {
      const part = ws.slice(start, start + want.length);
      if (part.length === want.length && part.every((w, j) => norm(w.textContent) === want[j])) {
        part.forEach((w) => w.classList.add("active"));
        return;
      }
    }
  }

  function drawCard(r, text, sentence) {
    const phrase = r.phrase || "";
    const multi = text.includes(" ") || Boolean(phrase);
    const save = phrase ? (r.lemma || phrase) : multi ? text : (r.lemma || text);
    const shown = r.text || text;
    const head = h("div", { class: "md-head" },
      h("span", { class: "md-word", text: r.text || text }),
      h("span", { class: "md-meta", text: [r.pos_ko, r.ipa].filter(Boolean).join(" · ") }),
      onSpeak ? h("button", { class: "btn icon small md-play", "aria-label": "발음 듣기",
        onclick: () => onSpeak(r.text || text) }, icon("play")) : null);
    if (r.error && !r.found) {
      fill(card, head, h("div", { class: "md-error", role: "alert", text: r.error }),
        h("div", { class: "md-hint", text: "잠시 후 다시 마우스를 올려 보세요" }));
      return;
    }
    const addBtn = h("button", { class: "btn brand small", text: r.in_vocab ? "✓ 단어장에 있어요" : "+ 단어장에 추가",
      disabled: Boolean(r.in_vocab) });
    addBtn.addEventListener("click", async () => {
      addBtn.disabled = true;
      const res = await call("vocab_add", save, r.meaning_ko || "", "manual", { sentence }, r.pos || "", r.stage || null);
      if (res.error) {
        addBtn.disabled = false;
        addBtn.textContent = "다시 시도";
        return;
      }
      doneCheck(addBtn, "단어장에 있어요");
      r.in_vocab = true;
      onSaved(res);
    });
    const lemmaNote = (phrase || !multi) && r.lemma && r.lemma.toLowerCase() !== shown.toLowerCase()
      ? h("div", { class: "md-lemma", text: `기본형 ${r.lemma}` }) : null;
    fill(card, head, lemmaNote,
      r.meaning_ko ? h("div", { class: "md-meaning", text: r.meaning_ko }) : null,
      r.context_ko ? h("div", { class: "md-context", text: `이 대화에서: ${r.context_ko}` }) : null,
      !r.meaning_ko && r.definitions?.length ? h("div", { class: "md-def en", text: r.definitions[0].definition }) : null,
      h("div", { class: "md-actions" }, addBtn,
        h("button", { class: "link-btn", text: "사전에서 자세히 →", onclick: () => { close(); go("dict", { q: save }); } })),
      h("div", { class: "md-hint", text: phrase ? "함께 쓰는 표현이라 한 덩어리로 보여 줘요"
        : multi ? "구 전체를 단어장에 저장해요" : "여러 단어를 드래그하면 구문으로 저장할 수 있어요" }));
  }

  function scheduleClose() {
    clearTimeout(closeJob);
    closeJob = setTimeout(close, CLOSE_MS);
  }

  // ----- 마우스 -----
  function onOver(e) {
    const w = e.target.closest?.(".w");
    if (!w || e.pointerType === "touch" || !root.contains(w)) return;
    clearTimeout(closeJob);
    if (w === anchorEl || (card && w.classList.contains("active"))) return;   // 같은 표현 안에서 옮겨 다닐 때
    clearTimeout(hoverJob);
    hoverJob = setTimeout(() => {
      if (!window.getSelection().isCollapsed) return;   // 드래그 중이면 단어 카드를 띄우지 않는다
      open(w.textContent, sentenceOf(w), w.getBoundingClientRect(), w);
    }, HOVER_MS);
  }

  function onOut(e) {
    const w = e.target.closest?.(".w");
    if (!w || e.pointerType === "touch") return;
    clearTimeout(hoverJob);
    if (card) scheduleClose();
  }

  // ----- 드래그(구) -----
  function onUp(e) {
    if (e.pointerType === "touch") return;
    setTimeout(() => {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || !sel.rangeCount) return;
      const text = sel.toString().replace(/\s+/g, " ").trim().replace(/^[^A-Za-z]+|[^A-Za-z]+$/g, "");
      const host = sel.anchorNode && sel.anchorNode.parentElement?.closest(".en-text");
      if (!host || !root.contains(host) || !host.contains(sel.focusNode)) return;
      if (text.split(" ").length < 2 || text.length > 80) return;
      clearTimeout(hoverJob);
      open(text, host.dataset.raw, sel.getRangeAt(0).getBoundingClientRect(), null);
    }, 0);
  }

  // ----- 터치: 길게 누르기 -----
  function onDown(e) {
    const w = e.target.closest?.(".w");
    if (!w || e.pointerType !== "touch") return;
    clearTimeout(pressJob);
    pressAt = [e.clientX, e.clientY];
    pressJob = setTimeout(() => open(w.textContent, sentenceOf(w), w.getBoundingClientRect(), w), LONG_PRESS_MS);
  }
  const cancelPress = () => clearTimeout(pressJob);
  function onMove(e) {   // 손가락이 조금 흔들리는 건 괜찮고, 스크롤할 만큼 움직이면 취소
    if (pressAt && Math.hypot(e.clientX - pressAt[0], e.clientY - pressAt[1]) > 10) cancelPress();
  }

  // ----- 키보드 -----
  function onKey(e) {
    if (e.key === "Escape" && card) {
      const back = anchorEl?.closest(".en-text");
      close();
      back?.focus();
      e.stopPropagation();
      return;
    }
    const host = e.target.closest?.(".en-text");
    if (!host || !root.contains(host) || e.target !== host) return;
    const ws = [...host.querySelectorAll(".w")];
    if (!ws.length) return;
    let i = ws.findIndex((w) => w.classList.contains("active"));
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      if (card) close();
      i = i < 0 ? 0 : Math.max(0, Math.min(ws.length - 1, i + (e.key === "ArrowRight" ? 1 : -1)));
      clearActive();
      ws[i].classList.add("active");
      ws[i].scrollIntoView({ block: "nearest" });
    } else if ((e.key === "Enter" || e.key === " ") && i >= 0) {
      e.preventDefault();
      open(ws[i].textContent, host.dataset.raw, ws[i].getBoundingClientRect(), ws[i]);
    }
  }
  function onBlur(e) {
    if (e.target.classList?.contains("en-text") && !card) clearActive();
  }

  function onDocDown(e) {
    if (card && !card.contains(e.target) && !e.target.closest?.(".w")) close();
  }

  root.addEventListener("pointerover", onOver);
  root.addEventListener("pointerout", onOut);
  root.addEventListener("pointerup", onUp);
  root.addEventListener("pointerdown", onDown);
  root.addEventListener("pointercancel", cancelPress);
  root.addEventListener("pointermove", onMove, { passive: true });
  root.addEventListener("focusout", onBlur);
  root.addEventListener("scroll", close, { passive: true });
  document.addEventListener("keydown", onKey, true);
  document.addEventListener("pointerdown", onDocDown);
  window.addEventListener("resize", close);

  return () => {
    close();
    clearTimeout(hoverJob);
    clearTimeout(pressJob);
    document.removeEventListener("keydown", onKey, true);
    document.removeEventListener("pointerdown", onDocDown);
    window.removeEventListener("resize", close);
  };
}
