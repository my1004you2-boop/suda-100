// 홈 (시안 2-1 평소, 2-2 승급전 대기): 단 막대, 오늘의 퀘스트(또는 승급전 카드), 친구(준비 중), 복습할 표현.
import { call } from "../bridge.js";
import { emptyState, fill, h, icon, loading, toast } from "../dom.js";
import { chatActive, startChat } from "./chat.js";

// 티어 육각형 (티어 색은 tokens.css의 --tier-*)
export function hex(n, tierId, cls = "") {
  return h("span", { class: `hex ${cls}`, style: `--tc: var(--tier-${tierId})`, "aria-hidden": "true" }, String(n));
}

function rankCard(home, go) {
  const { rank: r, bars, quests_done: qd } = home;
  const ready = r.promo_ready;
  const head = h("div", { class: "rank-head" },
    h("div", { class: "grow" },
      h("span", { class: "chip" + (ready ? " reward" : ""),
        text: ready ? `${r.tier.name} · 승급전 대기` : `${r.tier.name} · ${r.tier.first}~${r.tier.last}단` }),
      h("div", { class: "rank-big" }, h("b", { text: `${r.rank}단` }), h("span", { text: ` / ${r.max}단` }))),
    ready
      ? h("div", { class: "rank-next-hex", role: "img", "aria-label": `${r.rank}단에서 ${r.next_tier.name} ${r.rank + 1}단으로` },
        hex(r.rank, r.tier.id, "muted"), h("span", { class: "arrow", text: "→" }), hex(r.rank + 1, r.next_tier.id))
      : r.promo_at ? h("div", { class: "rank-next" },
        h("div", { class: "small sub", text: "다음 승급전" }),
        h("div", { class: "rank-next-title", text: `${r.promo_at}단 · ${r.next_tier.name} 승급전` }),
        h("div", { class: "small sub", text: `${r.left}단 남음` })) : null);

  const initial = home.initial || "나";
  const chart = h("div", { class: "rank-bars", role: "img",
    "aria-label": `지금 ${r.rank}단. ${ready ? "승급전 대기 중" : `퀘스트 ${qd}/3`}` },
  bars.map((b, i) => {
    const height = 22 + (i / Math.max(1, bars.length - 1)) * 78;
    const nextTier = b.n > r.tier.last;
    let label = String(b.n);
    let cls = b.state;
    if (b.promo && b.state !== "done") { label = "승급전"; cls += " promo"; }
    if (ready && nextTier) { cls = "next-tier"; label = b.tier_start ? b.tier_name : String(b.n); }
    if (b.state === "next") label = `${b.n}단`;
    return h("div", { class: `rb ${cls}` },
      h("div", { class: "rb-top" },
        b.state === "me" ? h("span", { class: "rb-me", title: "나", text: initial }) : null,
        b.state === "next" ? h("span", { class: "chip", text: `퀘스트 ${qd}/3` }) : null),
      h("div", { class: "rb-bar", style: `height: ${height}%` },
        b.state === "next" ? h("i", { style: `height: ${(qd / 3) * 100}%` }) : null),
      h("div", { class: "rb-label", text: label }));
  }));

  const info = ready
    ? h("p", { class: "rank-note", text: `${r.tier.name}의 마지막 단에 도착했어요. 승급전을 통과하면 ${r.next_tier.name} ${r.rank + 1}단이 돼요.` })
    : r.promo_at ? h("div", { class: "promo-info" },
      h("b", { text: "승급전이란?" }),
      h("span", { text: `${r.promo_at}단을 채우면 열리는 특별 대화 미션이에요. 통과하면 ${r.promo_at + 1}단 ${r.next_tier.name}가 되고 다음 표현이 열려요.` }),
      h("button", { class: "link-btn reward", text: "랭크 안내 보기 →", onclick: () => go("rank") })) : null;

  const d = home.decay;
  const decay = d.applies && d.warn ? h("div", { class: "decay-warn", role: "status" },
    h("span", { class: "grow", text: `${d.days_left}일 뒤 1단 내려가요. 오늘 퀘스트를 하나만 해도 멈춰요.` }),
    d.rest_left > 0 && !d.resting_today ? h("button", { class: "link-btn", text: `휴식권 쓰기 (${d.rest_left}번 남음)`,
      onclick: async () => {
        const res = await call("use_rest_day");
        if (res.error) toast(res.error, { error: true });
        else { toast("오늘은 쉬어요. 단이 내려가지 않아요", { ok: true }); go("home"); }
      } }) : null) : null;
  return h("section", { class: "card rank-card" }, head, chart, info, decay);
}

