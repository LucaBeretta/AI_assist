/* Mission Control's Processes view: running apps as a memory map (box size) coloured by CPU.
   Reads process_state only while the view is open and the window is visible; read only. */
"use strict";
window.processesui = (() => {
  const el = id => document.getElementById(id);
  const t = (key, vars = {}) => window.i18n ? window.i18n.t(key, vars) : key.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
  const api = () => window.pywebview?.api;
  const POLL_MS = 3000, MAX_TILES = 48;
  let open = false, timer = null, busy = false, apps = [], sortBy = "memory", selected = "";

  const size = bytes => !bytes ? "–" : bytes >= 2 ** 30 ? (bytes / 2 ** 30).toFixed(1) + " GB" : Math.round(bytes / 2 ** 20) + " MB";
  const cpuText = value => typeof value === "number" ? value.toFixed(1) + "%" : "–";
  // 0% blue-grey, through teal and gold, to red near a fully busy computer (square root: small loads stay visible).
  function heat(cpu) {
    const stops = [[47, 93, 138], [63, 143, 122], [201, 162, 39], [216, 85, 58]];
    const x = Math.min(1, Math.sqrt(Math.max(0, cpu || 0) / 40)) * 3, i = Math.min(2, Math.floor(x)), f = x - i;
    return "rgb(" + stops[i].map((v, k) => Math.round(v + (stops[i + 1][k] - v) * f)).join(",") + ")";
  }

  // Squarified treemap: rectangles that stay close to square, largest first.
  function squarify(items, x, y, w, h, out) {
    if (!items.length || w <= 0 || h <= 0) return out;
    const total = items.reduce((sum, item) => sum + item.value, 0);
    if (total <= 0) return out;
    const scale = w * h / total, side = Math.min(w, h);
    const worst = row => {
      const areas = row.map(item => item.value * scale), sum = areas.reduce((a, b) => a + b, 0);
      return Math.max(side * side * Math.max(...areas) / (sum * sum), sum * sum / (side * side * Math.min(...areas)));
    };
    const row = [];
    let index = 0;
    while (index < items.length && (!row.length || worst([...row, items[index]]) <= worst(row))) row.push(items[index++]);
    const sum = row.reduce((a, item) => a + item.value * scale, 0);
    if (w >= h) {
      const width = sum / h;
      let top = y;
      for (const item of row) { const height = item.value * scale / width; out.push({...item, x, y: top, w: width, h: height}); top += height; }
      return squarify(items.slice(index), x + width, y, w - width, h, out);
    }
    const height = sum / w;
    let left = x;
    for (const item of row) { const width = item.value * scale / height; out.push({...item, x: left, y, w: width, h: height}); left += width; }
    return squarify(items.slice(index), x, y + height, w, h - height, out);
  }

  function drawMap() {
    const map = el("procs-map");
    map.replaceChildren();
    const width = map.clientWidth, height = map.clientHeight;
    const sorted = apps.filter(app => app.memory_bytes > 0).sort((a, b) => b.memory_bytes - a.memory_bytes);
    const shown = sorted.slice(0, MAX_TILES), rest = sorted.slice(MAX_TILES);
    if (rest.length) shown.push({name: t("{count} more", {count: rest.length}), other: true, count: rest.reduce((s, a) => s + a.count, 0),
      memory_bytes: rest.reduce((s, a) => s + a.memory_bytes, 0), cpu: rest.reduce((s, a) => s + (a.cpu || 0), 0)});
    for (const tile of squarify(shown.map(app => ({...app, value: app.memory_bytes})), 0, 0, width, height, [])) {
      const box = document.createElement("button");
      box.type = "button";
      box.className = "procs-tile" + (tile.name === selected ? " selected" : "");
      Object.assign(box.style, {left: tile.x + "px", top: tile.y + "px", width: tile.w + "px", height: tile.h + "px", background: heat(tile.cpu)});
      box.title = `${tile.name} · ${size(tile.memory_bytes)} · CPU ${cpuText(tile.cpu)} · ${t("{count} processes", {count: tile.count})}`;
      if (tile.w > 52 && tile.h > 28) {
        const name = document.createElement("b"), detail = document.createElement("span");
        name.textContent = tile.name; detail.textContent = size(tile.memory_bytes);
        box.append(name, detail);
      }
      if (tile.other) box.disabled = true;
      else box.addEventListener("click", () => { selected = selected === tile.name ? "" : tile.name; el("procs-filter").value = selected; render(); });
      map.append(box);
    }
  }

  function drawList() {
    const query = el("procs-filter").value.trim().toLowerCase();
    const key = sortBy === "cpu" ? "cpu" : "memory_bytes";
    const rows = apps.filter(app => !query || app.name.toLowerCase().includes(query) || app.pids.some(pid => String(pid) === query))
      .sort((a, b) => (b[key] || 0) - (a[key] || 0) || b.memory_bytes - a.memory_bytes).slice(0, 200);
    const list = el("procs-list");
    list.replaceChildren();
    if (!rows.length) { const empty = document.createElement("li"); empty.className = "procs-empty"; empty.textContent = t("No matching apps."); list.append(empty); return; }
    const top = Math.max(1, ...rows.map(app => sortBy === "cpu" ? app.cpu || 0 : app.memory_bytes));
    for (const app of rows) {
      const item = document.createElement("li"), bar = document.createElement("i"), name = document.createElement("span"), value = document.createElement("span");
      item.title = t("{count} processes", {count: app.count}) + " · PID " + app.pids.slice(0, 8).join(", ") + (app.pids.length > 8 ? "…" : "");
      bar.style.width = 100 * (sortBy === "cpu" ? app.cpu || 0 : app.memory_bytes) / top + "%";
      bar.style.background = heat(app.cpu);
      name.textContent = app.count > 1 ? `${app.name} ×${app.count}` : app.name;
      value.textContent = sortBy === "cpu" ? cpuText(app.cpu) : size(app.memory_bytes);
      item.append(bar, name, value);
      list.append(item);
    }
  }

  function render() {
    if (!open) return;
    drawMap();
    drawList();
  }

  async function refresh() {
    if (!open || busy || document.hidden === true || !api()?.process_state) return;
    busy = true;
    try {
      const result = await api().process_state();
      if (result.ok === false) throw new Error(result.error);
      apps = Array.isArray(result.apps) ? result.apps : [];
      el("procs-meta").textContent = t("{count} processes", {count: result.count}) + " · " + t("{count} apps", {count: apps.length})
        + (result.measured ? "" : " · " + t("Measuring CPU…"));
      render();
      if (!result.measured) setTimeout(refresh, 800);
    } catch (error) { el("procs-meta").textContent = error.message; }
    finally { busy = false; }
  }

  function setOpen(value) {
    open = value;
    el("procs-view").hidden = !open;
    el("procs-toggle").setAttribute("aria-pressed", String(open));
    clearInterval(timer); timer = null;
    if (open) { timer = setInterval(refresh, POLL_MS); refresh(); }
  }

  function setSort(value) {
    sortBy = value;
    el("procs-sort-memory").setAttribute("aria-pressed", String(value === "memory"));
    el("procs-sort-cpu").setAttribute("aria-pressed", String(value === "cpu"));
    drawList();
  }

  function start() {
    el("procs-toggle").addEventListener("click", () => setOpen(!open));
    el("procs-close").addEventListener("click", () => setOpen(false));
    el("procs-sort-memory").addEventListener("click", () => setSort("memory"));
    el("procs-sort-cpu").addEventListener("click", () => setSort("cpu"));
    el("procs-filter").addEventListener("input", () => { selected = ""; drawList(); });
    window.addEventListener("resize", render);
    document.addEventListener("keydown", event => { if (event.key === "Escape" && open) setOpen(false); });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
  return {setOpen, refresh, squarify, heat, isOpen: () => open};
})();
