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

// ---------- 대시보드: 급한 정도 묶음 접기 · 즉시 검색 · 촘촘히 보기 (30명 이상 대비) ----------
(function () {
  const wrap = document.querySelector(".board-wrap");
  if (!wrap) return;
  const KEY = "reloc.bands.closed", DKEY = "reloc.dense";
  const many = wrap.dataset.many === "1";
  let closed;
  try { closed = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { closed = null; }
  if (!Array.isArray(closed)) closed = many ? ["later", "none"] : [];  // 사람이 많으면 '여유·기한 없음'은 처음에 접어 둔다
  const search = document.getElementById("boardSearch");

  function apply() {
    const q = (search?.value || "").trim().toLowerCase();
    let shown = 0;
    wrap.querySelectorAll(".band-h").forEach((h) => {
      const b = h.dataset.bandToggle;
      const isClosed = !q && closed.includes(b);  // 검색 중에는 모두 펼쳐서 찾는다
      h.classList.toggle("closed", isClosed);
      h.setAttribute("aria-expanded", String(!isClosed));
      let n = 0;
      wrap.querySelectorAll(`.brow[data-band="${b}"]`).forEach((r) => {
        const hit = !q || r.dataset.search.includes(q);
        if (hit) n++;
        r.classList.toggle("d-none", !hit || isClosed);
      });
      h.querySelector(".js-band-n").textContent = n;
      h.classList.toggle("d-none", n === 0);
      shown += n;
    });
    document.querySelectorAll(".js-shown").forEach((el) => (el.textContent = shown));
    wrap.querySelector(".js-noresult")?.classList.toggle("d-none", shown > 0 || !q);
  }
  wrap.querySelectorAll(".band-h").forEach((h) => {
    const toggle = () => {
      const b = h.dataset.bandToggle;
      closed = closed.includes(b) ? closed.filter((x) => x !== b) : closed.concat(b);
      localStorage.setItem(KEY, JSON.stringify(closed));
      apply();
    };
    h.addEventListener("click", toggle);
    h.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
  });
  document.querySelector(".js-bands-all")?.addEventListener("click", () => {
    const all = [...wrap.querySelectorAll(".band-h")].map((h) => h.dataset.bandToggle);
    closed = closed.length ? [] : all;
    localStorage.setItem(KEY, JSON.stringify(closed));
    apply();
  });
  // 즉시 검색 + '/' 키로 검색칸
  search?.addEventListener("input", apply);
  search?.addEventListener("keydown", (e) => { if (e.key === "Escape") { search.value = ""; apply(); } });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "")) { e.preventDefault(); search?.focus(); }
  });
  // 촘촘히 보기
  const dense = document.querySelector(".js-dense");
  const setDense = (on) => { wrap.classList.toggle("dense", on); dense?.classList.toggle("active", on); localStorage.setItem(DKEY, on ? "1" : "0"); };
  setDense(localStorage.getItem(DKEY) === "1" || (localStorage.getItem(DKEY) === null && many));
  dense?.addEventListener("click", () => setDense(!wrap.classList.contains("dense")));
  // 선택된 사람이 접힌 묶음에 있으면 펼친다
  const sel = wrap.querySelector(".brow.sel");
  if (sel && closed.includes(sel.dataset.band)) closed = closed.filter((x) => x !== sel.dataset.band);
  apply();
})();

// ---------- 목록 즉시 검색 (기록 카드 등): data-filter-target 안의 [data-search] ----------
document.querySelectorAll("[data-filter-target]").forEach((inp) => {
  const box = document.querySelector(inp.dataset.filterTarget);
  if (!box) return;
  const run = () => {
    const q = inp.value.trim().toLowerCase();
    box.querySelectorAll("[data-search]").forEach((el) => el.classList.toggle("d-none", !!q && !el.dataset.search.includes(q)));
    box.querySelectorAll("[data-group]").forEach((g) => {
      const n = g.querySelectorAll("[data-search]:not(.d-none)").length;
      g.classList.toggle("d-none", n === 0);
      const c = g.querySelector(".js-gn"); if (c) c.textContent = n;
    });
  };
  inp.addEventListener("input", run);
  inp.form?.addEventListener("submit", (e) => { e.preventDefault(); run(); });
});
