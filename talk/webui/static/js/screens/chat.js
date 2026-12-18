// 대화 화면. 대화 자체(세션)는 Python이 들고 있고, 여기는 보여 주기와 입력만 맡는다.
// 다른 메뉴로 갔다 와도 대화와 타이머는 계속된다.
// 대화가 없을 때(시안 3-1): 모드 고르기 창이 열려 있고, 고르면 AI가 먼저, 바로 입력하면 일상 대화로 내가 먼저 시작한다.
import { call } from "../bridge.js";
import { fill, h, icon, toast } from "../dom.js";
import { refreshMarks, renderMessage, setTerms, typingBubble } from "../messages.js";
import { attachMiniDict } from "../minidict.js";

const ERROR_MS = 5000;
const HINT = "단어에 마우스를 올리면 뜻이 보여요 · 점선 = 단어장에 있는 표현";

const st = {
  chat: null,          // {mode, mode_label, topic, messages}
  sending: false,
  starting: false,
  opening: false,
  openError: null,
  pendingText: null,   // 보냈지만 아직 답이 안 온 내 문장
  pendingVoice: false,
  ending: false,
  goal: null,         // {done, goal} 첫 tick 뒤에 채워진다
  micReady: false,
  recording: false,
  transcribing: false,
  speech: false,
  hasMic: false,
  toastSeconds: 8,
};
let timer = null;
let ui = null;           // 화면이 떠 있을 때만 DOM 참조
let onActiveChange = () => {};
let goTo = () => {};

export function initChat({ speech, hasMic, onActive, go }) {
  st.speech = speech;
  st.hasMic = hasMic;
  onActiveChange = onActive;
  goTo = go;
}

export function chatActive() {
  return st.chat !== null;
}

export async function resumeIfActive() {
  const r = await call("chat_state");
  if (r.chat) {
    st.chat = r.chat;
    startTimer();
    onActiveChange(true);
  }
}

/**
 * 대화 시작. firstText가 있으면 AI 첫 마디 없이 그 문장을 바로 보낸다.
 * practice: 단어장·사전에서 고른 연습 표현 (대화에 녹여 준다)
 */
export async function startChat(mode, { firstText = null, viaVoice = false, practice = null } = {}) {
  if (st.chat) {
    if (practice) toast("진행 중인 대화가 있어요. 대화를 끝낸 뒤 다시 눌러 주세요");
    return goTo("chat");
  }
  if (st.starting) return;
  st.starting = true;
  drawControls();
  let r;
  try {
    r = await call("start_chat", mode, practice);
  } finally {
    st.starting = false;
    drawControls();
  }
  if (r.need_key) {
    toast(r.error || "Gemini API 키를 먼저 넣어 주세요", { error: true });
    return goTo("settings", { needKey: true });
  }
  st.chat = r.chat;
  st.openError = null;
  startTimer();
  onActiveChange(true);
  goTo("chat");
  if (firstText) send(firstText, viaVoice);
  else if (!st.chat.messages.length) openConversation();
}

async function openConversation() {
  st.opening = true;
  st.openError = null;
  drawPending();
  drawControls();
  const chat = st.chat;
  const r = await call("opening");
  if (chat !== st.chat || r.gone) return;
  st.opening = false;
  if (r.message) {
    st.chat.messages.push(r.message);
    appendMessage(r.message);
  } else {
    st.openError = r.error || "AI에 연결하지 못했어요.";
  }
  drawPending();
  drawControls();
}

// ----- 시간 -----
async function tick(seconds) {
  try {
    const r = await call("tick", seconds, !document.hidden);
    st.goal = { done: r.done, goal: r.goal };
    st.micReady = r.mic_ready;
    drawTime();
    drawMic();
  } catch (e) {
    console.error(e);  // 한 번 실패해도 타이머는 계속 돈다
  }
}

function startTimer() {
  if (timer) return;
  tick(0);  // 목표 시간을 바로 보여 준다 (시간은 세지 않음)
  timer = setInterval(() => tick(1), 1000);
}

function stopTimer() {
  clearInterval(timer);
  timer = null;
}

// ----- 단어장 -----
async function loadTerms() {
  try {
    const r = await call("vocab_terms");
    setTerms(r.terms);
    st.toastSeconds = r.toast_seconds || st.toastSeconds;
    if (ui && ui.scroll) refreshMarks(ui.scroll);
  } catch (e) {
    console.error(e);
  }
}

function savedToast(saved) {
  toast(`교정 ${saved.length}개를 단어장에 자동 저장했어요 · `, {
    ok: true, strong: saved.map((s) => s.text).join(", "), ms: st.toastSeconds * 1000,
    actions: [
      { label: "되돌리기", run: async () => {
        await call("vocab_undo", saved);
        toast("저장을 되돌렸어요");
        loadTerms();
      } },
      { label: "단어장 보기", accent: true, run: () => goTo("vocab") },
    ],
  });
}

