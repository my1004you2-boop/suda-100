// 승급전: 준비(시안 5-1)와 결과(5-3 성공, 5-4 아쉬움). 대화 중(5-2)은 chat.js가 그린다.
import { call } from "../bridge.js";
import { emptyState, fill, h, icon, loading, toast } from "../dom.js";
import { countUpAll } from "../motion.js";
import { chatActive, startPromo } from "./chat.js";
import { hex } from "./home.js";

function back(go) {
  return h("button", { class: "link-btn back-link", text: "← 홈으로", onclick: () => go("home") });
}

export const prep = {
  render(root, { go, speech, hasMic }) {
    const screen = h("div", { class: "screen promo-screen" }, loading());
    root.append(screen);
    call("promo_info").then((p) => {
      if (!p.ready) {
        fill(screen, back(go), emptyState("지금은 승급전 단이 아니에요",
          `${p.rank.promo_at || ""}단에 도착하면 승급전이 열려요. 오늘의 퀘스트로 단을 쌓아 보세요.`,
          h("div", { class: "row-gap" }, h("button", { class: "btn brand pill", text: "홈으로", onclick: () => go("home") }))));
        return;
      }
      const r = p.rank;
      const dots = Array.from({ length: p.tries_total }, (_, i) => h("i", { class: i < p.tries_left ? "on" : "" }));
      const canStart = p.tries_left > 0;
      const busy = p.chat_active || chatActive();
      const start = h("button", { class: "btn brand big", disabled: !canStart, onclick: () => startPromo() },
        icon("chat"), canStart ? "승급전 시작" : "내일 다시 도전할 수 있어요");
      fill(screen,
        back(go),
        h("section", { class: "promo-hero" },
          h("div", { class: "promo-hexes", role: "img", "aria-label": `${r.tier.name} ${r.rank}단에서 ${r.next_tier.name} ${r.rank + 1}단으로` },
            h("div", { class: "ph" }, hex(r.rank, r.tier.id, "huge muted"), h("b", { text: `${r.tier.name} ${r.rank}단` })),
            h("span", { class: "arrow", "aria-hidden": "true", text: "→" }),
            h("div", { class: "ph next" }, hex(r.rank + 1, r.next_tier.id, "huge"), h("b", { text: `${r.next_tier.name} ${r.rank + 1}단` }))),
          h("div", { class: "grow" },
            h("div", { class: "promo-kicker", text: `${r.next_tier.name} 승급전` }),
            h("h1", { class: "promo-hero-title", text: p.mission }),
            h("p", { text: p.desc }))),
        h("div", { class: "promo-grid" },
          h("section", { class: "card" },
            h("h2", { class: "card-title" }, "통과 조건", h("span", { class: "sub-inline", text: " · 3개 모두" })),
            h("ul", { class: "quest-list" }, p.conditions.map((c) => h("li", { class: "quest" },
              h("span", { class: "q-check", "aria-hidden": "true" }),
              h("div", { class: "grow" }, h("div", { class: "q-title", text: c.title }),
                h("div", { class: "q-sub" }, c.expressions
                  ? [c.expressions.flatMap((e, i) => [i ? " · " : "", h("b", { text: e })]), " ", c.sub]
                  : c.sub))))),
            h("p", { class: "small sub promo-note-line", text: p.note })),
          h("section", { class: "card promo-side" },
            h("div", { class: "small sub", text: "오늘 남은 기회" }),
            h("div", { class: "tries", "aria-label": `오늘 남은 기회 ${p.tries_left}번` }, dots,
              h("b", { text: `${p.tries_left} / ${p.tries_total}` })),
            h("div", { class: "small sub", text: "통과 보상" }),
            h("ul", { class: "rewards" }, p.rewards.map((t, i) => h("li", {},
              i === 0 ? hex("", r.next_tier.id, "tiny") : h("span", { class: "plus", "aria-hidden": "true", text: "+" }),
              h("span", { text: t })))),
            busy ? h("p", { class: "small err-text", text: "진행 중인 대화를 먼저 끝내 주세요." }) : null,
            start,
            speech && hasMic && canStart ? h("button", { class: "link-btn voice-link", onclick: () => startPromo({ voice: true }) },
              icon("mic"), "음성으로 도전하기") : null)),
        h("button", { class: "link-btn", text: "전체 랭크와 규칙 보기 →", onclick: () => go("rank") }));
    }).catch((e) => {
      console.error(e);
      fill(screen, emptyState("승급전을 불러오지 못했어요", "잠시 후 다시 열어 주세요."));
    });
  },
};

