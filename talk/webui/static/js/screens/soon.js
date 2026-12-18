// 아직 만들지 않은 화면(단어장, 사전)의 빈 상태.
import { emptyState, h } from "../dom.js";

export function soon(title, text) {
  return {
    render(root) {
      root.append(h("div", { class: "screen" },
        h("div", { class: "screen-head" }, h("div", { class: "grow" }, h("h1", { class: "title", text: title }))),
        h("div", { class: "card" }, emptyState("준비 중이에요", text))));
    },
  };
}