function questRow(q) {
  let sub;
  if (q.id === "chat") {
    sub = q.done ? h("div", { class: "q-sub ok-text", text: `${q.total}분 채움 · 완료` })
      : h("div", { class: "q-progress" },
        h("div", { class: "bar" }, h("i", { style: `width: ${q.total ? (q.progress / q.total) * 100 : 0}%` })),
        h("span", { class: "small sub", text: `${q.progress} / ${q.total}분` }));
  } else if (q.id === "quiz") {
    sub = h("div", { class: "q-sub" + (q.done ? " ok-text" : ""),
      text: q.done ? `${q.total}문제 중 ${q.correct}개 정답 · 완료` : `${q.progress} / ${q.total}문제 풀었어요` });
  } else {
    sub = h("div", { class: "q-sub" + (q.done ? " ok-text" : "") },
      q.done ? `${q.expr} 써먹기 · 완료` : ["대화에서 ", h("b", { text: q.expr }), " 한 번 쓰기"]);
  }
  return h("li", { class: "quest" + (q.done ? " done" : "") },
    h("span", { class: "q-check", role: "img", "aria-label": q.done ? "완료" : "아직" }, q.done ? "✓" : ""),
    h("div", { class: "grow" }, h("div", { class: "q-title", text: q.title }), sub));
}

function weekMini(home) {
  return h("div", { class: "week-mini", "aria-label": "이번 주 대화한 날" },
    h("span", { class: "small sub", text: "이번 주" }),
    home.week.map((d) => h("span", { class: "wd" + (d.done ? " done" : "") + (d.today ? " today" : ""),
      title: `${d.name}요일 ${d.done ? "대화함" : "아직"}`, text: d.name })));
}

function questCard(home, ctx) {
  const { quests, quests_done: qd, rank: r } = home;
  const active = home.chat_active || chatActive();
  let foot = ["3개 모두 완료하면 ", h("b", { text: `${r.rank + 1}단` }), "으로 올라가요"];
  if (home.rewarded) foot = "오늘의 퀘스트를 모두 끝냈어요. 내일 또 만나요";
  else if (r.rank >= r.max) foot = "3개 모두 완료하면 오늘의 퀘스트 달성!";
  return h("section", { class: "card quest-card" },
    h("div", { class: "quest-head" }, h("h2", { class: "card-title", text: "오늘의 퀘스트" }),
      h("span", { class: "quest-count", text: `${qd} / 3 완료` })),
    h("ul", { class: "quest-list" }, quests.map(questRow)),
    h("p", { class: "quest-foot" }, foot),
    h("button", { class: "btn brand big", onclick: () => ctx.go("chat") }, icon("chat"), active ? "대화로 돌아가기" : "대화 시작"),
    active ? null : h("button", { class: "link-btn voice-link", onclick: () => ctx.go("chat", { voice: 1 }) },
      icon("mic"), "음성으로 대화하기"),
    weekMini(home));
}

// 어제 리포트의 '내일 추천' (시안 3-3 → 다음 날 홈)
function tipRow(home, active) {
  const t = home.tip;
  if (!t) return null;
  return h("div", { class: "home-tip" },
    h("div", { class: "grow" },
      h("div", { class: "small sub strong", text: `오늘의 추천 · ${t.from}에서` }),
      h("div", { class: "strong", text: `${t.mode_label} · ${t.text} (${t.minutes}분)` })),
    active ? null : h("button", { class: "btn small pill outline", text: "이걸로 시작",
      "aria-label": `${t.mode_label} 모드로 대화 시작`, onclick: () => startChat(t.mode) }));
}