async function saveSentence(text, correction) {
  const r = await call("vocab_add", text, "", "better_phrase", { corrected: correction.native, sentence: text });
  if (r.error) {
    showError(r.error);
    return false;
  }
  toast(r.created ? "단어장에 저장했어요" : "이미 단어장에 있는 문장이에요", { ok: true });
  loadTerms();
  return true;
}

// ----- 보내기 -----
async function send(text = null, viaVoice = false) {
  if (text === null) {
    if (!ui) return;
    text = ui.input.value.trim();
    if (!text || st.sending || st.opening || st.starting) return;
    ui.input.value = "";
    autoGrow();
  }
  if (!text) return;
  if (!st.chat) return startChat(ui ? ui.mode : "daily", { firstText: text, viaVoice });   // 모드를 안 고르고 입력하면 바로 시작
  if (st.sending || st.opening) return;
  st.sending = true;
  st.pendingText = text;
  st.pendingVoice = viaVoice;
  drawPending();
  drawControls();
  const chat = st.chat;
  const r = await call("send", text, viaVoice);
  st.sending = false;
  st.pendingText = null;
  if (chat !== st.chat || r.gone) return;
  drawPending();
  drawControls();
  if (r.messages) {
    st.chat.messages.push(...r.messages);
    r.messages.forEach(appendMessage);
    if (r.saved && r.saved.length) {
      savedToast(r.saved);
      loadTerms();
    }
    for (const u of r.used || []) {
      if (u.promoted) toast(`'${u.text}' 표현을 대화에서 썼어요 · 단어장 단계가 올랐어요`, { ok: true });
    }
  } else {
    // 보낸 문장(음성이면 알아들은 문장)을 입력창에 돌려준다. 그새 쓴 글은 지우지 않는다
    if (ui) {
      ui.input.value = `${text} ${ui.input.value.trim()}`.trim();
      autoGrow();
    }
    showError(r.error);
  }
}

/** 대화를 끝낸다. next가 있으면 리포트 화면 대신 그걸 한다 (모드 바꾸기). */
async function endChat(next = null) {
  if (!st.chat || st.sending || st.ending) return;
  st.ending = true;
  stopTimer();
  drawControls();
  if (ui) {
    ui.alert.className = "chat-alert info";
    ui.alert.textContent = "오늘 대화를 정리하고 있어요…";
  }
  let r = { go: "home" };
  try {
    r = await call("end_chat");
  } finally {
    st.chat = null;
    st.ending = false;
    st.opening = false;
    st.openError = null;
    onActiveChange(false);
  }
  if (next) {
    if (r.go === "daily") toast("지난 대화는 일일 리포트에 저장했어요", { ok: true });
    return next();
  }
  goTo(r.go);
}

// 대화 중 모드 바꾸기: 지금 대화를 끝내고(리포트 저장) 새 모드로 시작한다
function switchMode(mode) {
  if (!st.chat || mode === st.chat.mode) return;
  endChat(() => startChat(mode));
}

function showError(text) {
  if (!ui) return toast(text, { error: true });
  ui.alert.className = "chat-alert";
  ui.alert.textContent = text;
  clearTimeout(ui.alertJob);
  ui.alertJob = setTimeout(() => { if (ui) ui.alert.textContent = ""; }, ERROR_MS);
}

// ----- 음성 -----
async function speak(text) {
  const r = await call("speak", text);
  if (r.error) showError(r.error);
}

async function micDown(e) {
  e.preventDefault();
  if (st.sending || st.opening || !st.micReady || st.recording || st.transcribing) return;
  const r = await call("mic_start");
  if (r.error) return showError(r.error);
  st.recording = true;
  drawMic();
}

async function micUp() {
  if (!st.recording) return;
  st.recording = false;
  st.transcribing = true;
  drawMic();
  const r = await call("mic_stop");
  st.transcribing = false;
  drawMic();
  if (r.error) return showError(r.error);
  if (r.text) send(r.text, true);
}

// ----- 그리기 -----
function appendMessage(msg) {
  if (!ui || !ui.list) return;
  ui.list.append(renderMessage(msg, { onSpeak: st.speech ? speak : null, onSave: saveSentence,
    saved: Boolean(msg.autosaved) }));
  scrollBottom();
}

function drawPending() {
  if (!ui || !ui.pending) return;
  fill(ui.pending);
  if (st.pendingText !== null) {
    ui.pending.append(renderMessage({ role: "user", text: st.pendingText, via_voice: st.pendingVoice }, { pending: true }));
  }
  if (st.opening || st.sending) ui.pending.append(typingBubble());
  if (st.openError) {
    ui.pending.append(h("div", { class: "open-error", role: "alert" }, h("span", { text: st.openError }),
      h("button", { class: "btn pill", text: "다시 시도", onclick: openConversation })));
  }
  scrollBottom();
}

