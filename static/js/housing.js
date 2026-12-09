// 집·인테리어 요구사항 체크 보드: 상태·필수·메모·비용을 바로 저장 (새로고침 없이)
(function () {
  const board = document.getElementById("housing");
  if (!board) return;
  const token = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const fmt = (n) => (n || 0).toLocaleString("ko-KR");

  function applySummary(s) {
    const set = (sel, v) => board.querySelectorAll(sel).forEach((el) => (el.textContent = v));
    set(".js-hs-ok", s.ok); set(".js-hs-total", s.total); set(".js-hs-pct", `(${s.pct}%)`);
    set(".js-hs-no", s.no); set(".js-hs-must", s.must_open);
    set(".js-hs-cc", fmt(s.cost_company + s.cost_self));
    board.querySelector(".js-bar-ok").style.width = (s.total ? (s.ok * 100) / s.total : 0) + "%";
    board.querySelector(".js-bar-no").style.width = (s.total ? (s.no * 100) / s.total : 0) + "%";
    board.querySelector(".hb-chip.must")?.classList.toggle("on", s.must_open > 0);
  }

  async function save(row, data) {
    const fd = new FormData();
    fd.set("csrf_token", token);
    Object.entries(data).forEach(([k, v]) => fd.set(k, v));
    row.classList.add("saving");
    try {
      const res = await fetch(row.dataset.url, { method: "POST", body: fd, headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) throw new Error(res.status);
      const j = await res.json();
      applySummary(j.summary);
      row.classList.remove("saving");
      row.classList.add("saved");
      setTimeout(() => row.classList.remove("saved"), 900);
      return j;
    } catch (e) {
      row.classList.remove("saving");
      alert("저장하지 못했습니다. 다시 시도해 주세요.");
    }
  }

  board.querySelectorAll(".hr-row").forEach((row) => {
    // 상태 3단 버튼
    row.querySelectorAll(".hr-status button").forEach((b) => b.addEventListener("click", async () => {
      const st = b.dataset.status;
      const j = await save(row, { status: st });
      if (!j) return;
      row.classList.remove("hst-pending", "hst-ok", "hst-no");
      row.classList.add("hst-" + st);
      row.querySelectorAll(".hr-status button").forEach((x) => x.classList.toggle("on", x === b));
      row.querySelector(".js-who").textContent = j.checked ? j.checked + " 확인" : "";
      const memo = row.querySelector(".hr-memo");
      memo.placeholder = st === "no" ? "불가 사유와 대안을 적어 주세요" : "확인 내용·메모";
      row.classList.toggle("needs-memo", st === "no" && !memo.value.trim());
      if (st === "no" && !memo.value.trim()) memo.focus();
    }));
    // 필수/희망
    const must = row.querySelector(".hr-must");
    must.addEventListener("click", async () => {
      const v = must.dataset.must;
      if (!(await save(row, { must: v }))) return;
      must.classList.toggle("on", v === "1");
      must.textContent = v === "1" ? "필수" : "희망";
      must.dataset.must = v === "1" ? "0" : "1";
    });
    // 입력칸: 바뀌면 저장
    row.querySelectorAll(".hr-f").forEach((el) => el.addEventListener("change", async () => {
      if (el.dataset.f === "content" && !el.value.trim()) { el.value = el.defaultValue; return; }
      await save(row, { [el.dataset.f]: el.value });
      if (el.dataset.f === "memo") row.classList.toggle("needs-memo", row.classList.contains("hst-no") && !el.value.trim());
      if (el.dataset.f === "cost" && el.value) el.value = fmt(parseInt(el.value.replace(/[^0-9]/g, ""), 10) || 0);
    }));
    row.querySelectorAll("input.hr-f").forEach((el) => el.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); el.blur(); } }));
    // 삭제
    row.querySelector(".hr-del").addEventListener("click", async () => {
      if (!confirm(`'${row.querySelector(".hr-content").value}' 요구사항을 지울까요?`)) return;
      if (await save(row, { delete: "1" })) row.remove();
    });
  });
})();
