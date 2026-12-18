// 일일 리포트 (Phase 1: 예전 화면 내용 그대로, 새 디자인). 시안 3-3은 Phase 7.
import { call } from "../bridge.js";
import { emptyState, fill, h, loading } from "../dom.js";

export function render(root) {
  const select = h("select", { class: "select", style: "width: auto", "aria-label": "날짜 고르기" });
  const body = h("div", {}, loading());
  root.append(h("div", { class: "screen" },
    h("div", { class: "screen-head" }, h("div", { class: "grow" }, h("h1", { class: "title", text: "일일 리포트" })),
      select),
    body));

  call("daily_list").then((dates) => {
    if (!dates.length) {
      select.hidden = true;
      fill(body, emptyState("아직 리포트가 없어요", "오늘 첫 대화를 시작해 볼까요?",
        h("a", { class: "btn brand pill", href: "#/home", text: "대화 시작하러 가기" })));
      return;
    }
    fill(select, ...dates.map((d) => h("option", { value: d.date, text: d.title })));
    select.addEventListener("change", () => show(select.value));
    show(dates[0].date);
  });

  async function show(iso) {
    fill(body, loading());
    const r = await call("daily", iso);
    if (!r) return fill(body, emptyState("이 날의 리포트를 읽지 못했어요", ""));
    const sections = [];
    if (r.learned.length) {
      sections.push(section("오늘 배운 원어민 표현", r.learned.map((it) => h("div", { class: "fix-item" },
        h("div", { class: "fix-before en", text: it.original }),
        h("div", { class: "fix-after en", text: it.native }),
        it.why_ko ? h("div", { class: "small muted", text: it.why_ko }) : null))));
    }
    if (r.repeated.length) {
      sections.push(section("또 나온 표현 (지난번에도 나왔어요)", r.repeated.map((it) => h("div", { class: "fix-item" },
        h("div", { class: "repeat-line en", text: `"${it.original}" · ${it.count}번째 · 처음 ${it.first_seen_title}` }),
        h("div", { class: "fix-after en", text: `→ ${it.native}` })))));
    }
    if (r.now_correct.length) {
      sections.push(section("이제 맞게 쓴 표현", r.now_correct.map((it) => h("div", { class: "fix-item ok-text en",
        text: `"${it.native}"` }))));
    }
    fill(body, 
      h("p", { class: "report-line", text: [r.title, ...r.modes, ...r.topics].join(" · ") }),
      h("div", { class: "kpis" },
        kpi(`${r.minutes}분`, "대화 시간"), kpi(String(r.user_messages), "내가 한 말"),
        kpi(String(r.learned.length), "원어민 표현")),
      sections.length ? sections : emptyState("이 날은 고칠 표현이 없었어요", "자연스럽게 잘 말했어요"));
  }
}

function kpi(num, name) {
  return h("div", { class: "card sm" }, h("div", { class: "kpi-num", text: num }), h("div", { class: "kpi-name", text: name }));
}

function section(title, items) {
  return h("div", { class: "card section" }, h("div", { class: "section-title", text: title }), items);
}
