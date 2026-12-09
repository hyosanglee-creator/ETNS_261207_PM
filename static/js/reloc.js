// ① 기한 대시보드: 줄을 누르면 오른쪽 패널을 불러오고, 패널 안의 버튼은 화면 이동 없이 처리한다.
(function () {
  const el = document.getElementById("relocPanel");
  if (!el) return;
  const body = document.getElementById("relocPanelBody");
  const oc = bootstrap.Offcanvas.getOrCreateInstance(el);
  const base = el.dataset.url.replace(/0$/, "");
  let current = null, dirty = false;

  async function open(id) {
    current = id;
    document.querySelectorAll(".brow.sel").forEach((r) => r.classList.remove("sel"));
    document.querySelector(`.brow[data-open-emp="${id}"]`)?.classList.add("sel");
    body.innerHTML = '<div class="p-4 text-center text-muted small">불러오는 중…</div>';
    oc.show();
    const res = await fetch(base + id, { headers: { "X-Requested-With": "fetch" } });
    body.innerHTML = res.ok ? await res.text() : '<div class="p-4 text-danger">불러오지 못했습니다.</div>';
    const u = new URL(location.href); u.searchParams.set("emp", id); history.replaceState(null, "", u);
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-open-emp]");
    if (t) { e.preventDefault(); open(t.dataset.openEmp); }
  });
  document.addEventListener("keydown", (e) => {
    const t = e.target.closest?.(".brow[data-open-emp]");
    if (t && e.key === "Enter") open(t.dataset.openEmp);
  });

  body.addEventListener("submit", async (e) => {
    const form = e.target.closest("form[data-ajax]");
    if (!form) return;
    e.preventDefault();
    const data = new FormData(form);
    if (e.submitter && e.submitter.name) data.set(e.submitter.name, e.submitter.value);
    form.querySelectorAll("button").forEach((b) => (b.disabled = true));
    const res = await fetch(form.action, { method: "POST", body: data, headers: { "X-Requested-With": "fetch" } });
    if (res.ok) { body.innerHTML = await res.text(); dirty = true; }
    else { alert("처리하지 못했습니다 (" + res.status + ")"); form.querySelectorAll("button").forEach((b) => (b.disabled = false)); }
  });

  el.addEventListener("hidden.bs.offcanvas", () => {
    const u = new URL(location.href); u.searchParams.delete("emp"); history.replaceState(null, "", u);
    if (dirty) location.reload();
  });

  const sel = new URL(location.href).searchParams.get("emp");
  if (sel) open(sel);
})();

// 복사 버튼: data-copy="#textarea"
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-copy]");
  if (!b) return;
  e.preventDefault();
  const src = document.querySelector(b.dataset.copy);
  const text = src ? (src.value ?? src.textContent) : "";
  try { await navigator.clipboard.writeText(text); } catch { const t = document.createElement("textarea"); t.value = text; document.body.append(t); t.select(); document.execCommand("copy"); t.remove(); }
  const old = b.innerHTML; b.innerHTML = '<i class="bi bi-check2"></i> 복사됨'; setTimeout(() => (b.innerHTML = old), 1500);
});
