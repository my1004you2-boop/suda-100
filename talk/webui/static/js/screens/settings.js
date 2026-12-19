// 1-3 AI 연결 · 설정. 첫 실행 2/2단계에서도 같은 화면을 쓴다(onboarding).
// 테마는 고르는 즉시 적용·저장되고, 나머지는 [설정 저장]으로 저장한다.
import { call } from "../bridge.js";
import { fill, h, loading, toast } from "../dom.js";
import { applyTheme } from "../theme.js";
import { shake } from "../motion.js";

const THEMES = [
  { id: "light", name: "라이트", sub: "따뜻하고 친근하게" },
  { id: "dark", name: "다크", sub: "깊고 몰입감 있게" },
  { id: "system", name: "시스템 기본", sub: "기기 설정 따라가기" },
];
const CUSTOM_MODEL = "__custom__";

export function render(root, { params }) {
  const screen = h("div", { class: "screen" }, loading());
  root.append(screen);
  call("settings").then((data) => build(screen, data, params || {}));
}

function radios(options, current, onPick, label, extraClass = "") {
  const btns = options.map((o) => {
    const b = h("button", { role: "radio", "aria-checked": String(o.value === current), onclick: () => {
      btns.forEach((x) => x.setAttribute("aria-checked", String(x === b)));
      onPick(o.value);
    } }, o.content);
    return b;
  });
  return h("div", { class: `seg ${extraClass}`, role: "radiogroup", "aria-label": label }, btns);
}

