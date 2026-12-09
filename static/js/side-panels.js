// 오른쪽 아래 떠 있는 패널: 서류·절차 / 메모
(function () {
  const esc = (s) => { const d = document.createElement("div"); d.textContent = s ?? ""; return d.innerHTML; };

  // 지금 보고 있는 직원 (직원별 생애주기 패널, 직원 상세, 체크리스트 화면)
  function currentEmployee() {
    const j = document.querySelector(".journey[data-emp]");
    if (j) return { id: j.dataset.emp, name: j.querySelector(".jname")?.childNodes[0]?.textContent.trim() || "선택한 직원" };
    const rp = document.querySelector("#relocPanel.show .offcanvas-body[data-emp]");
    if (rp) return { id: rp.dataset.emp, name: "선택한 직원" };
    const m = location.pathname.match(/\/(?:admin\/employees|lifecycle\/checklist|reloc\/person|reloc\/package|reloc\/handover)\/(\d+)/);
    if (m) return { id: m[1], name: document.querySelector(".topbar .fw-semibold")?.textContent.trim().split(" ")[0] || "이 직원" };
    return null;
  }

  // ---------- 서류·절차 ----------
  const docs = document.getElementById("docsPanel");
  if (docs) {
    let showAll = false;
    async function loadDocs() {
      const emp = showAll ? null : currentEmployee();
      const body = document.getElementById("docsBody");
      body.innerHTML = '<div class="p-4 text-center text-muted small">불러오는 중…</div>';
      try {
        const res = await fetch(docs.dataset.url + (emp ? `?emp=${emp.id}` : ""));
        body.innerHTML = await res.text();
        body.querySelector(".dp-all")?.addEventListener("click", (e) => { e.preventDefault(); showAll = true; loadDocs(); });
        bindWork(body);
      } catch (e) { body.innerHTML = '<div class="p-4 text-danger small">불러오지 못했습니다.</div>'; }
    }
    let changed = false;
    const token = document.querySelector('meta[name="csrf-token"]')?.content || "";
    async function setStatus(url, status) {
      const fd = new FormData(); fd.set("csrf_token", token); fd.set("status", status);
      const res = await fetch(url, { method: "POST", body: fd, headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) { alert("처리하지 못했습니다 (" + res.status + ")"); return; }
      changed = true;
      loadDocs();
    }
    function bindWork(body) {
      body.querySelectorAll(".wk-item").forEach((it) => {
        it.querySelector(".wk-cb")?.addEventListener("change", (e) => {
          it.classList.add("busy");
          setStatus(it.dataset.url, e.target.checked ? "done" : e.target.dataset.status);
        });
        it.querySelectorAll("button.wk-btn[data-status]").forEach((b) => b.addEventListener("click", () => {
          it.classList.add("busy"); setStatus(it.dataset.url, b.dataset.status);
        }));
      });
      body.querySelectorAll(".wk-sum").forEach((a) => a.addEventListener("click", (e) => {
        e.preventDefault(); body.querySelector(a.getAttribute("href"))?.scrollIntoView({ behavior: "smooth", block: "start" });
      }));
    }
    docs.addEventListener("show.bs.offcanvas", () => { showAll = false; changed = false; loadDocs(); });
    docs.addEventListener("hidden.bs.offcanvas", () => { if (changed && location.pathname.startsWith("/reloc")) location.reload(); });
  }

  // ---------- 메모 ----------
  const panel = document.getElementById("memoPanel");
  if (!panel) return;
  const url = panel.dataset.url;
  const list = document.getElementById("memoList");
  const text = document.getElementById("memoText");
  let filter = "";

  function render(rows) {
    if (!rows.length) { list.innerHTML = '<div class="p-4 text-center text-muted small">메모가 없습니다.</div>'; return; }
    list.innerHTML = rows.map((m) => `
      <div class="memo ${m.pinned ? "pinned" : ""} ${m.done ? "done" : ""}" data-id="${m.id}">
        <div class="memo-tools">
          <button type="button" class="btn-icon" data-act="done" title="${m.done ? "다시 열기" : "처리 완료"}"><i class="bi ${m.done ? "bi-check-square-fill text-success" : "bi-square"}"></i></button>
          <span class="small text-muted flex-grow-1">${m.employee ? `<a href="/admin/dashboard?view=people&emp=${m.employee_id}"><i class="bi bi-person"></i> ${esc(m.employee)}</a> · ` : ""}${m.updated_at}</span>
          <button type="button" class="btn-icon" data-act="pin" title="${m.pinned ? "고정 해제" : "위에 고정"}"><i class="bi ${m.pinned ? "bi-pin-angle-fill text-primary" : "bi-pin-angle"}"></i></button>
          <button type="button" class="btn-icon" data-act="del" title="삭제"><i class="bi bi-trash"></i></button>
        </div>
        <div class="memo-text" contenteditable="true" spellcheck="false">${esc(m.content)}</div>
      </div>`).join("");
  }

  async function load() {
    const emp = currentEmployee();
    const q = new URLSearchParams();
    if (filter) q.set("filter", filter);
    if (emp) q.set("emp", emp.id);
    try { render(await apiFetch(`${url}?${q}`)); } catch (e) { showToast(e.message, "danger"); }
  }

  panel.addEventListener("show.bs.offcanvas", () => {
    const emp = currentEmployee();
    document.getElementById("memoLinkWrap").classList.toggle("d-none", !emp);
    document.getElementById("memoFilterEmp").classList.toggle("d-none", !emp);
    if (emp) document.getElementById("memoLinkName").textContent = emp.name;
    if (!emp && filter === "emp") filter = "";
    document.querySelectorAll("#memoFilter a").forEach((a) => a.classList.toggle("on", a.dataset.f === filter));
    load();
    setTimeout(() => text.focus(), 300);
  });

  document.getElementById("memoFilter").addEventListener("click", (e) => {
    const a = e.target.closest("a");
    if (!a) return;
    e.preventDefault();
    filter = a.dataset.f;
    document.querySelectorAll("#memoFilter a").forEach((x) => x.classList.toggle("on", x === a));
    load();
  });

  async function save() {
    const content = text.value.trim();
    if (!content) return;
    const emp = currentEmployee();
    const link = document.getElementById("memoLink").checked;
    try {
      await apiFetch(url, "POST", { content, employee_id: emp && link ? Number(emp.id) : null });
      text.value = "";
      load();
    } catch (e) { showToast(e.message, "danger"); }
  }
  document.getElementById("memoForm").addEventListener("submit", (e) => { e.preventDefault(); save(); });
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); save(); } });

  list.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const card = btn.closest(".memo");
    const id = card.dataset.id;
    try {
      if (btn.dataset.act === "del") {
        if (!confirm("메모를 삭제할까요?")) return;
        await apiFetch(`${url}/${id}`, "DELETE");
      } else if (btn.dataset.act === "pin") {
        await apiFetch(`${url}/${id}`, "PATCH", { pinned: !card.classList.contains("pinned") });
      } else if (btn.dataset.act === "done") {
        await apiFetch(`${url}/${id}`, "PATCH", { done: !card.classList.contains("done") });
      }
      load();
    } catch (err) { showToast(err.message, "danger"); }
  });

  // 메모 본문은 바로 고치고, 칸을 벗어나면 자동 저장
  list.addEventListener("focusout", async (e) => {
    const el = e.target.closest(".memo-text");
    if (!el) return;
    const id = el.closest(".memo").dataset.id;
    const content = el.innerText.trim();
    if (!content) { load(); return; }
    try { await apiFetch(`${url}/${id}`, "PATCH", { content }); } catch (err) { showToast(err.message, "danger"); }
  });
})();
