// 앱 틀: 사이드바 메뉴와 화면 전환(#/이름).
import { call, onEvent } from "./bridge.js";
import { fill, h, toast } from "./dom.js";
import { applyTheme } from "./theme.js";
import * as home from "./screens/home.js";
import * as chat from "./screens/chat.js";
import * as daily from "./screens/daily.js";
import * as weekly from "./screens/weekly.js";
import * as history from "./screens/history.js";
import * as settings from "./screens/settings.js";
import * as welcome from "./screens/welcome.js";
import * as opening from "./screens/opening.js";
import * as profile from "./screens/profile.js";
import * as vocab from "./screens/vocab.js";
import * as quiz from "./screens/quiz.js";
import * as dict from "./screens/dict.js";
import * as rank from "./screens/rank.js";
import * as promo from "./screens/promo.js";
import * as persona from "./screens/persona.js";

const NAV = [
  ["home", "홈"], ["chat", "대화"], ["daily", "일일 리포트"], ["weekly", "주간 리포트"],
  ["vocab", "단어장"], ["dict", "사전"], ["history", "기록"], ["settings", "설정"],
];

const SCREENS = {
  home, chat, daily, weekly, history, settings, welcome, opening, profile, vocab, quiz, dict, rank, persona,
  promo: promo.prep, promo_result: promo.result,
};

// 프로필이 없으면(첫 실행) 홈·대화 대신 환영 화면을 보여 준다
const NEEDS_PROFILE = ["home", "chat"];
// 사이드바 없이 가운데에 보여 주는 화면
const isBare = (name, p) => name === "welcome" || name === "opening" || (name === "profile" && Boolean(p.onboarding));
// 사이드바에서 어떤 메뉴를 켤지 (메뉴에 없는 화면)
const NAV_OF = { profile: "settings", welcome: "home", opening: "home", quiz: "vocab", rank: "home", promo: "home", promo_result: "home", persona: "chat" };

const main = document.getElementById("main");
const shell = document.querySelector(".shell");
const nav = document.getElementById("nav");
let boot = { speech: false, has_mic: false, needs_onboarding: false };
let cleanup = null;
let params = {};
let badges = { vocab: 0 };   // 사이드바 알림 배지 (단어장 = 오늘 복습할 표현 수)
let shownBadge = 0;

function go(name, p = {}) {
  params = p;
  const target = `#/${name}`;
  if (location.hash === target) route();
  else location.hash = target;
}

function current() {
  const name = location.hash.replace(/^#\//, "").split("?")[0];
  const known = SCREENS[name] ? name : "home";
  return boot.needs_onboarding && NEEDS_PROFILE.includes(known) ? "welcome" : known;
}

function hashParams() {
  const q = location.hash.split("?")[1] || "";
  return Object.fromEntries(new URLSearchParams(q));
}

function drawNav() {
  const name = NAV_OF[current()] || current();
  const pop = badges.vocab !== shownBadge;   // 숫자가 바뀔 때만 톡 튄다
  shownBadge = badges.vocab;
  fill(nav, ...NAV.map(([id, label]) => h("a", { href: `#/${id}`, "aria-current": id === name ? "page" : null },
    label, id === "chat" && chat.chatActive() ? h("span", { class: "nav-dot", title: "대화 중", "aria-label": "대화 중" }) : null,
    id === "vocab" && badges.vocab > 0 ? h("span", { class: "nav-badge" + (pop ? " pop" : ""), text: String(badges.vocab),
      title: `오늘 복습할 표현 ${badges.vocab}개`, "aria-label": `오늘 복습할 표현 ${badges.vocab}개` }) : null)));
}

async function refreshBadges() {
  try {
    const b = await call("nav_badges");
    if (b.vocab !== badges.vocab) {
      badges = b;
      drawNav();
    }
  } catch (e) {
    console.error(e);
  }
}

function route() {
  if (cleanup) cleanup();
  cleanup = null;
  const name = current();
  const p = { ...hashParams(), ...params };
  params = {};
  shell.classList.toggle("bare", isBare(name, p));
  drawNav();
  fill(main);
  main.scrollTop = 0;
  const ctx = { params: p, speech: boot.speech, hasMic: boot.has_mic, go, refreshNav: drawNav,
    setOnboarded: () => { boot.needs_onboarding = false; } };
  cleanup = SCREENS[name].render(main, ctx) || null;
  refreshBadges();   // 퀴즈·단어장 추가 뒤 화면을 옮기면 숫자가 따라 바뀐다
}

async function start() {
  boot = await call("boot");
  const q = new URLSearchParams(location.search);
  applyTheme(q.has("preview") && q.get("theme") ? q.get("theme") : boot.theme);  // 미리보기 스크린샷용
  requestAnimationFrame(() => requestAnimationFrame(() => document.documentElement.classList.remove("booting")));
  chat.initChat({ speech: boot.speech, hasMic: boot.has_mic, onActive: drawNav, go });
  await chat.resumeIfActive();
  // 앱을 켤 때(바탕화면 아이콘 등)는 늘 오프닝 화면부터. 새로 고침·미리보기 스크린샷은 그대로
  if (boot.opening && !q.has("preview")) window.history.replaceState(null, "", "#/opening");
  window.addEventListener("hashchange", route);
  route();
  onEvent((e) => {
    if (e.type === "startup_done" && ["home", "daily"].includes(current())) route();
    if (e.type === "startup_done" && e.weekly && current() !== "home") {
      toast("지난주 평가서가 도착했어요", { actions: [{ label: "보기", run: () => go("weekly") }] });
    }
    if (e.type === "rank" && e.message) {   // 퀘스트 보상·단 하락
      toast(e.message, { ok: e.kind !== "decay", ms: 7000,
        actions: current() === "home" ? [] : [{ label: "홈에서 보기", run: () => go("home") }] });
      if (current() === "home") route();
    }
  });
}

// 화면이 부른 Python 쪽에서 예상 못 한 오류가 나면: 알려 주고, 불러오는 중에 멈춘 화면은 다시 시도할 수 있게
window.addEventListener("unhandledrejection", (e) => {
  console.error(e.reason);
  toast("잠깐 문제가 생겼어요. 다시 해 볼까요?", { error: true, actions: [{ label: "다시 시도", run: route }] });
  const stuck = main.querySelector(".spinner");
  if (stuck && !main.querySelector(".msg-list")) {
    fill(main, h("div", { class: "screen" }, h("div", { class: "empty" },
      h("div", { class: "empty-title", text: "화면을 불러오지 못했어요" }),
      h("div", { text: "잠시 뒤 다시 시도해 주세요. 계속되면 앱을 다시 켜 주세요." }),
      h("button", { class: "btn brand pill", text: "다시 시도", onclick: route }))));
  }
});

start().catch((e) => {
  console.error(e);
  document.documentElement.classList.remove("booting");
  fill(main, h("div", { class: "empty" }, h("div", { class: "empty-title", text: "앱을 여는 중에 문제가 생겼어요" }),
    h("div", { text: "앱을 다시 켜 주세요." })));
});
