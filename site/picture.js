// One run, drawn as one line for each customer request.

const LANES = 46, AXIS = 22;

export class Picture {
  constructor(figure, run, { small = false } = {}) {
    this.small = small;
    this.figure = figure;
    this.canvas = figure.querySelector("canvas");
    this.run = run;
    this.end = run.now === undefined ? Math.max(...run.requests.map((r) => r[0] + (r[1] ?? 0)), run.change_end) : null;
    this.t = this.end ?? run.now;
    if (!small) {
      this.canvas.addEventListener("pointermove", (e) => this.point(e));
      this.canvas.addEventListener("pointerleave", () => { this.tip.hidden = true; });
    }
    new ResizeObserver(() => this.draw()).observe(this.canvas);
  }

  get tip() { return this.figure.querySelector(".tip"); }

  get span() { return this.end ?? Math.max(10, this.t + 1); }

  waiting() {
    return this.run.requests.filter(([at, took]) => at <= this.t && (took === null || at + took > this.t)).length;
  }

  draw() {
    const { canvas, run, t } = this;
    const css = getComputedStyle(canvas), color = (name) => css.getPropertyValue(`--${name}`);
    const resolve = (name) => { canvas.style.color = `var(--${name})`; const c = getComputedStyle(canvas).color; canvas.style.color = ""; return c; };
    const ink = {};
    for (const name of ["served", "waited", "failed", "report", "change", "quiet", "rule"]) ink[name] = color(name) && resolve(name);

    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = devicePixelRatio || 1;
    if (!w) return;
    canvas.width = w * dpr; canvas.height = h * dpr;
    const g = canvas.getContext("2d");
    g.scale(dpr, dpr);
    g.font = `12px ${css.fontFamily}`;
    const x = (s) => (s / this.span) * w, top = this.small ? 0 : LANES, bottom = this.small ? h : h - AXIS;
    const y = (s) => top + (s / this.span) * (bottom - top);
    this.x = x; this.y = y;

    if (!this.small) this.frame(g, ink, x, top, bottom, w, h);

    for (const [at, took, , error] of run.requests) {
      if (at > t) break;
      const end = Math.min(took === null ? t : at + took, t);
      const kind = error && took !== null && at + took <= t ? "failed" : end - at > run.limits.longest_ok_wait ? "waited" : "served";
      g.fillStyle = ink[kind];
      const thick = kind === "failed" ? 3 : 1.6;
      g.fillRect(x(at), y(at) - thick / 2, Math.max(kind === "failed" ? 6 : 3, x(end) - x(at)), thick);
    }
    if (t < this.span - .05) { g.fillStyle = ink.change; g.fillRect(x(t), top, 1, bottom - top); }
  }

  frame(g, ink, x, top, bottom, w, h) {
    const { run, t } = this;
    const step = this.span > 40 ? 10 : this.span > 16 ? 5 : 2;
    g.textAlign = "center";
    for (let s = 0; s <= this.span; s += step) {
      g.fillStyle = ink.rule; g.fillRect(Math.round(x(s)), top, 1, bottom - top);
      g.fillStyle = ink.quiet;
      if (s) g.fillText(`${s} s`, Math.min(x(s), w - 14), h - 6);
    }

    // Two lanes on top: the warehouse report, and the change.
    const lane = (from, to, top, fill, line) => {
      if (from === undefined || from > t) return;
      const a = x(from), b = Math.max(a + 2, x(Math.min(to ?? t, t)));
      g.fillStyle = g.strokeStyle = fill;
      if (line) { g.lineWidth = 1.5; g.strokeRect(a + .75, top + .75, Math.max(1, b - a - 1.5), 10.5); }
      else g.fillRect(a, top, b - a, 12);
    };
    const label = (text, at, top, hollow) => {
      if (at === undefined || at > t) return;
      const room = x(at) > g.measureText(text).width + 6;  // else it goes inside the bar
      g.fillStyle = room || hollow ? ink.quiet : ink.rule;
      g.textAlign = room ? "right" : "left";
      g.fillText(text, x(at) + (room ? -6 : 6), top + 10);
    };
    const report = run.warehouse_report;
    if (report) {
      lane(report[0], report[1], 4, ink.report);
      g.textAlign = "left"; g.fillStyle = ink.quiet;
      if (report[0] <= t) g.fillText("warehouse report", x(report[0]) + 5, 14);
    }
    if (run.change_start !== undefined) {
      const hollow = run.watch?.in_line?.length > 0;
      lane(run.change_start, run.change_end, 22, ink.change, hollow);
      label("change", run.change_start, 22, hollow);
    }
  }

  point(e) {
    const box = this.canvas.getBoundingClientRect(), tip = this.tip;
    const px = e.clientX - box.left, py = e.clientY - box.top;
    let best = null, near = 8;
    for (const r of this.run.requests) {
      if (r[0] > this.t) break;
      const a = this.x(r[0]), b = this.x(Math.min(r[0] + (r[1] ?? 99), this.t));
      const far = Math.abs(this.y(r[0]) - py) + Math.max(0, a - 6 - px, px - b - 6);
      if (far < near) { near = far; best = r; }
    }
    tip.hidden = !best;
    if (!best) return;
    const [at, took, kind, error] = best;
    const wait = took === null ? "never answered" : took < 0.1 ? "answered at once" : `waited ${took.toFixed(1)} s`;
    tip.textContent = `${kind}, sent at ${at.toFixed(1)} s, ${error ? "failed: " + error : wait}`;
    tip.style.left = `${Math.min(px + 12, box.width - 200)}px`;
    tip.style.top = `${Math.max(0, py - 44)}px`;
  }
}