export const result = {
  render(root, { go }) {
    const screen = h("div", { class: "screen promo-screen" }, loading());
    root.append(screen);
    call("promo_last").then((r) => {
      if (!r || r.passed === undefined) {
        fill(screen, emptyState("아직 승급전 결과가 없어요", "홈에서 승급전에 도전해 보세요.",
          h("div", { class: "row-gap" }, h("button", { class: "btn brand pill", text: "홈으로", onclick: () => go("home") }))));
        return;
      }
      const checks = h("div", { class: "result-checks" }, r.checks.map((c) => h("div", { class: "rc" },
        h("div", { class: "small sub", text: c.label }), h("b", { class: "rc-value", text: c.value }),
        h("div", { class: "rc-mark " + (c.ok ? "ok" : "bad") },
          h("span", { class: "rc-ic", "aria-hidden": "true", text: c.ok ? "✓" : "✕" }), c.ok ? "통과" : "미달"))));
      let body;
      let actions;
      if (r.passed) {
        body = h("div", { class: "result-box reward" }, h("b", { text: "받은 보상" }),
          h("ul", {}, r.rewards.map((t) => h("li", { text: t }))));
        actions = [
          h("button", { class: "btn outline big", text: "친구에게 자랑하기", onclick: async () => {
            const text = `수다백단에서 ${r.tier.name} ${r.rank}단이 됐어요! 미션: ${r.mission}`;
            try {
              await navigator.clipboard.writeText(text);
              toast("자랑 문구를 복사했어요. 친구 기능이 생기기 전까지는 붙여 넣어 보내 주세요", { ok: true });
            } catch {
              toast(text);
            }
          } }),
          h("button", { class: "btn brand big", text: "홈으로", onclick: () => go("home") }),
        ];
      } else {
        const t = r.tips || { items: [] };
        body = t.items.length ? h("div", { class: "result-box" },
          h("b", { class: "sub", text: `다음엔 이것만 조심해요${t.type_ko ? ` · ${t.type_ko}` : ""}` }),
          t.items.map((x) => h("div", { class: "tip" }, h("s", { class: "rv-wrong", text: x.wrong }),
            h("div", { class: "rv-right", text: x.right })))) : null;
        actions = [
          h("button", { class: "btn outline big", text: "홈으로", onclick: () => go("home") }),
          r.tries_left > 0
            ? h("button", { class: "btn brand big", text: `다시 도전 · 남은 기회 ${r.tries_left}`, onclick: () => go("promo") })
            : h("button", { class: "btn brand big", disabled: true, text: "내일 다시 도전할 수 있어요" }),
        ];
      }
      const sub = r.passed
        ? (r.stage_unlocked ? `${r.stage_unlocked} 표현이 열렸어요! ${r.prev_tier.name}에서 배운 표현으로 미션을 해냈어요`
          : `${r.prev_tier.name}에서 배운 표현으로 미션을 해냈어요`)
        : [r.quit ? "도전을 그만뒀어요. " : "", "단은 그대로 ", h("b", { text: `${r.tier.name} ${r.rank}단` }), "이에요. ",
          r.missed === 1 ? "조건 하나만 더 채우면 돼요" : r.missed > 1 ? `조건 ${r.missed}개를 더 채우면 돼요` : "다음엔 끝까지 이어 가 봐요"];
      fill(screen, h("section", { class: "card result-card" + (r.passed ? " passed" : "") },
        h("div", { class: "result-hex" }, hex(r.rank, r.tier.id, "huge")),
        h("div", { class: "result-kicker", text: r.passed ? "승급 성공" : "승급전 결과" }),
        h("h1", { class: "result-title", text: r.passed ? `${r.tier.name} ${r.rank}단이 됐어요!` : "아쉽게 통과하지 못했어요" }),
        h("p", { class: "result-sub" }, sub),
        checks, body, h("div", { class: "result-actions" }, actions)));
      countUpAll(screen, ".rc-value");
    }).catch((e) => {
      console.error(e);
      fill(screen, emptyState("결과를 불러오지 못했어요", "홈에서 단을 확인해 주세요."));
    });
  },
};
