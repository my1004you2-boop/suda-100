// 단어장 (시안 6-1): 빠른 필터 칩, 왼쪽 상세 필터, 표현 카드(학습 단계 막대), 검색.
// 데이터는 한 번에 받아 화면에서 거른다 (항목이 수백 개 수준).
import { call } from "../bridge.js";
import { emptyState, fill, h, icon, loading, toast } from "../dom.js";
import { startChat } from "./chat.js";

const PAGE = 6;
const STATUS_ORDER = ["new", "reviewing", "used", "mastered"];
const PERIODS = [["all", "전체 기간"], ["today", "오늘"], ["week", "이번 주"], ["month", "이번 달"]];
const SCOPE_TEXT = {
  friend: { ok: "친구끼리 OK", caution: "친구끼리도 조심", avoid: "친구끼리도 피하기" },
  work: { ok: "회사에서도 OK", caution: "회사에서는 조심", avoid: "회사에서는 피하기" },
  formal: { ok: "격식 문서 OK", caution: "격식 문서는 조심", avoid: "격식 문서는 피하기" },
};
const SOURCE_CLASS = { manual: "plain", correction: "error", better_phrase: "success", promotion: "warning" };

const emptyFilters = () => ({ period: "all", stage: new Set(), kind: new Set(), source: new Set(), status: new Set(),
  error: new Set(), mode: new Set(), quick: null, q: "" });

function startOf(kind, todayIso) {
  const d = new Date(`${todayIso}T00:00:00`);
  if (kind === "week") d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  if (kind === "month") d.setDate(1);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function matches(it, f, data) {
  if (f.period !== "all" && (it.created_at || "").slice(0, 10) < startOf(f.period, data.today)) return false;
  if (f.quick === "frequent" && !it.frequent) return false;
  if (f.quick === "due" && !it.due) return false;
  if (f.stage.size && !f.stage.has(it.stage)) return false;
  if (f.kind.size && !f.kind.has(it.kind)) return false;
  if (f.source.size && !f.source.has(it.source)) return false;
  if (f.status.size && !f.status.has(it.status)) return false;
  if (f.error.size && !f.error.has(it.error_type)) return false;
  if (f.mode.size && !f.mode.has(it.mode)) return false;
  if (f.q) {
    const ctx = it.context || {};
    const hay = [it.text, it.meaning_ko, ctx.sentence, ctx.corrected, ctx.original].join(" ").toLowerCase();
    if (!hay.includes(f.q.toLowerCase())) return false;
  }
  return true;
}

// 문장 속 표현을 굵게 (변화형 포함)
function boldExpr(sentence, forms) {
  if (!sentence) return [];
  const alts = (forms || []).slice().sort((a, b) => b.length - a.length)
    .map((f) => f.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "\\s+"));
  if (!alts.length) return [sentence];
  const re = new RegExp(`(?<![\\w'])(${alts.join("|")})(?![\\w'])`, "i");
  const m = sentence.match(re);
  if (!m) return [sentence];
  return [sentence.slice(0, m.index), h("b", { text: m[0] }), sentence.slice(m.index + m[0].length)];
}

function stageBadge(stage, labels) {
  return stage ? h("span", { class: `stage-badge ${stage}` }, h("i"), labels.stages[stage]) : null;
}

function scopeLine(it, labels) {
  const sc = it.usage_scope;
  if (!sc) return null;
  const goal = it.stage ? `목표: ${labels.stage_goal[it.stage]}` : null;
  const parts = [goal, ...["friend", "work", "formal"].filter((k) => sc[k] && sc[k] !== "ok" || k === "friend")
    .map((k) => SCOPE_TEXT[k][sc[k]])].filter(Boolean);
  return h("div", { class: "scope-tag", text: parts.join(" · ") });
}

function progress(status, label) {
  const n = STATUS_ORDER.indexOf(status) + 1;
  return h("div", { class: "learn", "aria-label": `학습 단계 ${label} (${n}/4)` },
    h("span", { class: "learn-bar", "aria-hidden": "true" }, [1, 2, 3, 4].map((i) => h("i", { class: i <= n ? "on" : "" }))),
    h("span", { class: "learn-label", text: label }));
}

