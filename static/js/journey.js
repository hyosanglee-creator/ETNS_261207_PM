// 대시보드·생애주기: 직원 선택, 단계 전환 보기, 체크리스트 완료 처리, 간트, 관련 변경 보기
function initJourney(cfg) {
  const box = document.getElementById("journey");
  const inbox = document.getElementById("inbox");
  let gantt = null;

  function changesModal() {
    let el = document.getElementById("changesModal");
    if (!el) {
      el = document.createElement("div");
      el.className = "modal fade";
      el.id = "changesModal";
      el.tabIndex = -1;
      el.innerHTML = `<div class="modal-dialog modal-dialog-centered modal-dialog-scrollable"><div class="modal-content">
        <div class="modal-header"><div><h5 class="modal-title mb-0"><i class="bi bi-bell-fill text-warning"></i> 관련 법령·사례 변경</h5><div class="small text-muted cm-sub"></div></div>
        <button type="button" class="btn-close" data-bs-dismiss="modal"></button></div>
        <div class="modal-body p-0 cm-body"></div>
        <div class="modal-footer small text-muted justify-content-start">최근 6개월 동안 개정된 법령과 새로 등록·수정된 사례 중 이 업무와 같은 키워드를 가진 항목입니다.</div>
      </div></div>`;
      document.body.appendChild(el);
    }
    return el;
  }

  function openChanges(matches, title, scope) {
    const src = (scope || box || document).querySelector(".changes-data");
    const data = JSON.parse(src?.textContent || "{}");
    const el = changesModal();
    el.querySelector(".cm-sub").textContent = title || "";
    const esc = (s) => { const d = document.createElement("div"); d.textContent = s ?? ""; return d.innerHTML; };
    el.querySelector(".cm-body").innerHTML = (matches || []).map((m) => {
      const c = data[m.key];
      if (!c) return "";
      const icon = c.type === "law" ? '<span class="notif-icon ni-law"><i class="bi bi-bank"></i></span>' : '<span class="notif-icon ni-case"><i class="bi bi-journal-text"></i></span>';
      return `<a class="notif-item ${c.new ? "unread" : ""}" href="${c.url}">${icon}
        <div class="flex-grow-1 min-w-0">
          <div class="small"><span class="badge ${c.type === "law" ? "text-bg-warning" : "text-bg-success"}">${esc(c.label)}</span> <span class="text-muted">${c.date}</span>
            <span class="doc-chip chip-on ms-1">#${esc(m.hit)}</span></div>
          <div class="fw-semibold small mt-1">${esc(c.title)}</div>
          <div class="small text-muted text-truncate-2">${esc(c.summary)}</div>
        </div><i class="bi bi-chevron-right text-muted"></i></a>`;
    }).join("") || '<div class="p-4 text-center text-muted">관련 변경이 없습니다.</div>';
    bootstrap.Modal.getOrCreateInstance(el).show();
  }

  // 완료 처리 + 되돌리기 토스트
  function undoToast(msg, onUndo) {
    const area = document.getElementById("toastArea");
    const el = document.createElement("div");
    el.className = "toast align-items-center text-bg-dark border-0";
    el.innerHTML = `<div class="d-flex align-items-center"><div class="toast-body"></div><button type="button" class="btn btn-sm btn-link text-warning fw-bold me-2">되돌리기</button></div>`;
    el.querySelector(".toast-body").textContent = msg;
    el.querySelector("button").onclick = () => { onUndo(); bootstrap.Toast.getOrCreateInstance(el).hide(); };
    area.appendChild(el);
    new bootstrap.Toast(el, { delay: 6000 }).show();
  }

  function setupInbox() {
    if (!inbox) return;
    inbox.querySelectorAll(".change-pill").forEach((b) => b.addEventListener("click", () => openChanges(JSON.parse(b.dataset.changes), b.dataset.title, inbox)));
    inbox.querySelectorAll(".todo-check").forEach((b) => b.addEventListener("click", async () => {
      const row = b.closest(".irow");
      b.disabled = true;
      try {
        const r = await apiFetch(cfg.statusUrl(b.dataset.item), "PATCH", { status: "done" });
        row.classList.add("leaving");
        b.innerHTML = '<i class="bi bi-check-circle-fill"></i>';
        setTimeout(() => {
          row.style.display = "none";
          const head = row.previousElementSibling && findHead(row);
          if (head) { const c = head.querySelector(".cnt"); c.textContent = Math.max(0, Number(c.textContent) - 1); }
        }, 350);
        undoToast(`완료: ${row.querySelector(".irow-title").textContent.trim()}`, async () => {
          await apiFetch(cfg.statusUrl(b.dataset.item), "PATCH", { status: "pending" });
          window.location.reload();
        });
        if (r.stage_complete && r.next_stage) showToast(`이 직원의 현재 단계 업무가 모두 끝났습니다. '${r.next_stage}' 단계로 전환할 수 있습니다.`, "info");
      } catch (e) { showToast(e.message, "danger"); b.disabled = false; }
    }));
  }

  function findHead(row) {
    let el = row.previousElementSibling;
    while (el && !el.classList.contains("inbox-head")) el = el.previousElementSibling;
    return el;
  }

  function setupPanel() {
    if (!box) return;
    const panel = box.querySelector(".journey");
    if (!panel) return;
    syncPerson(panel);
    const tasks = JSON.parse(panel.querySelector(".gantt-data")?.textContent || "[]");
    const changes = JSON.parse(panel.querySelector(".changes-data")?.textContent || "{}");
    if (gantt) gantt.destroy();
    gantt = new MiniGantt(panel.querySelector("#miniGantt"), tasks, { changes, onChangeClick: (m, t) => openChanges(m, t, panel) });
    const tabBtn = panel.querySelector("#ganttTabBtn");
    tabBtn?.addEventListener("shown.bs.tab", () => { gantt.render(); localStorage.setItem("journeyTab", "gantt"); });
    panel.querySelector('[data-bs-target="#tabTable"]')?.addEventListener("shown.bs.tab", () => localStorage.setItem("journeyTab", "table"));
    if (localStorage.getItem("journeyTab") === "gantt" && tabBtn) bootstrap.Tab.getOrCreateInstance(tabBtn).show();

    panel.querySelectorAll(".sb").forEach((b) => b.addEventListener("click", () => load(panel.dataset.emp, b.dataset.stage)));
    panel.querySelectorAll(".change-pill").forEach((b) => b.addEventListener("click", () => openChanges(JSON.parse(b.dataset.changes), b.dataset.title, panel)));
    panel.querySelectorAll(".todo-check").forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      try {
        const r = await apiFetch(cfg.statusUrl(b.dataset.item), "PATCH", { status: b.dataset.status });
        showToast(b.dataset.status === "done" ? "완료로 표시했습니다." : "완료를 취소했습니다.");
        if (r.stage_complete && r.next_stage) showToast(`현재 단계 업무를 모두 마쳤습니다. '${r.next_stage}' 단계로 전환할 수 있습니다.`, "info");
        await load(panel.dataset.emp, panel.dataset.stage, true);
      } catch (e) { showToast(e.message, "danger"); b.disabled = false; }
    }));
    panel.querySelectorAll("form[data-confirm]").forEach((f) => f.addEventListener("submit", (e) => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
  }

  async function load(empId, stageId, keepScroll) {
    const y = window.scrollY;
    const res = await fetch(cfg.panelUrl(empId, stageId), { headers: { "X-Requested-With": "fetch" } });
    if (!res.ok) { showToast("직원 정보를 불러오지 못했습니다.", "danger"); return; }
    box.innerHTML = await res.text();
    setupPanel();
    if (keepScroll) window.scrollTo(0, y);
    const url = new URL(window.location);
    url.searchParams.set("emp", empId);
    url.searchParams.set("scope", cfg.scope);
    url.searchParams.set("view", "people");
    if (stageId) url.searchParams.set("stage", stageId); else url.searchParams.delete("stage");
    history.replaceState(null, "", url);
  }

  // 왼쪽 목록의 긴급 배지·진행률을 패널 값으로 맞춘다
  function syncPerson(panel) {
    const a = document.querySelector(`#peopleList .person[data-emp="${panel.dataset.emp}"]`);
    if (!a) return;
    const bar = a.querySelector(".mini-progress span");
    if (bar) bar.style.width = `${panel.dataset.pct}%`;
    let badge = a.querySelector(".pr-urgent");
    const n = Number(panel.dataset.urgent || 0);
    if (!n && badge) badge.remove();
    if (n) {
      if (!badge) { badge = document.createElement("span"); badge.className = "badge pr-urgent ms-auto"; a.querySelector(".d-flex").appendChild(badge); }
      badge.innerHTML = `<i class="bi bi-lightning-charge-fill"></i>${n}`;
    }
  }

  document.querySelectorAll("#peopleList .person").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    document.querySelectorAll("#peopleList .person").forEach((x) => x.classList.remove("active"));
    a.classList.add("active");
    load(a.dataset.emp);
    if (window.innerWidth < 992) box.scrollIntoView({ behavior: "smooth" });
  }));

  const search = document.getElementById("peopleSearch");
  search?.addEventListener("input", () => {
    const q = search.value.trim().toLowerCase();
    document.querySelectorAll("#peopleList .person").forEach((a) => {
      a.classList.toggle("d-none", q && !a.dataset.search.toLowerCase().includes(q));
    });
  });

  setupPanel();
  setupInbox();
}
