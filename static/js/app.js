// 공통 스크립트: 토스트 표시, CSRF 포함 fetch, 확인 대화상자
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".toast").forEach((el) => new bootstrap.Toast(el).show());
  document.querySelectorAll("[data-confirm]").forEach((el) => {
    el.addEventListener("submit", (e) => { if (!confirm(el.dataset.confirm)) e.preventDefault(); });
  });
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((el) => new bootstrap.Tooltip(el));
  initNotifPopup();
});

// 새 사례·법령 개정 알림 팝업: 읽지 않은 알림이 있으면 띄운다.
// '나중에'를 누르면 이 브라우저 세션 동안 같은 알림으로는 다시 띄우지 않는다 (새 알림이 생기면 다시 뜸).
function initNotifPopup() {
  const el = document.getElementById("notifPopup");
  if (!el) return;
  const maxId = Number(el.dataset.maxId || 0);
  const seen = Number(sessionStorage.getItem("notifPopupSeen") || 0);
  const modal = new bootstrap.Modal(el);
  if (maxId > seen) modal.show();
  el.addEventListener("hidden.bs.modal", () => sessionStorage.setItem("notifPopupSeen", String(maxId)));
  const btn = document.getElementById("notifReadAll");
  btn.addEventListener("click", async () => {
    try {
      await apiFetch(btn.dataset.url, "POST", { ids: btn.dataset.ids.split(",").map(Number) });
      const c = document.getElementById("notifCount");
      if (c) c.remove();
      document.querySelectorAll(".notif-item.unread").forEach((x) => x.classList.remove("unread"));
      modal.hide();
      showToast("알림을 모두 확인했습니다.");
    } catch (e) { showToast(e.message, "danger"); }
  });
}

function csrfToken() {
  const m = document.querySelector('meta[name="csrf-token"]');
  return m ? m.content : "";
}

async function apiFetch(url, method = "GET", body = null) {
  const opt = { method, headers: { "X-CSRFToken": csrfToken(), "Content-Type": "application/json" } };
  if (body) opt.body = JSON.stringify(body);
  const res = await fetch(url, opt);
  let data = {};
  try { data = await res.json(); } catch (e) { /* 비어 있는 응답 */ }
  if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
  return data;
}

function showToast(msg, type = "success") {
  const area = document.getElementById("toastArea");
  const el = document.createElement("div");
  el.className = `toast align-items-center text-bg-${type} border-0`;
  el.innerHTML = `<div class="d-flex"><div class="toast-body"></div><button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
  el.querySelector(".toast-body").textContent = msg;
  area.appendChild(el);
  new bootstrap.Toast(el, { delay: 5000 }).show();
}

// 고객사 '필수·중요' 표시: 스크롤 영역에 잘리지 않도록 화면 기준으로 띄운다
(function () {
  function place(el) {
    const pop = el.querySelector(".ca-pop");
    if (!pop) return;
    const r = el.getBoundingClientRect();
    pop.style.position = "fixed";
    pop.style.display = "block";
    const w = pop.offsetWidth, h = pop.offsetHeight;
    let left = Math.min(r.left, window.innerWidth - w - 8);
    let top = r.bottom + 6;
    if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);
    pop.style.left = Math.max(8, left) + "px";
    pop.style.top = top + "px";
  }
  function hide(el) { const pop = el.querySelector(".ca-pop"); if (pop) pop.style.display = ""; }
  document.addEventListener("mouseover", (e) => { const el = e.target.closest?.(".client-alert"); if (el) place(el); });
  document.addEventListener("mouseout", (e) => { const el = e.target.closest?.(".client-alert"); if (el && !el.contains(e.relatedTarget)) hide(el); });
  document.addEventListener("focusin", (e) => { const el = e.target.closest?.(".client-alert"); if (el) place(el); });
  document.addEventListener("focusout", (e) => { const el = e.target.closest?.(".client-alert"); if (el) hide(el); });
})();