function drawTime() {
  if (!ui || !st.goal) return;
  const { done, goal } = st.goal;
  const finished = goal > 0 && done >= goal;
  ui.time.textContent = finished ? `오늘 목표 완료 ${done} / ${goal}분` : `오늘 ${done} / ${goal}분`;
  ui.time.classList.toggle("goal-done", finished);
}

function drawMic() {
  if (!ui || !ui.mic) return;
  const b = ui.mic;
  b.classList.toggle("recording", st.recording);
  b.classList.toggle("waiting", !st.micReady);
  b.disabled = !st.micReady || st.transcribing || st.sending || st.opening || st.starting;
  fill(b, st.micReady ? (st.transcribing ? "…" : icon("mic")) : "음성 준비 중…");
  b.setAttribute("aria-label", st.recording ? "녹음 중, 떼면 보내기" : "누르고 말하기");
}

function drawControls() {
  if (!ui) return;
  ui.sendBtn.disabled = st.sending || st.ending || st.starting;
  if (ui.endBtn) ui.endBtn.disabled = st.ending;
  drawMic();
}

function scrollBottom() {
  if (!ui || !ui.scroll) return;
  requestAnimationFrame(() => { if (ui && ui.scroll) ui.scroll.scrollTop = ui.scroll.scrollHeight; });
}

function autoGrow() {
  const t = ui.input;
  t.style.height = "auto";
  t.style.height = `${Math.min(160, t.scrollHeight)}px`;
}

// 모드 고르기 창 (시안 3-1). 고르면 바로 대화를 시작한다.
function modePopover(data, onClose, { current = data.default, onPick = startChat, note = null } = {}) {
  const row = (m) => h("button", { class: "mode-row" + (m.id === current ? " current" : ""), role: "menuitem",
    "aria-current": m.id === current ? "true" : null, onclick: () => { onClose(); onPick(m.id); } },
  h("span", { class: "mode-row-text" }, h("span", { class: "mode-row-name", text: m.label }),
    h("span", { class: "mode-row-desc", text: m.topic ? `${m.desc} · 오늘: ${m.topic}` : m.desc })),
  m.recommended ? h("span", { class: "badge persona", text: "오늘의 추천" })
    : m.default ? h("span", { class: "badge persona", text: "기본" }) : null);
  const custom = data.custom.length
    ? data.custom.map(row)
    : h("p", { class: "mode-empty", text: "나만의 대화 상대를 만들어 연습해 보세요" });
  return h("div", { class: "mode-pop", role: "menu", "aria-label": "대화 모드" },
    note ? h("p", { class: "mode-note", text: note }) : null,
    h("div", { class: "mode-sec", text: "기본 모드" }),
    data.modes.map(row),
    h("div", { class: "mode-divider" }),
    h("div", { class: "mode-sec persona", text: "내 커스텀" }),
    custom,
    h("button", { class: "mode-new", text: "+ 새 커스텀 만들기",
      onclick: () => toast("커스텀 대화 상대 만들기는 다음 업데이트에서 열려요") }));
}

function composer(modeLabel, { picker = false, onToggle = null } = {}) {
  const input = h("textarea", { rows: 1, placeholder: "영어로 입력하세요",
    "aria-label": "보낼 문장 (Enter 보내기 · Shift+Enter 줄바꿈)" });
  input.addEventListener("input", autoGrow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });
  const modeBtn = h("button", { class: "mode-btn", "aria-haspopup": "menu", "aria-expanded": String(picker),
    onclick: onToggle }, `${modeLabel} ▲`);
  const sendBtn = h("button", { class: "btn primary send-btn", text: "보내기", onclick: () => send() });
  let mic = null;
  if (st.speech && st.hasMic) {
    mic = h("button", { class: "btn icon mic-btn" });
    mic.addEventListener("pointerdown", micDown);
    mic.addEventListener("pointerup", micUp);
    mic.addEventListener("pointerleave", micUp);
  }
  return { el: h("div", { class: "composer" }, modeBtn, input, mic, sendBtn), input, sendBtn, mic, modeBtn };
}

