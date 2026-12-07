// 직원 한 명의 업무 간트 (주간 그리드 · 오늘선 · 할 일/완료 막대 · 선후관계 화살표 · 관련 변경 표시)
(function () {
  const DOW = ["일", "월", "화", "수", "목", "금", "토"];
  const DAY = 864e5;
  const NAME_W = 150, ROW_H = 60, HEAD_H = 34, BAR_H = 28;

  function parse(s) { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); }
  function addDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x; }
  function diffDays(a, b) { return Math.round((b - a) / DAY); }
  function startOfWeek(d) { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); return addDays(x, -x.getDay()); }
  function esc(s) { const d = document.createElement("div"); d.textContent = s ?? ""; return d.innerHTML; }

  class MiniGantt {
    constructor(el, tasks, opts = {}) {
      this.el = el;
      this.tasks = tasks.map((t) => ({ ...t, s: parse(t.start), e: parse(t.end) }));
      this.opts = opts;
      this.span = 7;
      this.start = startOfWeek(new Date());
      if (!this.visible().length) this.jumpToTasks();
      this.onResize = () => this.render();
      window.addEventListener("resize", this.onResize);
    }

    visible() {
      const end = addDays(this.start, this.span);
      return this.tasks.filter((t) => t.s < end && addDays(t.e, 1) > this.start);
    }

    jumpToTasks() {
      if (!this.tasks.length) return;
      const today = new Date();
      const open = this.tasks.filter((t) => !t.done).sort((a, b) => a.s - b.s);
      const target = open.find((t) => t.e >= today) || open[open.length - 1] || this.tasks[this.tasks.length - 1];
      this.start = startOfWeek(target.s < today && target.e >= today ? today : target.s);
    }

    move(dir) { this.start = addDays(this.start, dir * (this.span === 7 ? 7 : this.span === 14 ? 14 : 28)); this.render(); }

    title() {
      const end = addDays(this.start, this.span - 1);
      const f = (d) => `${d.getMonth() + 1}월 ${d.getDate()}`;
      return this.start.getFullYear() !== end.getFullYear()
        ? `${this.start.getFullYear()}년 ${f(this.start)} - ${end.getFullYear()}년 ${f(end)}`
        : `${f(this.start)} - ${f(end)}`;
    }

    render() {
      const el = this.el;
      const width = el.clientWidth;
      if (!width) return; // 숨겨진 탭: 보일 때 다시 그린다
      const rows = this.visible();
      const chartW = Math.max(width - NAME_W - 2 * 19 - 4, 200); // 테두리 안쪽 여백 제외
      const colW = chartW / this.span;
      const bodyH = Math.max(rows.length, 1) * ROW_H;
      const today = new Date();
      const todayIdx = diffDays(this.start, new Date(today.getFullYear(), today.getMonth(), today.getDate()));

      let head = "";
      for (let i = 0; i < this.span; i++) {
        const d = addDays(this.start, i);
        const lbl = this.span > 14 ? `${d.getDate()}` : `${DOW[d.getDay()]} ${d.getDate()}`;
        head += `<div class="mg-day ${i === todayIdx ? "is-today" : ""} ${d.getDay() === 0 || d.getDay() === 6 ? "is-weekend" : ""}" style="left:${i * colW}px;width:${colW}px">${lbl}</div>`;
      }
      let grid = "";
      for (let i = 1; i < this.span; i++) grid += `<div class="mg-vline" style="left:${i * colW}px"></div>`;

      const pos = {};
      let names = "", bars = "", lines = "";
      rows.forEach((t, r) => {
        const si = Math.max(0, diffDays(this.start, t.s));
        const ei = Math.min(this.span, diffDays(this.start, t.e) + 1);
        const x = si * colW + 1, w = Math.max((ei - si) * colW - 2, 6);
        const y = r * ROW_H + (ROW_H - BAR_H) / 2;
        pos[t.id] = { x1: x, x2: x + w, y: y + BAR_H / 2, r };
        const urgent = t.priority === "urgent" && !t.done;
        names += `<div class="mg-name" style="top:${r * ROW_H}px;height:${ROW_H}px" title="${esc(t.name)}">${urgent ? '<i class="bi bi-lightning-charge-fill text-danger"></i> ' : ""}<span>${esc(t.name)}</span></div>`;
        lines += `<div class="mg-hline" style="top:${(r + 1) * ROW_H}px"></div>`;
        const clipL = t.s < this.start, clipR = diffDays(this.start, t.e) + 1 > this.span;
        bars += `<div class="mg-bar ${t.done ? "is-done" : ""} ${clipL ? "clip-l" : ""} ${clipR ? "clip-r" : ""}" style="left:${x}px;top:${y}px;width:${w}px;height:${BAR_H}px" title="${esc(t.name)} · ${t.start} ~ ${t.end} · ${t.progress}%">
          <span>${esc(t.name)}</span></div>`;
        if (t.changes && t.changes.length) {
          const changes = this.opts.changes || {};
          // 변경 날짜에 맞춘 마름모 표시
          t.changes.forEach((m) => {
            const ch = changes[m.key];
            if (!ch) return;
            const di = diffDays(this.start, parse(ch.date));
            if (di >= 0 && di < this.span) {
              bars += `<button type="button" class="mg-change-diamond" data-task="${t.id}" style="left:${di * colW + colW / 2 - 6}px;top:${r * ROW_H + 4}px" title="${esc(ch.label)}: ${esc(ch.title)} (${ch.date})"></button>`;
            }
          });
          bars += `<button type="button" class="mg-change" data-task="${t.id}" style="left:${Math.min(x + w + 4, chartW - 26)}px;top:${y + 2}px" title="같은 키워드의 최근 변경 ${t.changes.length}건"><i class="bi bi-bell-fill"></i>${t.changes.length}</button>`;
        }
      });

      // 선후관계 화살표 (끝 → 아래 → 왼쪽 → 아래 → 다음 막대 시작)
      let arrows = "";
      rows.forEach((t) => {
        const a = pos[t.dep], b = pos[t.id];
        if (!a || !b) return;
        const yMid = (a.r < b.r ? (a.r + 1) : a.r) * ROW_H;
        const xOut = a.x2 + 14, xIn = b.x1 - 14;
        arrows += `<path d="M${a.x2},${a.y} H${xOut} V${yMid} H${xIn} V${b.y} H${b.x1 - 5}" class="mg-arrow"/>`
          + `<path d="M${b.x1 - 6},${b.y - 4} L${b.x1},${b.y} L${b.x1 - 6},${b.y + 4} Z" class="mg-arrowhead"/>`;
      });

      let todayLine = "";
      if (todayIdx >= 0 && todayIdx < this.span) {
        const frac = (today.getHours() * 60 + today.getMinutes()) / 1440;
        const tx = (todayIdx + frac) * colW;
        todayLine = `<div class="mg-today" style="left:${tx}px;height:${bodyH + 6}px"><span></span></div>`;
      }

      const empty = rows.length ? "" : `<div class="mg-empty">이 기간에 일정이 없습니다. ${this.tasks.length ? '<button type="button" class="btn btn-sm btn-link p-0 mg-jump">업무가 있는 주로 이동</button>' : ""}</div>`;

      el.innerHTML = `
        <div class="mg-toolbar">
          <div class="btn-group btn-group-sm">
            <button type="button" class="btn btn-light mg-prev" title="이전"><i class="bi bi-chevron-left"></i></button>
            <button type="button" class="btn btn-light mg-today-btn">오늘</button>
            <button type="button" class="btn btn-light mg-next" title="다음"><i class="bi bi-chevron-right"></i></button>
          </div>
          <div class="btn-group btn-group-sm ms-auto">
            ${[[7, "주"], [14, "2주"], [28, "4주"]].map(([n, l]) => `<button type="button" class="btn ${this.span === n ? "btn-secondary" : "btn-light"} mg-span" data-span="${n}">${l}</button>`).join("")}
          </div>
        </div>
        <div class="mg-frame">
          <div class="mg-title">${this.title()}</div>
          <div class="mg-head" style="margin-left:${NAME_W}px;height:${HEAD_H}px">${head}</div>
          <div class="mg-body" style="height:${bodyH}px">
            <div class="mg-names" style="width:${NAME_W}px">${names}</div>
            <div class="mg-chart" style="left:${NAME_W}px;width:${chartW}px">
              ${grid}${lines}
              <svg class="mg-svg" width="${chartW}" height="${bodyH}">${arrows}</svg>
              ${bars}${todayLine}${empty}
            </div>
          </div>
        </div>
        <div class="mg-legend"><span><i style="background:#5b9cf8"></i>할 일</span><span><i style="background:#22c55e"></i>완료됨</span>
          <span><i class="mg-legend-change"></i>관련 법령·사례 변경 (클릭)</span></div>`;

      el.querySelector(".mg-prev").onclick = () => this.move(-1);
      el.querySelector(".mg-next").onclick = () => this.move(1);
      el.querySelector(".mg-today-btn").onclick = () => { this.start = startOfWeek(new Date()); this.render(); };
      el.querySelectorAll(".mg-span").forEach((b) => (b.onclick = () => { this.span = Number(b.dataset.span); this.render(); }));
      const jump = el.querySelector(".mg-jump");
      if (jump) jump.onclick = () => { this.jumpToTasks(); this.render(); };
      el.querySelectorAll(".mg-change, .mg-change-diamond").forEach((b) => (b.onclick = () => {
        const t = this.tasks.find((x) => String(x.id) === b.dataset.task);
        if (t && this.opts.onChangeClick) this.opts.onChangeClick(t.changes, t.name);
      }));
    }

    destroy() { window.removeEventListener("resize", this.onResize); }
  }

  window.MiniGantt = MiniGantt;
})();
