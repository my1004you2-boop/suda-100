// 사전 (시안 6-2 영한, 6-2b 한영). 뜻·설명은 Gemini, 발음 기호는 Free Dictionary.
// #/dict?q=단어&dir=en|ko 로 바로 찾을 수 있다 (미니 사전의 '사전에서 자세히').
import { call } from "../bridge.js";
import { emptyState, fill, h, icon, loading, toast } from "../dom.js";
import { doneCheck, shake } from "../motion.js";
import { startChat } from "./chat.js";

const SUB = { en: "영어 단어의 뜻과 발음, 내 대화 속 쓰임을 보여 줘요", ko: "한국어로 찾으면 상황별로 자연스러운 표현을 비교해 드려요" };
const MARK = { ok: "✓", caution: "△", avoid: "✕" };
const SOURCE_NOTE = "뜻·설명: AI(Gemini) · 발음: Free Dictionary API · AI 설명은 틀릴 수 있어요";
const hasHangul = (s) => /[가-힣]/.test(s);

let lastDir = "en";   // 화면을 다시 열어도 고른 방향 유지

export function render(root, { speech, hasMic, params, go }) {
  let dir = params.dir === "ko" || params.dir === "en" ? params.dir : lastDir;
  let home = null;
  let today = null;     // 오늘의 표현 (따로 받는다)
  let lastSimilar = null;
  let busy = false;
  let recording = false;

  const speak = speech ? async (text, accent = null) => {
    const r = await call("speak", text.replace(/\([^)]*\)/g, "").trim(), accent);
    if (r.error) toast(r.error, { error: true });
  } : null;

  const sub = h("p", { class: "dict-sub" });
  const seg = h("div", { class: "pill-seg", role: "radiogroup", "aria-label": "사전 방향" });
  const input = h("input", { type: "search", class: "dict-input", "aria-label": "찾을 말", autocomplete: "off" });
  const mic = speech && hasMic ? h("button", { class: "btn icon dict-mic", "aria-label": "말로 찾기 (누르고 말하기)" }, icon("mic")) : null;
  const recent = h("div", { class: "dict-recent" });
  const result = h("div", { class: "dict-result" });
  const side = h("div", { class: "dict-side" });
  const layout = h("div", { class: "dict-layout" }, result, side);

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      search(input.value);
    }
  });

  if (mic) {
    mic.addEventListener("pointerdown", async (e) => {
      e.preventDefault();
      const r = await call("mic_start");
      if (r.error) return toast(r.error, { error: true });
      recording = true;
      mic.classList.add("recording");
    });
    const stop = async () => {
      if (!recording) return;
      recording = false;
      mic.classList.remove("recording");
      const r = await call("mic_stop", dir === "ko" ? "ko" : "en");
      if (r.error) return toast(r.error, { error: true });
      if (r.text) { input.value = r.text; search(r.text); }
    };
    mic.addEventListener("pointerup", stop);
    mic.addEventListener("pointerleave", stop);
  }

  function setDir(d, { keep = false } = {}) {
    dir = d;
    lastDir = d;
    sub.textContent = SUB[d];
    input.placeholder = d === "ko" ? "한국어로 찾기 (예: 약속을 잡다)" : "영어 단어나 표현 (예: follow up on)";
    fill(seg, [["en", "영한"], ["ko", "한영"]].map(([v, l]) => h("button", { role: "radio", "aria-checked": String(v === d),
      class: v === d ? "on" : "", text: l, onclick: () => { if (dir !== v) { setDir(v); if (!keep) showStart(); input.focus(); } } })));
  }

  function drawRecent() {
    const items = (home && home.recent) || [];
    fill(recent, items.length ? [h("span", { class: "muted", text: "최근 검색" }),
      items.map((x) => h("button", { class: "recent-chip", text: x.q, onclick: () => { setDir(x.dir); search(x.q); } }))] : null);
  }

  function scopeRow(scope, stage) {
    if (!scope) return null;
    const L = home.labels;
    return h("div", { class: "scope-row" }, h("span", { class: "muted", text: "사용 범위" }),
      ["friend", "work", "formal"].map((k, n) => [n ? h("span", { class: "dotsep", text: "·" }) : null,
        h("span", { class: `scope ${scope[k]}`, text: `${MARK[scope[k]]} ${L.scope[k]}` })]),
      stage ? [h("span", { class: "spacer" }), h("span", { class: "scope-goal" }, "목표 · ", h("b", { text: L.stage_goal[stage] }))] : null);
  }

  function stageBadge(stage) {
    return stage ? h("span", { class: `stage-badge ${stage}` }, h("i"), home.labels.stages[stage]) : null;
  }

  function addButton(text, extra, inVocab, cls = "btn pill outline") {
    const b = h("button", { class: cls, text: inVocab ? "✓ 단어장에 있어요" : "+ 단어장", disabled: inVocab });
    b.addEventListener("click", async () => {
      b.disabled = true;
      const r = await call("vocab_add", text, extra.meaning_ko || "", "manual", extra.context || {}, extra.pos || "",
        extra.stage || null, extra.extra || null);
      if (r.error) { b.disabled = false; return toast(r.error, { error: true }); }
      doneCheck(b, "단어장에 있어요");
      toast(r.created ? `'${text}'을(를) 단어장에 저장했어요` : "이미 단어장에 있는 표현이에요", { ok: true });
    });
    return b;
  }

  function talkButton(text) {
    return h("button", { class: "btn pill brand", onclick: () => startChat("daily", { practice: [text] }) },
      icon("mic"), "이 표현으로 1분 말하기");
  }

  // ----- 영한 -----
  function drawEn(r) {
    const scope = r.usage_scope;
    const accentBtns = speak ? [
      h("button", { class: "btn pill outline small", onclick: () => speak(r.headword, "us") }, icon("speaker"), "미국"),
      h("button", { class: "btn pill outline small", onclick: () => speak(r.headword, "gb") }, icon("speaker"), "영국"),
    ] : null;
    const senses = r.senses.length
      ? h("ol", { class: "senses" }, r.senses.map((s) => h("li", {},
        h("div", { class: "sense-ko", text: s.meaning_ko }),
        s.example_en ? h("div", { class: "sense-en en", text: s.example_en }) : null,
        s.example_ko ? h("div", { class: "sense-tr", text: s.example_ko }) : null)))
      : h("div", {}, r.definitions.length ? [h("p", { class: "muted", text: r.ai_error || "AI 연결이 없어 영어 뜻만 보여요" }),
        h("ol", { class: "senses" }, r.definitions.map((d) => h("li", {}, h("div", { class: "sense-en en" }, `(${d.pos}) ${d.definition}`),
          d.example ? h("div", { class: "sense-tr en", text: d.example }) : null)))] : null);
    const mine = r.mine && r.mine.length ? h("div", { class: "box mine" },
      h("div", { class: "box-title", text: `내 대화에서 쓴 문장 · ${r.mine[0].date_label} ${r.mine[0].mode_label}` }),
      r.mine.map((m) => h("a", { class: "box-line en", href: `#/history?id=${encodeURIComponent(m.session_id)}`, text: `"${m.text}"` })))
      : h("div", { class: "box mine empty" }, h("div", { class: "box-title", text: "내 대화에서 쓴 문장" }),
        h("div", { class: "muted", text: "아직 대화에서 쓴 적이 없어요. 오늘 한 번 써 볼까요?" }));
    const cm = r.common_mistake ? h("div", { class: "box" }, h("div", { class: "box-title muted", text: "이렇게 틀리기 쉬워요" }),
      h("div", { class: "box-line en" }, h("s", { text: r.common_mistake.wrong }), " → ", r.common_mistake.right)) : null;
    const meaning = r.senses.length ? r.senses[0].meaning_ko : "";

    fill(result, h("article", { class: "card dict-card" },
      h("div", { class: "dict-head" },
        h("h2", { class: "headword en", text: r.headword }),
        r.ipa ? h("span", { class: "ipa", text: r.ipa }) : null,
        accentBtns,
        r.pos_ko ? h("span", { class: "badge brand", text: r.pos_ko }) : null,
        stageBadge(r.stage)),
      scopeRow(scope, r.stage),
      r.freshness ? h("p", { class: "muted small", text: [r.freshness, r.region].filter(Boolean).join(" · ") }) : null,
      senses,
      h("div", { class: "box-row" }, mine, cm),
      h("div", { class: "dict-foot" }, h("span", { class: "muted small", text: SOURCE_NOTE }),
        h("div", { class: "dict-actions" }, addButton(r.headword, { meaning_ko: meaning, pos: r.pos_ko, stage: r.stage,
          extra: scope && r.stage === "slang" ? { usage_scope: scope, freshness: r.freshness, region: r.region } : null },
        r.in_vocab),
        talkButton(r.headword)))));
    drawSide(r.similar);
  }

  // ----- 한영 -----
  function drawKo(r) {
    const best = r.options.find((o) => o.natural) || r.options[0];
    fill(result,
      h("div", { class: "ko-head" }, h("h2", { text: `'${r.query}' 상황별 표현 ${r.options.length}` }),
        h("span", { class: "muted small", text: SOURCE_NOTE })),
      h("div", { class: "ko-grid" }, r.options.map((o) => h("article", { class: "card ko-card" + (o.natural ? " best" : "") },
        h("div", { class: "ko-tags" }, h("span", { class: "badge brand", text: o.situation || "표현" }),
          o.natural ? h("span", { class: "badge deep", text: "가장 자연스러워요" }) : null, stageBadge(o.stage)),
        h("div", { class: "ko-text" }, h("span", { class: "en", text: o.text }),
          speak ? h("button", { class: "btn icon small round", "aria-label": `${o.text} 듣기`, onclick: () => speak(o.text) }, icon("speaker")) : null),
        h("div", { class: "muted", text: o.desc_ko }),
        o.example_en ? h("div", { class: "ko-ex en", text: `"${o.example_en}"` }) : null,
        addButton(o.text, { meaning_ko: r.query, stage: o.stage, context: { sentence: o.example_en } }, o.in_vocab, "btn pill outline small")))),
      best ? h("div", { class: "practice-banner" },
        h("div", { class: "grow" }, h("div", { class: "pb-sub", text: "바로 써 보기" }),
          h("div", { class: "pb-main", text: `${r.practice_ko || "AI 친구와 이 표현을 써 보세요"} · ${best.text} 사용` })),
        talkButton(best.text)) : null);
    fill(side);
    layout.classList.add("full");   // 한영 결과는 시안처럼 넓게
  }

  function drawSide(similar) {
    layout.classList.remove("full");
    lastSimilar = similar;
    if (!home) return;
    const t = today;
    const todayCard = !t ? h("article", { class: "card side-card" }, h("div", { class: "side-title", text: "오늘의 표현" }), loading())
      : h("article", { class: "card side-card" },
      h("div", { class: "side-title" }, h("span", { text: "오늘의 표현" }), stageBadge(t.stage)),
      h("button", { class: "today-word en", text: t.text, onclick: () => { setDir("en"); search(t.text); } }),
      h("p", {}, `${t.meaning_ko} — `, h("span", { class: "en", text: `"${t.example}"` })),
      t.example_ko ? h("p", { class: "muted small", text: t.example_ko }) : null,
      h("div", { class: "scope-tag" },
        h("div", {}, ["friend", "work", "formal"].map((k, n) => [n ? " · " : "",
          h("span", { class: `scope ${t.usage_scope[k]}`, text: `${MARK[t.usage_scope[k]]} ${home.labels.scope[k]}` })])),
        h("div", { class: "small", text: [`목표: ${home.labels.stage_goal[t.stage]}`, t.region, t.freshness].filter(Boolean).join(" · ") })),
      dir === "en" ? h("button", { class: "link-btn", text: "한국어로 찾고 싶다면 한영으로 →",
        onclick: () => { setDir("ko"); showStart(); input.focus(); } }) : h("button", { class: "link-btn", text: "영어로 찾고 싶다면 영한으로 →",
        onclick: () => { setDir("en"); showStart(); input.focus(); } }));
    fill(side,
      similar && similar.length ? h("article", { class: "card side-card" }, h("div", { class: "side-title", text: "비슷한 표현" }),
        similar.map((s) => h("div", { class: "similar" },
          h("button", { class: "link-btn strong en", text: s.text, onclick: () => search(s.text) }),
          h("span", { class: "muted", text: s.meaning_ko })))) : null,
      todayCard);
  }

  function showStart() {
    fill(result, emptyState(dir === "ko" ? "한국어로 말하고 싶은 걸 적어 보세요" : "찾고 싶은 영어 단어나 표현을 적어 보세요",
      dir === "ko" ? "상황별로 자연스러운 영어 표현을 2~3개 비교해 드려요" : "뜻, 발음, 사용 범위와 내가 대화에서 쓴 문장을 보여 드려요"));
    drawSide(null);
  }

  async function search(q) {
    q = (q || "").trim();
    if (!q && !busy) {   // 빈 칸으로 찾기: 검색창을 흔든다
      shake(input.closest(".dict-search") || input);
      input.focus();
      return;
    }
    if (!q || busy) return;
    // 한영에서 영어만 쓰거나 영한에서 한글을 쓰면 알아서 방향을 바꾼다
    if (dir === "en" && hasHangul(q)) setDir("ko", { keep: true });
    else if (dir === "ko" && !hasHangul(q)) setDir("en", { keep: true });
    input.value = q;
    busy = true;
    fill(result, h("div", { class: "card dict-card" }, loading()));
    let r;
    try {
      r = await call("dict_search", q, dir);
    } finally {
      busy = false;
    }
    if (r.error) {
      fill(result, r.retry
        ? emptyState(r.error, "AI 연결이 잠시 안 될 때가 있어요",
          h("button", { class: "btn brand pill", text: "다시 찾기", onclick: () => search(q) }))
        : emptyState(r.error, dir === "ko" ? "다른 말로 바꿔서 찾아보세요" : "철자를 확인하거나 한영으로 찾아보세요"));
      drawSide(null);
    } else if (r.direction === "ko") drawKo(r);
    else drawEn(r);
    home = await call("dict_home");
    drawRecent();
  }

  async function loadToday() {
    try {
      today = await call("dict_today");
    } catch (e) {
      console.error(e);
      return;
    }
    if (!layout.classList.contains("full")) drawSide(lastSimilar);
  }

  setDir(dir);
  root.append(h("div", { class: "screen wide" },
    h("div", { class: "screen-head" }, h("div", { class: "grow" }, h("h1", { class: "title", text: "사전" })), sub),
    h("div", { class: "dict-bar" }, seg, h("label", { class: "dict-search" }, icon("search"), input, mic)),
    recent,
    layout));

  call("dict_home").then((d) => {
    home = d;
    drawRecent();
    if (params.q) search(params.q);
    else showStart();
    loadToday();
  });
  input.focus();
}