function renderPicker(root, voice = false) {
  const time = h("span", { class: "chat-time" });
  const alert = h("div", { class: "chat-alert", role: "alert" });
  const popHost = h("div", { class: "mode-pop-host" });
  let open = true;
  const comp = composer("일상 대화", { picker: true, onToggle: () => setOpen(!open) });
  function setOpen(v) {
    open = v;
    popHost.hidden = !v;
    comp.modeBtn.setAttribute("aria-expanded", String(v));
  }
  const onKey = (e) => { if (e.key === "Escape" && open) setOpen(false); };
  document.addEventListener("keydown", onKey);

  root.append(h("div", { class: "screen fill" },
    h("div", { class: "chat-head" }, h("h1", { class: "title", text: "대화" }), h("span", { class: "spacer" }), time),
    h("div", { class: "chat-intro" },
      h("h2", { text: "어떤 모드로 이야기할까요?" }),
      h("p", {}, "모드를 고르면 AI가 먼저 말을 걸어요. 고르지 않고 입력하면 ", h("b", { text: "일상 대화" }), "로 시작해요")),
    alert, popHost, comp.el));

  const mine = { input: comp.input, sendBtn: comp.sendBtn, mic: comp.mic, time, alert, alertJob: null, mode: "daily" };
  ui = mine;
  call("modes").then((data) => {
    if (ui !== mine) return;
    st.goal = data.goal;
    mine.mode = data.default;
    drawTime();
    fill(popHost, modePopover(data, () => setOpen(false)));
  });
  drawControls();
  if (voice && comp.mic) {   // 홈의 '음성으로 대화하기': 마이크 버튼으로 안내
    comp.mic.focus();
    alert.className = "chat-alert info";
    alert.textContent = "마이크 버튼을 누른 채로 말하면 대화가 시작돼요";
  } else {
    if (voice) {
      alert.className = "chat-alert info";
      alert.textContent = "마이크를 찾지 못했어요. 글로 먼저 시작해 보세요";
    }
    comp.input.focus();
  }
  return () => {
    document.removeEventListener("keydown", onKey);
    clearTimeout(mine.alertJob);
    if (ui === mine) ui = null;
  };
}

export function render(root, ctx = {}) {
  document.body.classList.add("in-chat");
  if (!st.chat) {
    const done = renderPicker(root, Boolean(ctx.params && ctx.params.voice));
    return () => { done(); document.body.classList.remove("in-chat"); };
  }

  const endBtn = h("button", { class: "link-btn", text: "대화 끝내고 리포트 보기", onclick: () => endChat() });
  const list = h("div", { class: "msg-list" });
  const pending = h("div", { class: "msg-list" });
  const scroll = h("div", { class: "chat-scroll" }, list, pending);
  const time = h("span", { class: "chat-time" });
  const alert = h("div", { class: "chat-alert", role: "alert" });
  // 모드 버튼: 고르기 창을 입력창 위에 띄운다
  const popHost = h("div", { class: "mode-pop-float", hidden: true });
  let popOpen = false;
  const comp = composer(st.chat.mode_label, { onToggle: () => setPop(!popOpen) });
  function setPop(v) {
    if (v && (st.sending || st.ending)) return;
    popOpen = v;
    popHost.hidden = !v;
    comp.modeBtn.setAttribute("aria-expanded", String(v));
    if (!v) return;
    fill(popHost, h("div", { class: "mode-pop" }, h("div", { class: "md-loading" }, h("span", { class: "spinner" }))));
    call("modes").then((data) => {
      if (!popOpen) return;
      fill(popHost, modePopover(data, () => setPop(false), { current: st.chat && st.chat.mode, onPick: switchMode,
        note: "다른 모드를 고르면 지금 대화를 끝내고(리포트에 저장) 새 모드로 시작해요" }));
    });
  }
  const onPopKey = (e) => { if (e.key === "Escape" && popOpen) setPop(false); };
  const onPopDown = (e) => { if (popOpen && !popHost.contains(e.target) && !comp.modeBtn.contains(e.target)) setPop(false); };
  document.addEventListener("keydown", onPopKey);
  document.addEventListener("pointerdown", onPopDown);

  root.append(h("div", { class: "screen fill" },
    h("div", { class: "chat-head" },
      h("h1", { class: "title", text: "대화" }),
      h("span", { class: "badge brand", text: st.chat.mode_label }),
      st.chat.topic ? h("span", { class: "chat-topic", text: st.chat.topic }) : null,
      h("span", { class: "chat-hint", text: HINT }),
      h("span", { class: "spacer" }), time, endBtn),
    alert, scroll, h("div", { class: "composer-wrap" }, popHost, comp.el)));

  const mine = { input: comp.input, sendBtn: comp.sendBtn, endBtn, mic: comp.mic, list, pending, scroll, time, alert,
    alertJob: null };
  ui = mine;
  st.chat.messages.forEach((m) => appendMessage(m));
  const detach = attachMiniDict(scroll, { onSpeak: st.speech ? speak : null, onSaved: loadTerms, go: goTo });
  loadTerms();
  drawPending();
  drawTime();
  drawControls();
  comp.input.focus();
  return () => {
    document.removeEventListener("keydown", onPopKey);
    document.removeEventListener("pointerdown", onPopDown);
    detach();
    clearTimeout(mine.alertJob);
    if (ui === mine) ui = null;
    document.body.classList.remove("in-chat");
  };
}