function promoCard(home, ctx) {
  const p = home.promo;
  const dots = Array.from({ length: p.tries_total }, (_, i) => h("i", { class: i < p.tries_left ? "on" : "" }));
  return h("section", { class: "card promo-card" },
    h("div", { class: "promo-top" },
      h("span", { class: "promo-kicker", text: `${p.next_tier.name} 승급전 도전 가능` }),
      h("span", { class: "promo-dots", "aria-label": `남은 기회 ${p.tries_left}번` }, dots, ` 기회 ${p.tries_left}`)),
    h("h2", { class: "promo-title", text: p.mission }),
    h("ul", { class: "promo-rules" }, p.rules.map((t) => h("li", { text: t }))),
    h("div", { class: "promo-quest" }, `오늘의 퀘스트 ${home.quests_done}/3 · `,
      home.rewarded ? h("b", { text: "승급전 기회 +1 받음" }) : ["모두 끝내면 ", h("b", { text: "승급전 기회 +1" })]),
    h("button", { class: "btn brand big", disabled: p.tries_left <= 0, onclick: () => ctx.go("promo") },
      h("span", { class: "hex-ic", "aria-hidden": "true" }), p.tries_left > 0 ? "승급전 도전" : "내일 다시 도전할 수 있어요"),
    h("button", { class: "link-btn on-deep", onclick: () => ctx.go("chat") }, icon("chat"), "일반 대화하기"));
}

function friendsCard(home) {
  const r = home.rank;
  return h("section", { class: "card friends-card" },
    h("div", { class: "quest-head" }, h("h2", { class: "card-title", text: "친구들의 단" }),
      h("span", { class: "badge", text: "준비 중" })),
    h("div", { class: "friend me" },
      h("span", { class: "f-num", text: "1" }), h("span", { class: "f-av", text: home.initial || "나" }),
      h("span", { class: "grow f-name", text: home.name ? `${home.name} (나)` : "나" }),
      h("span", { class: "small sub", text: r.promo_ready ? `${r.tier.name} · 승급전` : r.tier.name }),
      h("b", { class: "f-rank", text: `${r.rank}단` })),
    emptyState("친구 기능은 준비 중이에요", "곧 친구를 초대해서 서로의 단을 볼 수 있어요."));
}

function reviewCard(home, ctx) {
  const rv = home.review;
  return h("section", { class: "card review-card" },
    h("div", { class: "quest-head" },
      h("h2", { class: "card-title" }, "복습할 표현", h("span", { class: "sub-inline", text: ` · ${rv.count}개 남음` })),
      rv.can_quiz ? h("button", { class: "link-btn", text: "1분 퀴즈", onclick: () => ctx.go("quiz", { size: 5 }) }) : null),
    rv.items.length ? rv.items.map((it) => h("button", { class: "review-item", onclick: () => ctx.go("vocab") },
      it.wrong ? h("s", { class: "rv-wrong", text: it.wrong }) : null,
      h("span", { class: "rv-right", text: it.right }),
      !it.wrong && it.meaning_ko ? h("span", { class: "small sub", text: it.meaning_ko }) : null))
      : emptyState("지금 복습할 표현이 없어요", "대화하면서 고친 표현이 단어장에 모이면 여기서 복습해요."));
}

export function render(root, ctx) {
  const screen = h("div", { class: "screen" }, loading());
  root.append(screen);
  call("home").then((home) => {
    const banner = home.banner ? h("div", { class: "banner" }, h("span", { text: home.banner }),
      h("span", { class: "spacer" }),
      h("button", { class: "link-btn", style: "color: inherit", text: "평가서 보기",
        onclick: () => { call("dismiss_banner"); ctx.go("weekly"); } })) : null;
    fill(screen,
      h("div", { class: "screen-head" }, h("div", { class: "grow" },
        h("h1", { class: "title", text: home.greeting }),
        h("p", { class: "subtitle", text: `"${home.quote}" · ${home.date_label}` }))),
      banner,
      tipRow(home, home.chat_active || chatActive()),
      h("div", { class: "home-top" }, rankCard(home, ctx.go),
        home.rank.promo_ready ? promoCard(home, ctx) : questCard(home, ctx)),
      h("div", { class: "home-bottom" }, friendsCard(home), reviewCard(home, ctx)));
    ctx.refreshNav();
    // 오늘의 표현은 하루 한 번 AI가 고른다. 고른 뒤 퀘스트 글자를 맞춘다
    if (!home.rank.promo_ready && !home.quests[2].done) {
      call("dict_today").then((t) => {
        const b = screen.querySelector(".quest:last-child .q-sub b");
        if (b && t && t.text) b.textContent = t.text;
      }).catch(() => {});
    }
  }).catch((e) => {
    console.error(e);
    fill(screen, emptyState("홈을 불러오지 못했어요", "잠시 후 다시 열어 주세요."));
  });
  return () => {};
}