function build(screen, data, params) {
  const v = data.values;
  const onboarding = Boolean(params.onboarding);
  const state = { goal: v.daily_goal_min, speed: v.speed };

  // ----- 화면 테마 -----
  const themeSeg = radios(THEMES.map((t) => ({ value: t.id, content: [h("span", { class: "strong", text: t.name }),
    h("span", { class: "seg-sub", text: t.sub })] })), v.theme, async (id) => {
    applyTheme(id);
    await call("set_theme", id);
  }, "화면 테마", "accent");

  // ----- AI 연결 -----
  const key = h("input", { class: "input", type: "password", autocomplete: "off", spellcheck: "false",
    "aria-label": "Gemini API 키", placeholder: "AIza로 시작하는 키" });
  key.value = v.api_key;
  const keyStatus = h("div", { class: "status", role: "status" });
  if (v.api_key) { keyStatus.className = "status muted"; keyStatus.textContent = "키는 이 기기에만 저장돼요"; }
  if (params.needKey) { keyStatus.className = "status err"; keyStatus.textContent = "Gemini API 키를 먼저 넣어 주세요"; }

  const modelSelect = h("select", { class: "select", "aria-label": "모델" });
  const modelCustom = h("input", { class: "input", spellcheck: "false", "aria-label": "모델 이름 직접 입력",
    placeholder: "모델 이름", hidden: true, style: "margin-top: 8px" });
  function drawModels(models, selected) {
    fill(modelSelect, models.map((m) => h("option", { value: m.value, text: m.label })),
      h("option", { value: CUSTOM_MODEL, text: "직접 입력…" }));
    modelSelect.value = models.some((m) => m.value === selected) ? selected : CUSTOM_MODEL;
    modelCustom.value = selected;
    modelCustom.hidden = modelSelect.value !== CUSTOM_MODEL;
  }
  drawModels(data.models, v.model);
  modelSelect.addEventListener("change", () => {
    modelCustom.hidden = modelSelect.value !== CUSTOM_MODEL;
    if (!modelCustom.hidden) modelCustom.focus();
  });
  const model = () => (modelSelect.value === CUSTOM_MODEL ? modelCustom.value.trim() : modelSelect.value);

  const testBtn = h("button", { class: "btn", style: "border: 2px solid var(--primary); font-weight: 700",
    text: "연결 테스트", onclick: testConnection });
  async function testConnection() {
    testBtn.disabled = true;
    keyStatus.className = "status muted";
    keyStatus.textContent = "연결해 보는 중…";
    const r = await call("test_connection", key.value, model());
    testBtn.disabled = false;
    keyStatus.className = "status " + (!r.ok ? "err" : r.warning ? "warn" : "ok");
    keyStatus.textContent = (r.ok && !r.warning ? "✓ " : "") + r.message;
    if (!r.ok) shake(key);   // 키가 틀렸거나 비었으면 입력칸을 흔든다
    if (r.models && r.models.length) {
      const current = model();
      const list = [...new Set([...data.models.map((m) => m.value), ...r.models])];
      drawModels(list.map((m) => ({ value: m, label: data.models.find((x) => x.value === m)?.label || m })), current);
    }
  }

  // ----- 학습 -----
  const goalOptions = [...new Set([...data.goal_options, v.daily_goal_min])].sort((a, b) => a - b);
  const goalSeg = radios(goalOptions.map((m) => ({ value: m, content: `${m}분` })), v.daily_goal_min,
    (m) => { state.goal = m; }, "하루 목표");

  // ----- 음성 -----
  let voiceCard = null;
  const voice = h("select", { class: "select", "aria-label": "영어 음성" },
    data.voices.map((o) => h("option", { value: o.value, text: o.label })));
  voice.value = v.voice;
  const speedLabel = h("span", { class: "field-hint" });
  const speed = h("input", { type: "range", class: "range", min: String(data.speed_range.min),
    max: String(data.speed_range.max), step: String(data.speed_range.step), "aria-label": "읽기 속도" });
  speed.value = String(state.speed);
  const showSpeed = () => {
    state.speed = Number(speed.value);
    speedLabel.textContent = `${state.speed.toFixed(2).replace(/0$/, "")}배`;
    speed.setAttribute("aria-valuetext", speedLabel.textContent);
  };
  speed.addEventListener("input", showSpeed);
  showSpeed();
  const auto = h("input", { type: "checkbox", role: "switch", "aria-label": "자동 읽기" });
  auto.checked = v.auto_read;
  const mic = h("select", { class: "select", "aria-label": "마이크" },
    h("option", { value: "", text: "기본 마이크" }),
    data.mics.map((o) => h("option", { value: String(o.value), text: o.label })));
  mic.value = v.mic_device === null ? "" : String(v.mic_device);
  if (data.speech) {
    voiceCard = h("div", { class: "card" },
      h("div", { class: "card-title", text: "음성" }),
      h("div", { class: "field" }, h("span", { class: "field-label", text: "영어 음성" }), voice),
      h("div", { class: "field" }, h("div", { class: "field-row" }, h("span", { class: "field-label", text: "읽기 속도" }),
        speedLabel), speed),
      h("div", { class: "field" }, h("div", { class: "toggle-row" },
        h("div", { style: "flex: 1" }, h("div", { class: "field-label", text: "자동 읽기" }),
          h("div", { class: "field-hint", text: "AI 답변을 소리로 바로 읽어요" })),
        h("label", { class: "switch" }, auto, h("span")))),
      h("div", { class: "field" }, h("span", { class: "field-label", text: "마이크" }), mic));
  }

  const status = h("span", { class: "status", role: "status" });

  async function save() {
    const r = await call("save_settings", {
      api_key: key.value, model: model(), daily_goal_min: state.goal, voice: voice.value, speed: state.speed,
      auto_read: auto.checked, mic_device: mic.value === "" ? null : Number(mic.value),
    });
    if (onboarding) {
      toast(r.values.api_key ? "준비 끝! 이제 대화를 시작해 볼까요?" : "AI 키는 나중에 설정에서 넣을 수 있어요");
      location.hash = "#/home";
      return;
    }
    status.className = "status ok";
    status.textContent = "저장했어요";
  }

  function cancel() {
    fill(screen, loading());
    call("settings").then((d) => build(screen, d, params));
  }

  const summary = data.profile_summary;
  fill(screen,
    h("div", { class: "screen-head" }, h("div", { class: "grow" },
      onboarding ? h("div", { class: "step-label", text: "2 / 2 단계" }) : null,
      h("h1", { class: "title", text: onboarding ? "AI 연결 · 설정" : "설정" }),
      onboarding ? h("p", { class: "subtitle", text: "첫 화면의 '설정'과 같은 화면이에요. 키를 넣고 연결 테스트를 눌러 보세요." }) : null)),
    h("div", { class: "grid2" },
      h("div", { class: "stack" },
        h("div", { class: "card" },
          h("div", { class: "card-title", text: "화면 테마" }), themeSeg,
          h("p", { class: "field-hint", style: "margin-top: 14px", text: "바꾸면 모든 화면에 바로 적용되고, 다음에 열어도 유지돼요" })),
        h("div", { class: "card" },
          h("div", { class: "card-title", text: "학습" }),
          h("div", { class: "field" }, h("span", { class: "field-label", text: "하루 목표" }), goalSeg),
          h("button", { class: "row-btn", onclick: () => { location.hash = "#/profile"; } },
            h("span", { text: "프로필 · 프리셋 관리" }),
            h("span", { class: "muted", text: summary || "아직 없음" }), h("span", { "aria-hidden": "true", text: "›" })))),
      h("div", { class: "stack" },
        h("div", { class: "card" },
          h("div", { class: "card-title", text: "AI 연결" }),
          h("div", { class: "field" },
            h("div", { class: "field-row" }, h("span", { class: "field-label", text: "Gemini API 키" }),
              h("a", { href: data.key_help_url, target: "_blank", rel: "noopener", class: "small hit",
                style: "color: var(--text2)", text: "발급 방법 보기 ↗" })),
            h("div", { class: "row" }, key, testBtn), keyStatus),
          h("div", { class: "field" }, h("span", { class: "field-label", text: "모델" }), modelSelect, modelCustom),
          h("p", { class: "field-hint", style: "margin-top: 14px",
            text: "무료 Gemini는 대화를 서비스 개선에 쓸 수 있어요. 실제 회사 정보는 넣지 마세요." })),
        voiceCard)),
    h("div", { class: "settings-actions" },
      onboarding ? h("a", { class: "link-btn", href: "#/profile?onboarding=1", text: "이전",
        style: "display: inline-flex; align-items: center; margin-right: auto" }) : null,
      status,
      onboarding ? null : h("button", { class: "btn pill", text: "취소", onclick: cancel }),
      h("button", { class: "btn primary pill", text: onboarding ? "저장하고 시작하기" : "설정 저장", onclick: save })));

  if (params.needKey) key.focus();
}
