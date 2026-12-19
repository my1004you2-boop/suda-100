// 일일 리포트 (시안 3-3): 요약·지표 → 오늘 대화 기록 · 틀린 유형 → 고친 문장 · AI 코멘트(내일 추천).
// 예전 화면의 '또 나온 표현' · '이제 맞게 쓴 표현'은 아래에 그대로 둔다.
import { call } from "../bridge.js";
import { emptyState, fill, h, loading } from "../dom.js";
import { countUpAll } from "../motion.js";

export function reportToggle(current, go) {
  const seg = h("div", { class: "pill-seg", role: "radiogroup", "aria-label": "리포트 종류" });
  for (const [id, label] of [["daily", "일일"], ["weekly", "주간"]]) {
    seg.append(h("button", { class: id === current ? "on" : "", role: "radio", "aria-checked": String(id === current),
      text: label, onclick: () => { if (id !== current) go(id); } }));
  }
  return seg;
}

export function render(root, { go, params }) {
  const body = h("div", { class: "report" }, loading());
  const screen = h("div", { class: "screen" }, body);
  root.append(screen);
  let alive = true;
  show(params.date || null);
  return () => { alive = false; };

  async function show(iso) {
    fill(body, loading());
    const r = await call("daily_view", iso);
    if (!alive) return;
    if (!r) {
      if (iso) return fill(body, head(null), emptyState("이 날의 리포트를 읽지 못했어요", ""));
      return fill(body, head(null), emptyState("아직 리포트가 없어요", "대화를 마치면 여기에 그날의 리포트가 생겨요",
        h("button", { class: "btn brand pill", text: "대화 시작하러 가기", onclick: () => go("chat") })));
    }
    fill(body, head(r), summaryCard(r),
      h("div", { class: "grid2 report-grid" }, sessionsCard(r), errorsCard(r)),
      h("div", { class: "grid2 report-grid" }, correctedCard(r), aiCard(r)),
      extraSections(r));
    countUpAll(body, ".kpi-num");   // 대화 시간·문장 수 등이 0부터 착착 올라간다
  }

  function head(r) {
    const nav = (target, label, text) => h("button", { class: "day-arrow", text, "aria-label": label,
      disabled: !target, onclick: () => show(target) });
    return h("div", { class: "screen-head report-head" },
      r ? nav(r.prev_date, "이전 리포트", "‹") : null,
      h("div", { class: "grow" },
        h("h1", { class: "title", text: r ? `${r.title} 리포트` : "일일 리포트" }),
        r ? h("p", { class: "subtitle", text: r.is_today ? "오늘 한 대화를 돌아봐요" : "이날 한 대화를 돌아봐요" }) : null),
      r ? nav(r.next_date, "다음 리포트", "›") : null,
      h("span", { class: "spacer" }),
      reportToggle("daily", go));
  }

  function summaryCard(r) {
    const line = h("p", { class: "report-summary" }, ...r.summary.parts.map((p) => typeof p === "string" ? p
      : p.b ? h("b", { text: p.b }) : h("b", { class: "ok-text", text: p.good })));
    const k = r.kpis;
    const prev = (v, unit = "") => (v === null || v === undefined || !r.prev_name ? null
      : h("span", { class: "kpi-prev", text: `${r.prev_name} ${v}${unit}` }));
    let rateTrend = null;
    if (k.rate.value !== null && k.rate.prev !== null && r.prev_name) {
      const down = k.rate.value < k.rate.prev;
      const same = k.rate.value === k.rate.prev;
      rateTrend = h("span", { class: "kpi-prev" + (down ? " ok-text" : ""),
        text: `${same ? "" : down ? "▼ " : "▲ "}${r.prev_name} ${k.rate.prev}%` });
    }
    return h("div", { class: "card report-top" }, line,
      h("div", { class: "kpis four" },
        kpi("대화 시간", `${k.minutes.value}분`, prev(k.minutes.prev, "분")),
        kpi("말한 문장", String(k.sentences.value), prev(k.sentences.prev)),
        kpi("교정률 · 낮을수록 좋아요", k.rate.value === null ? "–" : `${k.rate.value}%`, rateTrend),
        kpi("새로 저장한 표현", `${k.saved.value}개`, null)));
  }

  function sessionsCard(r) {
    const rows = r.sessions.map((s) => h("div", { class: "inset session-row" },
      h("span", { class: "session-time", text: s.time || "–" }),
      h("div", { class: "grow" },
        h("div", { class: "strong", text: s.label }),
        h("div", { class: "small sub", text: [s.topic, `${s.minutes}분`, `${s.sentences}문장`, `교정 ${s.corrections}`]
          .filter(Boolean).join(" · ") })),
      s.missing ? null : h("button", { class: "link-btn", text: "다시 보기", "aria-label": `${s.label} 대화 다시 보기`,
        onclick: () => { location.hash = `#/history?id=${encodeURIComponent(s.id)}`; } })));
    return h("div", { class: "card" }, h("h2", { class: "card-title", text: r.is_today ? "오늘 대화 기록" : "이날 대화 기록" }),
      h("div", { class: "stack" }, rows));
  }

  function errorsCard(r) {
    const title = h("div", { class: "card-head" }, h("h2", { class: "card-title", text: "틀린 유형" }),
      r.prev_name ? h("span", { class: "small sub", text: `${r.is_today ? "오늘" : "이날"} · ${r.prev_name}와 비교` }) : null);
    if (!r.errors.length) {
      return h("div", { class: "card" }, title,
        h("p", { class: "sub", text: "이날은 틀린 유형이 기록되지 않았어요. 자연스럽게 잘 말했어요" }));
    }
    const rows = r.errors.map((e) => h("div", { class: "err-row" },
      h("span", { class: "err-label", text: e.label }),
      h("span", { class: "err-bar", "aria-hidden": "true" }, h("span", { style: `width:${Math.max(e.pct, 6)}%` })),
      h("span", { class: "err-count" }, `${e.count}회`,
        e.trend ? h("span", { class: `err-trend ${e.trend}`,
          text: (e.trend === "down" ? " ▼ " : e.trend === "up" ? " ▲ " : " ") + e.trend_text }) : null)));
    return h("div", { class: "card" }, title, h("div", { class: "stack" }, rows),
      r.error_note ? h("p", { class: "inset err-note", text: r.error_note }) : null);
  }

  function correctedCard(r) {
    const n = r.corrected.length;
    const item = (it) => h("div", { class: "inset fix-card" },
      h("div", { class: "fix-before en", text: it.original }),
      h("div", { class: "fix-after en", text: it.native }));
    const list = h("div", { class: "stack" }, r.corrected.slice(0, r.corrected_preview).map(item));
    const more = n > r.corrected_preview ? h("button", { class: "link-btn", text: "전체 보기", onclick: () => {
      fill(list, r.corrected.map((it) => {
        const el = item(it);
        if (it.why_ko) el.append(h("div", { class: "small sub", text: it.why_ko }));
        return el;
      }));
      more.remove();
    } }) : null;
    const chips = r.saved.length ? h("div", { class: "saved-row" }, h("span", { class: "small sub strong", text: "저장한 표현" }),
      ...r.saved.map((t) => h("span", { class: "chip en", text: t })),
      r.saved_more ? h("span", { class: "small sub", text: `외 ${r.saved_more}개` }) : null) : null;
    return h("div", { class: "card" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title" }, "고친 문장 ", h("span", { class: "sub-inline", text: `${n}개` })), more),
      n ? list : h("p", { class: "sub", text: "고친 문장이 없어요. 자연스럽게 잘 말했어요" }), chips);
  }

  function aiCard(r) {
    const box = h("div", {});
    const card = h("div", { class: "card" }, h("h2", { class: "card-title", text: "AI 코멘트" }), box);
    const draw = (ai) => {
      const text = h("p", { class: "ai-comment" });
      if (ai.focus) {
        const i = ai.comment.indexOf(ai.focus);
        text.append(ai.comment.slice(0, i), h("b", { text: ai.focus }), ai.comment.slice(i + ai.focus.length));
      } else text.textContent = ai.comment;
      fill(box, text, h("div", { class: "rec-box" },
        h("div", { class: "small strong", text: r.is_today ? "내일 추천 → 내일 홈 화면 '오늘의 추천'에 표시돼요" : "다음 날 추천" }),
        h("div", { class: "rec-text", text: `${ai.rec_label} · ${ai.rec_text} (${ai.rec_minutes}분)` })));
    };
    const load = async () => {
      fill(box, h("div", { class: "row-left" }, h("span", { class: "spinner", "aria-hidden": "true" }),
        h("span", { class: "sub", text: "오늘 대화를 읽고 코멘트를 쓰는 중이에요" })));
      const res = await call("daily_ai", r.date);
      if (!alive) return;
      if (res.ai) return draw(res.ai);
      fill(box, h("p", { class: "sub", text: res.error || "AI 코멘트를 만들지 못했어요" }),
        res.need_key ? h("button", { class: "btn pill outline", text: "설정에서 키 넣기", onclick: () => go("settings", { needKey: true }) })
          : h("button", { class: "btn pill outline", text: "다시 시도", onclick: load }));
    };
    if (r.ai) draw(r.ai);
    else load();
    return card;
  }

  function extraSections(r) {
    const out = [];
    if (r.repeated.length) {
      out.push(section("또 나온 표현 (지난번에도 나왔어요)", r.repeated.map((it) => h("div", { class: "fix-item" },
        h("div", { class: "repeat-line en", text: [`"${it.original}"`, `${it.count}번째`, it.first_seen_title ? `처음 ${it.first_seen_title}` : ""]
          .filter(Boolean).join(" · ") }),
        h("div", { class: "fix-after en", text: `→ ${it.native}` })))));
    }
    if (r.now_correct.length) {
      out.push(section("이제 맞게 쓴 표현", r.now_correct.map((it) => h("div", { class: "fix-item ok-text en",
        text: `"${it.native}"` }))));
    }
    return out.length ? h("div", { class: "grid2 report-grid" }, out) : null;
  }
}

function kpi(name, value, prev) {
  return h("div", { class: "inset kpi" }, h("div", { class: "kpi-name", text: name }),
    h("div", { class: "kpi-line" }, h("span", { class: "kpi-num", text: value }), prev));
}

function section(title, items) {
  return h("div", { class: "card section" }, h("div", { class: "section-title", text: title }), items);
}
