// 설정. 테마는 고르는 즉시 적용·저장되고, 나머지는 [설정 저장]으로 저장한다.
// 연결 테스트·모델 목록·프로필(시안 1-3의 나머지)은 Phase 2.
import { call } from "../bridge.js";
import { fill, h, loading } from "../dom.js";
import { applyTheme } from "../theme.js";

const THEMES = [
  { id: "light", name: "라이트", sub: "따뜻하고 친근하게" },
  { id: "dark", name: "다크", sub: "깊고 몰입감 있게" },
  { id: "system", name: "시스템 기본", sub: "기기 설정 따라가기" },
];

export function render(root, { params }) {
  const screen = h("div", { class: "screen" }, loading());
  root.append(screen);
  call("settings").then((data) => build(screen, data, params || {}));
}

function build(screen, data, params) {
  const v = data.values;

  // 화면 테마
  const themeBtns = THEMES.map((t) => {
    const b = h("button", { role: "radio", "aria-checked": String(v.theme === t.id), onclick: () => pickTheme(t.id) },
      h("span", { class: "strong", text: t.name }), h("span", { class: "seg-sub", text: t.sub }));
    b.dataset.theme = t.id;
    return b;
  });
  async function pickTheme(id) {
    applyTheme(id);
    themeBtns.forEach((b) => b.setAttribute("aria-checked", String(b.dataset.theme === id)));
    await call("set_theme", id);
  }

  // AI 연결
  const key = h("input", { class: "input", type: "password", autocomplete: "off", spellcheck: "false",
    "aria-label": "Gemini API 키" });
  key.value = v.api_key;
  const model = h("input", { class: "input", spellcheck: "false", "aria-label": "모델 이름" });
  model.value = v.model;

  // 학습
  const goal = h("input", { class: "input", type: "number", min: "1", max: "600", style: "width: 120px",
    "aria-label": "하루 목표(분)" });
  goal.value = v.daily_goal_min;

  // 음성
  const voice = h("select", { class: "select", "aria-label": "영어 음성" },
    data.voices.map((o) => h("option", { value: o.value, text: o.label })));
  voice.value = v.voice;
  let speed = v.speed;
  const speedBtns = data.speeds.map((o) => {
    const b = h("button", { role: "radio", "aria-checked": String(o.value === speed), text: o.label,
      onclick: () => { speed = o.value; speedBtns.forEach((x) => x.setAttribute("aria-checked", String(x === b))); } });
    return b;
  });
  const auto = h("input", { type: "checkbox", role: "switch", "aria-label": "자동 읽기" });
  auto.checked = v.auto_read;
  const mic = h("select", { class: "select", "aria-label": "마이크" },
    h("option", { value: "", text: "기본 마이크" }),
    data.mics.map((o) => h("option", { value: String(o.value), text: o.label })));
  mic.value = v.mic_device === null ? "" : String(v.mic_device);

  const status = h("span", { class: "small", role: "status" });
  if (params.needKey) {
    status.className = "small err-text";
    status.textContent = "Gemini API 키를 먼저 넣어 주세요";
  }

  async function save() {
    const r = await call("save_settings", {
      api_key: key.value, model: model.value, daily_goal_min: goal.value, voice: voice.value, speed,
      auto_read: auto.checked, mic_device: mic.value === "" ? null : Number(mic.value),
    });
    goal.value = r.values.daily_goal_min;
    model.value = r.values.model;
    status.className = "small ok-text";
    status.textContent = "저장했어요";
  }

  function cancel() {
    fill(screen, loading());
    call("settings").then((d) => build(screen, d, {}));
  }

  const voiceCard = data.speech ? h("div", { class: "card" },
    h("div", { class: "card-title", text: "음성" }),
    h("div", { class: "field" }, h("label", { class: "field-label", text: "영어 음성" }), voice),
    h("div", { class: "field" }, h("span", { class: "field-label", text: "읽기 속도" }),
      h("div", { class: "seg", role: "radiogroup", "aria-label": "읽기 속도" }, speedBtns)),
    h("div", { class: "field" }, h("div", { class: "toggle-row" },
      h("div", { class: "grow", style: "flex: 1" }, h("div", { class: "field-label", text: "자동 읽기" }),
        h("div", { class: "field-hint", text: "AI 답장이 오면 바로 소리로 읽어 줘요" })),
      h("label", { class: "switch" }, auto, h("span")))),
    h("div", { class: "field" }, h("label", { class: "field-label", text: "마이크" }), mic)) : null;

  fill(screen, 
    h("div", { class: "screen-head" }, h("div", { class: "grow" }, h("h1", { class: "title", text: "설정" }))),
    h("div", { class: "grid2" },
      h("div", { class: "stack" },
        h("div", { class: "card" },
          h("div", { class: "card-title", text: "화면 테마" }),
          h("div", { class: "seg", role: "radiogroup", "aria-label": "화면 테마" }, themeBtns),
          h("p", { class: "field-hint", style: "margin-top: 14px", text: "바꾸면 모든 화면에 바로 적용되고, 다음에 열어도 유지돼요" })),
        h("div", { class: "card" },
          h("div", { class: "card-title", text: "학습" }),
          h("div", { class: "field" }, h("label", { class: "field-label", text: "하루 목표 (분)" }), goal))),
      h("div", { class: "stack" },
        h("div", { class: "card" },
          h("div", { class: "card-title", text: "AI 연결" }),
          h("div", { class: "field" }, h("label", { class: "field-label", text: "Gemini API 키" }), key,
            h("span", { class: "field-hint", text: "키는 이 기기에만 저장돼요" })),
          h("div", { class: "field" }, h("label", { class: "field-label", text: "모델" }), model),
          h("p", { class: "field-hint", style: "margin-top: 14px",
            text: "무료 Gemini는 대화를 서비스 개선에 쓸 수 있어요. 실제 회사 정보는 넣지 마세요." })),
        voiceCard)),
    h("div", { class: "settings-actions" }, status,
      h("button", { class: "btn pill", text: "취소", onclick: cancel }),
      h("button", { class: "btn primary pill", text: "설정 저장", onclick: save })));

  if (params.needKey) key.focus();
}
