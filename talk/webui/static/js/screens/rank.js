// 수다 랭크 안내 (시안 2-3): 티어 10개, 표현 단계 3개, 단이 오르는 규칙, 다이아몬드부터의 단 하락.
// 숫자는 모두 서버(talk/rules.py)에서 받아 쓴다.
import { call } from "../bridge.js";
import { emptyState, fill, h, loading, toast } from "../dom.js";
import { hex } from "./home.js";

function rulesCard(title, sub, items) {
  return h("section", { class: "card rules-card" },
    h("h2", { class: "card-title" }, title, sub ? h("span", { class: "sub-inline", text: ` · ${sub}` }) : null),
    h("ul", { class: "rules-list" }, items.map((it) => h("li", {},
      h("b", { text: it.title }), h("p", { text: it.text })))));
}

export function render(root, { go }) {
  const screen = h("div", { class: "screen rank-screen" }, loading());
  root.append(screen);
  call("rank_guide").then((g) => {
    const me = g.rank;
    const tiers = h("div", { class: "tier-row" }, g.tiers.map((t) => {
      const current = t.index === me.tier.index;
      return h("div", { class: "tier-card" + (current ? " current" : ""), style: `--tc: var(--tier-${t.id}); --tt: var(--tier-${t.id}-tint)`,
        "aria-current": current ? "true" : null },
      hex(t.first, t.id), h("b", { class: "tier-name", text: t.name }),
      h("span", { class: "small", text: `${t.first}~${t.last}단` }),
      current ? h("span", { class: "badge deep", text: "현재" }) : null);
    }));
    const stageStrip = h("div", { class: "stage-strip" }, g.stages.map((s) =>
      h("div", { class: `stage-tab st-${s.id}` },
        h("b", { text: `${s.num}단계 · ${s.num > 1 ? "+ " : ""}${s.name}` }), h("span", { class: "sub", text: ` ${s.tiers}` }))));
    const decayStrip = h("div", { class: "decay-strip" },
      h("div", { class: "safe", text: `${g.safe_label} · 단이 내려가지 않아요` }),
      h("div", { class: "drop", text: `${g.drop_label} · 쉬면 천천히 내려가요` }));

    const stageCards = h("div", { class: "stage-cards" }, g.stages.map((s) => h("div", { class: `stage-card st-${s.id}` + (s.id === me.stage ? " current" : "") },
      h("div", { class: "small sub strong", text: `${s.num}단계 · ${s.tiers}` }),
      h("h3", { text: s.name }),
      h("div", { class: "goal-box" }, h("div", { class: "small sub", text: "목표" }), h("b", { text: s.goal.title || s.goal }),
        s.goal.desc ? h("div", { class: "small", text: s.goal.desc }) : null),
      h("div", { class: "mix-bar", role: "img", "aria-label": s.mix.map((m) => `${m.name} ${m.pct}%`).join(", ") },
        s.mix.map((m) => h("i", { class: `mx-${m.stage}`, style: `width: ${m.pct}%` }))),
      h("p", { class: "small sub", text: "이번 티어 표현 구성 · " + s.mix.map((m) => `${m.name} ${m.pct}%`).join(" · ") }),
      h("p", { class: "small" }, h("b", { text: "열리는 대화 주제" }), " · " + s.topics.join(" · ")),
      h("p", { class: "stage-ex" }, "예) ", h("i", { text: s.example })))));

    const d = g.decay;
    const rest = d.applies ? h("div", { class: "rest-box" },
      h("span", { class: "grow", text: d.resting_today ? "오늘은 휴식일이에요. 단이 내려가지 않아요."
        : d.days_left ? `다음 하락까지 ${d.days_left}일 · 이번 달 휴식권 ${d.rest_left}번 남음` : `이번 달 휴식권 ${d.rest_left}번 남음` }),
      !d.resting_today && d.rest_left > 0 ? h("button", { class: "btn small pill outline", text: "오늘 휴식권 쓰기",
        onclick: async () => {
          const r = await call("use_rest_day");
          if (r.error) toast(r.error, { error: true });
          else { toast("오늘은 쉬어요. 단이 내려가지 않아요", { ok: true }); go("rank"); }
        } }) : null) : null;

    fill(screen,
      h("div", { class: "screen-head" },
        h("div", { class: "grow" }, h("h1", { class: "title", text: "수다 랭크" }),
          h("p", { class: "subtitle", text: "퀘스트로 단을 쌓고, 10단마다 승급전을 통과해 티어를 올려요" })),
        h("div", { class: "my-rank" }, hex(me.rank, me.tier.id, "big"),
          h("div", {}, h("div", { class: "small sub", text: "내 랭크" }), h("b", { text: `${me.tier.name} ${me.rank}단` })))),
      h("section", { class: "card" }, tiers, stageStrip, decayStrip),
      h("section", { class: "card" },
        h("div", { class: "quest-head" }, h("h2", { class: "card-title", text: "티어마다 배우는 표현이 달라져요" }),
          h("span", { class: "small sub", text: "잠그지 않아요 · AI 대화와 추천 표현의 비중이 바뀌어요" })),
        stageCards,
        h("p", { class: "small sub stage-note", text: `같은 뜻 "I'm very tired"도 단계마다 이렇게 달라져요. 단계가 바뀌어도 이전 표현은 계속 나와요.` })),
      h("div", { class: "rules-grid" }, rulesCard("단은 이렇게 올라요", "", g.rules_up),
        rulesCard(`${g.drop_label.replace(" 이상", "")}부터의 단 하락`, "", g.rules_down)),
      rest);
  }).catch((e) => {
    console.error(e);
    fill(screen, emptyState("랭크 안내를 불러오지 못했어요", "잠시 후 다시 열어 주세요."));
  });
  return () => {};
}
