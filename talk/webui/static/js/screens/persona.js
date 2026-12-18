// 커스텀 페르소나 만들기·고치기 (시안 4-1). 미리보기로 받은 첫마디는 대화를 시작할 때 그대로 쓴다.
import { call } from "../bridge.js";
import { emptyState, fill, h, icon, loading, toast } from "../dom.js";
import { chatActive, startCustom } from "./chat.js";

function field(label, input, sub = "") {
  return h("label", { class: "field" }, h("span", { class: "field-label" }, label,
    sub ? h("span", { class: "sub-inline", text: ` · ${sub}` }) : null), input);
}

export function render(root, { go, params }) {
  const screen = h("div", { class: "screen" }, loading());
  root.append(screen);
  call("persona_form", params.id || null).then((f) => {
    const editing = Boolean(f.id);
    const v = { ...f.values, traits: [...f.values.traits] };
    let preview = null;          // {text, translation_ko, key}
    const key = () => JSON.stringify(values());
    const input = (name, placeholder) => {
      const el = h("input", { class: "input", value: v[name] || "", placeholder, maxlength: name === "name" ? 30 : 120 });
      el.addEventListener("input", () => { v[name] = el.value; if (name === "name") drawAvatar(); });
      return el;
    };
    const values = () => ({ name: v.name.trim(), who: v.who.trim(), traits: v.traits, level: v.level,
      situation: v.situation.trim(), me: v.me.trim() });

    const traitBtns = f.traits.map((t) => {
      const b = h("button", { class: "chip-toggle", type: "button", "aria-pressed": String(v.traits.includes(t)), text: t,
        onclick: () => {
          if (v.traits.includes(t)) v.traits = v.traits.filter((x) => x !== t);
          else if (v.traits.length < f.max_traits) v.traits.push(t);
          else return toast(`성격·말투는 ${f.max_traits}개까지 고를 수 있어요`);
          traitBtns.forEach((x) => x.setAttribute("aria-pressed", String(v.traits.includes(x.textContent))));
        } });
      return b;
    });
    const levelBtns = f.levels.map((l) => h("button", { class: "chip-toggle", type: "button", role: "radio",
      "aria-checked": String(l.id === v.level), "aria-pressed": String(l.id === v.level), text: l.label,
      onclick: () => {
        v.level = l.id;
        levelBtns.forEach((x, i) => {
          const on = f.levels[i].id === v.level;
          x.setAttribute("aria-checked", String(on));
          x.setAttribute("aria-pressed", String(on));
        });
      } }));

    const avatar = h("span", { class: "avatar persona-av" });
    const drawAvatar = () => {
      const m = /^커스텀\s*(\d+)$/.exec(v.name.trim());
      avatar.textContent = m ? `C${m[1]}` : (v.name.trim()[0] || "C");
    };
    drawAvatar();
    const bubble = h("div", { class: "preview-bubble" },
      h("p", { class: "muted small", text: "AI가 누구인지와 상황을 적고 미리보기를 눌러 보세요" }));
    const previewBtn = h("button", { class: "btn small pill outline", text: "첫마디 미리보기", onclick: async () => {
      previewBtn.disabled = true;
      fill(bubble, h("span", { class: "spinner", "aria-label": "만드는 중" }));
      const r = await call("persona_preview", values());
      previewBtn.disabled = false;
      if (r.error) {
        preview = null;
        fill(bubble, h("p", { class: "err-text small", text: r.error }));
        return;
      }
      preview = { text: r.text, translation_ko: r.translation_ko, key: key() };
      fill(bubble, h("p", { class: "en", text: r.text }), r.translation_ko ? h("p", { class: "small sub", text: r.translation_ko }) : null);
    } });

    const start = h("button", { class: "btn brand big", onclick: async () => {
      if (chatActive()) return toast("진행 중인 대화를 먼저 끝내 주세요", { actions: [{ label: "대화로 가기", run: () => go("chat") }] });
      start.disabled = true;
      const opening = preview && preview.key === key() ? { text: preview.text, translation_ko: preview.translation_ko } : null;
      const ok = await startCustom(f.id, values(), opening);
      start.disabled = false;
      if (!ok) return;
    } }, icon("chat"), "이 페르소나로 대화 시작");

    const editActions = editing ? h("div", { class: "row-gap" },
      h("button", { class: "btn pill outline", text: "저장", onclick: async () => {
        const r = await call("persona_save", f.id, values());
        if (r.error) return toast(r.error, { error: true });
        toast("페르소나를 저장했어요", { ok: true });
      } }),
      deleteBtn()) : null;

    function deleteBtn() {
      let armed = false;
      const b = h("button", { class: "link-btn danger", text: "이 페르소나 지우기", onclick: async () => {
        if (!armed) {
          armed = true;
          b.textContent = "한 번 더 누르면 지워요 (대화 기록은 남아요)";
          return;
        }
        const r = await call("persona_delete", f.id);
        if (r.error) return toast(r.error, { error: true });
        toast("페르소나를 지웠어요", { ok: true });
        go("chat");
      } });
      return b;
    }

    fill(screen,
      h("div", { class: "screen-head" },
        h("div", { class: "grow" }, h("div", { class: "small strong", text: "대화 · 커스텀 모드" }),
          h("h1", { class: "title", text: editing ? "AI 페르소나 고치기" : "AI 페르소나 만들기" })),
        h("p", { class: "subtitle", text: "원하는 사람과 원하는 상황으로 대화해요" })),
      h("div", { class: "persona-layout" },
        h("section", { class: "card persona-form" },
          field("커스텀 이름", input("name", "커스텀 1"), editing ? "" : "나중에 저장할 때 바꿀 수 있어요"),
          field("AI는 누구인가요?", input("who", "예: 뉴욕 브루클린의 단골 카페 바리스타")),
          h("div", { class: "persona-row" },
            h("div", { class: "field" }, h("span", { class: "field-label", text: "성격·말투" }),
              h("div", { class: "chip-wrap", role: "group", "aria-label": "성격·말투" }, traitBtns)),
            h("div", { class: "field" }, h("span", { class: "field-label", text: "난이도" }),
              h("div", { class: "chip-wrap", role: "radiogroup", "aria-label": "난이도" }, levelBtns))),
          field("상황", input("situation", "예: 아침에 커피를 주문하면서 동네 이야기를 나눠요")),
          field("나는 누구인가요?", input("me", "예: 이 동네로 막 이사 온 한국인"), "선택")),
        h("div", { class: "persona-side" },
          h("section", { class: "card" },
            h("div", { class: "quest-head" }, h("span", { class: "small sub strong", text: "미리보기 · AI의 첫마디" }), previewBtn),
            h("div", { class: "preview-row" }, avatar, bubble)),
          start,
          h("p", { class: "small sub center", text: editing ? "고친 내용은 대화를 시작할 때도 저장돼요"
            : "대화를 마칠 때 다시 쓸지, 저장할지 물어볼게요" }),
          editActions)));
  }).catch((e) => {
    console.error(e);
    fill(screen, emptyState("페르소나를 불러오지 못했어요", "잠시 후 다시 열어 주세요."));
  });
}