export function render(root, { speech, go }) {
  const screen = h("div", { class: "screen wide" }, loading());
  root.append(screen);
  let data = null;
  let f = emptyFilters();
  let shown = PAGE;
  let filtersOpen = false;

  const speak = speech ? async (text) => {
    const r = await call("speak", text.replace(/\([^)]*\)/g, "").trim());
    if (r.error) toast(r.error, { error: true });
  } : null;

  async function load() {
    data = await call("vocab_list");
    draw();
  }

  function visible() {
    return data.items.filter((it) => matches(it, f, data));
  }

  function setAndDraw(fn) {
    fn();
    shown = PAGE;
    draw();
  }

  // ----- 카드 -----
  function card(it) {
    const L = data.labels;
    const ctx = it.context || {};
    const head = h("div", { class: "v-head" },
      h("span", { class: "v-text", text: it.text }),
      stageBadge(it.stage, L),
      it.part_of_speech ? h("span", { class: "v-pos", text: it.part_of_speech }) : null,
      h("span", { class: `src-badge ${SOURCE_CLASS[it.source] || "plain"}`, text: L.sources[it.source] || it.source }),
      it.auto_saved ? h("span", { class: "auto-badge", text: "자동" }) : null,
      it.used_in_conversation_count ? h("span", { class: "v-used", text: `✓ 실전 사용 ${it.used_in_conversation_count}회` }) : null,
      it.mistake_count >= 2 ? h("span", { class: "v-again", text: `↻ ${it.mistake_count}번째 실수` }) : null);

    let example = null;
    const wrong = ctx.sentence || ctx.original;
    if (it.source === "correction" && wrong && ctx.corrected && wrong !== ctx.corrected) {
      example = h("div", { class: "v-example" }, h("s", { text: `"${wrong}"` }), " → \"",
        boldExpr(ctx.corrected, it.forms), "\"");
    } else if (ctx.corrected || ctx.sentence) {
      const s = ctx.corrected || ctx.sentence;
      example = h("div", { class: "v-example" }, "\"", boldExpr(s, it.forms), "\"");
    }
    const meaning = it.meaning_ko || (it.error_type ? `틀린 유형: ${L.error_types[it.error_type] || it.error_type}` : "");

    let delStep = false;
    const del = h("button", { class: "link-btn subtle", text: "삭제" });
    del.addEventListener("click", async () => {
      if (!delStep) {
        delStep = true;
        del.textContent = "정말 삭제할까요?";
        del.classList.add("danger");
        setTimeout(() => { delStep = false; del.textContent = "삭제"; del.classList.remove("danger"); }, 4000);
        return;
      }
      await call("vocab_remove", it.id);
      toast(`'${it.text}'을(를) 단어장에서 지웠어요`);
      load();
    });

    const foot = h("div", { class: "v-foot" },
      [it.date_label, it.mode_label].filter(Boolean).join(" · "),
      it.conversation_id ? [" · ", h("a", { class: "link-btn", href: `#/history?id=${encodeURIComponent(it.conversation_id)}`,
        text: "대화에서 보기 →" })] : null,
      h("span", { class: "spacer" }), del);

    return h("article", { class: "v-card" },
      h("div", { class: "v-main" }, head,
        meaning ? h("div", { class: "v-meaning", text: meaning }) : null,
        example, scopeLine(it, L), foot),
      h("div", { class: "v-side" }, progress(it.status, it.status_ko),
        speak ? h("button", { class: "btn icon", "aria-label": `${it.text} 듣기`, onclick: () => speak(it.text) },
          icon("play")) : null));
  }

  // ----- 필터 -----
  function checkGroup(title, key, entries, counts) {
    return h("fieldset", { class: "f-group" }, h("legend", { text: title }),
      entries.map(([value, label, extra]) => {
        const box = h("input", { type: "checkbox", checked: f[key].has(value) });
        box.addEventListener("change", () => setAndDraw(() => {
          if (box.checked) f[key].add(value); else f[key].delete(value);
          if (key === "stage") f.quick = null;
        }));
        return h("label", { class: "f-row" }, box, extra || h("span", { text: label }),
          h("span", { class: "f-count", text: String(counts[value] || 0) }));
      }));
  }

  function countBy(fn) {
    const c = {};
    for (const it of data.items) { const k = fn(it); c[k] = (c[k] || 0) + 1; }
    return c;
  }

  function filterPanel() {
    const L = data.labels;
    const period = h("select", { "aria-label": "기간" }, PERIODS.map(([v, l]) => h("option", { value: v, text: l, selected: f.period === v })));
    period.addEventListener("change", () => setAndDraw(() => { f.period = period.value; }));
    const errs = Object.keys(countBy((it) => it.error_type)).filter(Boolean);
    const modes = Object.keys(countBy((it) => it.mode)).filter(Boolean);
    return h("aside", { class: "card f-panel" + (filtersOpen ? " open" : ""), "aria-label": "필터" },
      h("div", { class: "f-title" }, h("span", { text: "필터" }),
        h("button", { class: "link-btn", text: "초기화", onclick: () => setAndDraw(() => { f = emptyFilters(); }) })),
      h("label", { class: "f-label", text: "기간" }), period,
      checkGroup("표현 단계", "stage", Object.keys(L.stages).map((k) => [k, L.stages[k], stageBadge(k, L)]),
        countBy((it) => it.stage)),
      checkGroup("유형", "kind", Object.entries(L.kinds), countBy((it) => it.kind)),
      checkGroup("출처", "source", Object.entries(L.sources), countBy((it) => it.source)),
      checkGroup("학습 상태", "status", STATUS_ORDER.map((k) => [k, L.statuses[k]]), countBy((it) => it.status)),
      errs.length ? checkGroup("틀린 유형", "error", errs.map((k) => [k, L.error_types[k] || k]), countBy((it) => it.error_type)) : null,
      modes.length ? checkGroup("대화 주제", "mode", modes.map((k) => [k, L.modes[k] || k]), countBy((it) => it.mode)) : null);
  }

  function activeChips() {
    const L = data.labels;
    const chips = [];
    const add = (text, clear) => chips.push(h("button", { class: "f-chip", "aria-label": `${text} 필터 지우기`,
      onclick: () => setAndDraw(clear) }, text, " ×"));
    if (f.period !== "all") add(PERIODS.find((p) => p[0] === f.period)[1], () => { f.period = "all"; });
    if (f.quick === "frequent") add("자주 틀림", () => { f.quick = null; });
    if (f.quick === "due") add("복습할 때 됨", () => { f.quick = null; });
    const groups = { stage: L.stages, kind: L.kinds, source: L.sources, status: L.statuses, error: L.error_types, mode: L.modes };
    for (const [key, names] of Object.entries(groups)) {
      for (const v of f[key]) add(names[v] || v, () => { f[key].delete(v); });
    }
    if (f.q) add(`"${f.q}"`, () => { f.q = ""; });
    return chips;
  }

  function quickChips() {
    const L = data.labels;
    const stageCount = countBy((it) => it.stage);
    const onlyStage = f.stage.size === 1 ? [...f.stage][0] : null;
    const chip = (label, active, onclick, extra = null) => h("button", { class: "q-chip" + (active ? " active" : ""),
      "aria-pressed": String(active), onclick }, extra, label);
    const noFilter = !f.quick && !f.stage.size;
    return h("div", { class: "q-chips", role: "group", "aria-label": "빠른 필터" },
      chip(`전체 ${data.items.length}`, noFilter, () => setAndDraw(() => { f.stage.clear(); f.quick = null; })),
      Object.keys(L.stages).map((k) => chip(`${L.stages[k]} ${stageCount[k] || 0}`, onlyStage === k && !f.quick,
        () => setAndDraw(() => { f.stage = new Set([k]); f.quick = null; }), h("i", { class: `dot ${k}` }))),
      h("span", { class: "q-sep", "aria-hidden": "true" }),
      chip(`자주 틀림 ${data.items.filter((x) => x.frequent).length}`, f.quick === "frequent",
        () => setAndDraw(() => { f.quick = f.quick === "frequent" ? null : "frequent"; f.stage.clear(); })),
      chip(`복습할 때 됨 ${data.items.filter((x) => x.due).length}`, f.quick === "due",
        () => setAndDraw(() => { f.quick = f.quick === "due" ? null : "due"; f.stage.clear(); })));
  }

  function practice(items) {
    const list = items.filter((x) => x.status !== "mastered").slice(0, 8).map((x) => x.text);
    if (!list.length) return toast("연습할 표현이 없어요. 필터를 바꿔 보세요");
    startChat("daily", { practice: list });
  }

  // ----- 그리기 -----
  let searchEl = null;
  function draw() {
    const focusSearch = document.activeElement === searchEl;
    const s = data.summary;
    const items = visible();
    searchEl = h("input", { type: "search", class: "v-search", placeholder: "단어·뜻·문장 검색", value: f.q,
      "aria-label": "단어장 검색" });
    searchEl.addEventListener("input", () => {
      clearTimeout(searchEl.job);
      searchEl.job = setTimeout(() => setAndDraw(() => { f.q = searchEl.value.trim(); }), 250);
    });

    const head = h("div", { class: "screen-head" },
      h("div", { class: "grow" }, h("h1", { class: "title", text: "단어장" }),
        h("p", { class: "subtitle" }, `전체 ${s.total}개 · 외우는 중 ${s.learning}개 · 외움 ${s.mastered}개 · 지금 단계 `,
          h("b", { text: `${s.stage_num}단계 ${s.stage_ko}` }))),
      h("div", { class: "head-actions" },
        h("button", { class: "btn pill outline", text: "퀴즈로 복습하기", onclick: () => go("quiz") }),
        h("button", { class: "btn pill brand", text: "이 표현들로 대화하기", onclick: () => practice(items) })));

    if (!data.items.length) {
      fill(screen, head, emptyState("단어장이 비어 있어요", "대화에서 교정받은 표현이 여기에 자동으로 모여요. 사전에서 찾은 표현도 저장할 수 있어요.",
        h("div", { class: "row-gap" }, h("button", { class: "btn brand pill", text: "대화하러 가기", onclick: () => go("chat") }),
          h("button", { class: "btn pill outline", text: "사전 열기", onclick: () => go("dict") }))));
      return;
    }

    const chips = activeChips();
    const list = items.length
      ? h("div", { class: "card v-list" }, items.slice(0, shown).map(card),
        items.length > shown ? h("button", { class: "link-btn more", text: `${Math.min(PAGE, items.length - shown)}개 더 보기`,
          onclick: () => { shown += PAGE; draw(); } }) : null)
      : emptyState("조건에 맞는 표현이 없어요", "필터를 줄이거나 검색어를 바꿔 보세요",
        h("button", { class: "btn pill outline", text: "필터 모두 지우기", onclick: () => setAndDraw(() => { f = emptyFilters(); }) }));

    fill(screen, head,
      h("div", { class: "v-toolbar" }, quickChips(), searchEl),
      h("button", { class: "btn pill outline f-toggle", "aria-expanded": String(filtersOpen),
        text: filtersOpen ? "필터 닫기" : "필터 열기", onclick: () => { filtersOpen = !filtersOpen; draw(); } }),
      h("div", { class: "v-layout" }, filterPanel(),
        h("section", { class: "v-results", "aria-label": "표현 목록" },
          h("div", { class: "v-status" }, chips, h("span", { class: "muted", text: `결과 ${items.length}개 · 최근순` }),
            h("span", { class: "spacer" }),
            chips.length ? h("button", { class: "link-btn", text: "필터 모두 지우기",
              onclick: () => setAndDraw(() => { f = emptyFilters(); }) }) : null),
          list,
          h("p", { class: "v-note" }, "표현 단계: ", h("b", { text: "구어체" }), "는 직접 써 보기, ", h("b", { text: "슬랭" }),
            "은 알아듣기 먼저(친구끼리만), ", h("b", { text: "관용구" }), "는 상황에 맞게 쓰기가 목표예요. 문법 교정은 단계와 상관없이 따로 모여요."))));
    if (focusSearch) {
      searchEl.focus();
      searchEl.setSelectionRange(searchEl.value.length, searchEl.value.length);
    }
  }

  load().catch((e) => {
    console.error(e);
    fill(screen, emptyState("단어장을 열지 못했어요", "앱을 다시 켜 주세요."));
  });
}
