// Python(Api)과 이어 주는 곳. 앱 창에서는 pywebview, 미리보기(?preview)에서는 tools/preview_server.py로 보낸다.

const preview = new URLSearchParams(location.search).has("preview");
let readyPromise = null;

function ready() {
  if (!readyPromise) {
    readyPromise = new Promise((resolve) => {
      if (preview || (window.pywebview && window.pywebview.api)) return resolve();
      window.addEventListener("pywebviewready", () => resolve(), { once: true });
    });
  }
  return readyPromise;
}

export async function call(name, ...args) {
  await ready();
  if (preview) {
    const res = await fetch(`/api/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(args),
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }
  return window.pywebview.api[name](...args);
}

// Python이 보내는 알림(예: 시작 정리 끝, 평가서 도착)
export function onEvent(handler) {
  window.addEventListener("suda", (e) => handler(e.detail || {}));
}
