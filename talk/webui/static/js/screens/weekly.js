// 주간 리포트 (예전 '주간 평가' 화면을 새 디자인으로).
import { call } from "../bridge.js";
import { emptyState, fill, h, loading } from "../dom.js";
import { reportToggle } from "./daily.js";

export function render(root, { go }) {
  const select = h("select", { class: "select", style: "width: auto", "aria-label": "주 고르기" });
  const body = h("div", {}, loading());
  root.append(h("div", { class: "screen" },
    h("div", { class: "screen-head" }, h("div", { class: "grow" }, h("h1", { class: "title", text: "주간 리포트" })),
      select, reportToggle("weekly", go)),
    body));

  call("weekly_list").then((weeks) => {
    if (!weeks.length) {
      select.hidden = true;
      fill(body, emptyState("첫 평가서는 이번 주가 끝나면 도착해요",
        "한 주 동안 대화하면 코치가 편지와 함께 평가서를 써 줘요"));
      return;
    }
    fill(select, ...weeks.map((w) => h("option", { value: w.week, text: w.title })));
    select.addEventListener("change", () => show(select.value));
    show(weeks[0].week);
  });

  async function show(week) {
    fill(body, loading());
    const r = await call("weekly", week);
    if (!r) return fill(body, emptyState("이 주의 평가서를 읽지 못했어요", ""));
    fill(body, 
      h("div", { class: "card" }, h("div", { class: "card-title", text: r.title }),
        h("p", { class: "letter", text: r.letter })),
      r.level_up ? h("p", { class: "level-up", text: r.level_up }) : null,
      h("div", { class: "grid2", style: "margin-top: 16px" }, r.items.map((it) => h("div", { class: "card sm" },
        h("div", { class: "score-head" }, h("span", { class: "strong", text: it.name }),
          it.score ? h("span", { class: "score-num", text: it.score }) : null),
        h("p", { class: "small muted", text: it.text })))));
  }
}
