/* Vue Bâtiment (bêta) : chaque bâtiment en 3D isométrique légère (SVG pur, sans bibliothèque 3D), étage par étage.
   Un étage = un switch : les équipements branchés dessus suivent. La taille du bâtiment suit le nombre d'équipements.
   Chaque étage s'ouvre à plat, vu du dessus ; un mode édition range les switchs, nomme les étages et choisit un des
   quatre angles (pas de rotation libre : léger sur un écran mural). Rien n'est modifié sur le réseau. */
"use strict";
const Building = (() => {
  const { esc, $, $$, fmt, store, svg, roleIcon } = App;
  const C30 = Math.cos(Math.PI / 6), S30 = 0.5;
  const MAX_DESKS = 96;                         // postes dessinés par étage en 3D (tous en vue de dessus)
  const EDGE = new Set(["firewall", "router", "gateway"]);
  const fxOn = () => (typeof Look === "undefined" || Look.fx()) && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const natural = (a, b) => String(a.name || a.id).localeCompare(String(b.name || b.id), I18n.locale, { numeric: true });

  let root = null, D = null, sig = "", site = "", flat = null, draft = null, focus = null, busy = false;
  let phi = store.get("bld.angle", null), anim = 0, L = null, cardFor = null, previewT = 0, dragging = null;

  // ------------------------------------------------------------ textes
  function levelName(f) {
    if (f.name) return f.name;
    if (f.level === 0) return t("bd.ground");
    return f.level < 0 ? t(f.level === -1 ? "bd.basement" : "bd.basementN", { n: -f.level }) : t("bd.floorN", { n: f.level });
  }
  const useText = (f) => f.use || (f.kind === "servers" ? t("bd.servers") : f.kind === "offices" ? t("bd.offices") : "");
  function countText(f) {
    const c = f.count || {};
    return f.kind !== "servers" && c.postes ? t("bd.postes", { n: c.postes }) : t("bd.devices", { n: c.total || 0 });
  }
  const subText = (f) => [useText(f), countText(f)].filter(Boolean).join(" · ");
  const portTxt = (p) => (p ? t("bd.port", { p: String(p).split("/").pop() }) : "");

  // ------------------------------------------------------------ ce que chaque équipement devient en 3D
  function kindOf(d) {
    if (d.role === "switch" || d.role === "network") return "switch";
    if (EDGE.has(d.role)) return "edge";
    if (d.role === "nas") return "nas";
    if (d.cat === "servers") return "rack";
    if (d.cat === "workstations") return "desk";
    if (d.role === "printer") return "printer";
    if (d.role === "wifi") return "ap";
    if (d.role === "phone") return "phone";
    if (d.role === "camera") return "camera";
    if (d.role === "mobile") return "mobile";
    return "box";
  }
  const SIZE = { switch: [70, 22, 10], edge: [66, 26, 14], rack: [44, 40, 96], nas: [32, 36, 34], desk: [34, 22, 3], printer: [36, 30, 22],
    ap: [26, 26, 3], phone: [12, 9, 5], camera: [12, 12, 10], mobile: [8, 12, 2], box: [20, 18, 14] };
  const stClass = (d) => (d.alarm === "down" ? "st-down" : d.alarm === "warning" ? "st-warn" : ["absent", "off"].includes(d.status) ? "st-off" : "");

  // ------------------------------------------------------------ plan de chaque étage : la taille suit le nombre d'équipements
  function grid(items, cellW, cellD, cols) {
    cols = Math.max(1, Math.min(cols, items.length || 1));
    const rows = items.length ? Math.ceil(items.length / cols) : 0;
    return { items, cellW, cellD, cols, rows, w: items.length ? cols * cellW : 0, d: rows * cellD };
  }
  function planFloor(devs) {
    const k = { switch: [], edge: [], rack: [], desk: [], printer: [], small: [] };
    devs.forEach((d) => { const g = kindOf(d); (k[g === "nas" ? "rack" : ["ap", "phone", "camera", "mobile", "box"].includes(g) ? "small" : g]).push(d); });
    Object.values(k).forEach((a) => a.sort(natural));
    const desks = k.desk.slice(0, MAX_DESKS);
    const closet = grid([...k.switch, ...k.edge], 86, 58, 1);
    const racks = grid(k.rack, 76, 74, Math.ceil(Math.sqrt(k.rack.length * 1.6)));
    const desk = grid(desks, 60, 54, Math.max(2, Math.ceil(Math.sqrt(desks.length * 1.6))));
    const small = grid(k.small, 32, 30, Math.max(desk.w ? Math.floor(desk.w / 32) : 0, Math.ceil(Math.sqrt(k.small.length * 2.5))));
    const work = { w: Math.max(desk.w, small.w), d: desk.d + (desk.d && small.d ? 14 : 0) + small.d };
    const printers = grid(k.printer, 52, 46, 1);
    const blocks = [closet, racks, work, printers].filter((b) => b.w);
    return { k, closet, racks, desk, small, work, printers, blocks, more: k.desk.length - desks.length,
      w: 40 + blocks.reduce((a, b) => a + b.w, 0) + 34 * Math.max(0, blocks.length - 1), d: 40 + Math.max(0, ...blocks.map((b) => b.d)) };
  }
  function place(g, x0, y0, out) {
    g.items.forEach((d, i) => {
      const c = i % g.cols, r = Math.floor(i / g.cols);
      out[d.id] = { x: x0 + c * g.cellW + g.cellW / 2, y: y0 + r * g.cellD + g.cellD / 2 };
    });
  }
  function layout(d) {
    const floors = [...d.floors].sort((a, b) => a.level - b.level);
    const byFloor = new Map(floors.map((f) => [f.id, []]));
    d.devices.forEach((x) => { if (byFloor.has(x.floor)) byFloor.get(x.floor).push(x); });
    const plans = floors.map((f) => planFloor(byFloor.get(f.id)));
    let W = Math.max(380, ...plans.map((p) => p.w)), Dp = Math.max(250, ...plans.map((p) => p.d));
    if (W > 2.2 * Dp) Dp = W / 2.2;
    if (Dp > W) W = Dp;
    const n = floors.length, gapZ = Math.max(150, Math.min(420, (W + Dp) * (n <= 2 ? 0.4 : n === 3 ? 0.33 : n <= 6 ? 0.27 : 0.22)));
    const pos = {};
    plans.forEach((p) => {
      const used = p.blocks.reduce((a, b) => a + b.w, 0), room = W - 40 - 34 * Math.max(0, p.blocks.length - 1);
      const fw = Math.min(1.7, Math.max(1, (room - (p.closet.w + p.printers.w)) / Math.max(1, used - p.closet.w - p.printers.w)));
      const fd = Math.min(1.5, Math.max(1, (Dp - 40) / Math.max(1, p.work.d, p.racks.d)));
      for (const g of [p.racks, p.desk, p.small]) { g.cellW *= fw; g.w *= fw; }
      for (const g of [p.racks, p.desk]) { g.cellD *= fd; g.d *= fd; }
      p.work.w = Math.max(p.desk.w, p.small.w); p.work.d = p.desk.d + (p.desk.d && p.small.d ? 14 : 0) + p.small.d;
      p.w = 40 + p.blocks.reduce((a, b) => a + b.w, 0) + 34 * Math.max(0, p.blocks.length - 1);
      const free = W - p.w, step = free / (p.blocks.length + 1);
      let x = 20 + step;
      for (const b of p.blocks) {
        const yTop = b === p.closet || b === p.printers ? 20 : 20 + (Dp - 40 - b.d) / 2;
        if (b === p.work) { place(p.desk, x + (b.w - p.desk.w) / 2, yTop, pos); place(p.small, x + (b.w - p.small.w) / 2, yTop + p.desk.d + (p.desk.d ? 14 : 0), pos); }
        else place(b, x, yTop, pos);
        x += b.w + 34 + step;
      }
    });
    const saved = (draft ? draft.pos : d.pos) || {};
    Object.entries(saved).forEach(([id, [rx, ry]]) => { if (pos[id]) pos[id] = { x: rx * W, y: ry * Dp }; });
    return { floors, plans, byFloor, W, D: Dp, gapZ, pos, rackH: Math.min(104, gapZ * 0.55), fs: 1 };
  }

  // ------------------------------------------------------------ projection isométrique, quatre angles fixes
  let COS = 1, SIN = 0, CX = 0, CY = 0;
  function setAngle(deg) { const a = (deg * Math.PI) / 180; COS = Math.cos(a); SIN = Math.sin(a); }
  function proj(x, y, z) {
    const dx = x - CX, dy = y - CY, xr = dx * COS - dy * SIN, yr = dx * SIN + dy * COS;
    return [(xr - yr) * C30, (xr + yr) * S30 - z];
  }
  const P = (x, y, z) => { const p = proj(x, y, z); return `${p[0].toFixed(1)},${p[1].toFixed(1)}`; };
  const depth = (x, y) => { const dx = x - CX, dy = y - CY; return dx * (COS + SIN) + dy * (COS - SIN); };

  // une boîte : le dessus et les côtés tournés vers nous, ombrés selon leur orientation à l'écran
  function box(x, y, z, w, d, h, cls = "") {
    const out = [];
    const sides = [[1, 0, x + w, y, x + w, y + d], [-1, 0, x, y + d, x, y], [0, 1, x + w, y + d, x, y + d], [0, -1, x, y, x + w, y]];
    for (const [a, b, x1, y1, x2, y2] of sides) {
      const nx = a * COS - b * SIN, ny = a * SIN + b * COS;
      if (nx + ny <= 0.01) continue;
      out.push(`<polygon class="${nx - ny < 0 ? "fl" : "fr"}" points="${P(x1, y1, z)} ${P(x2, y2, z)} ${P(x2, y2, z + h)} ${P(x1, y1, z + h)}"/>`);
    }
    out.push(`<polygon class="ft" points="${P(x, y, z + h)} ${P(x + w, y, z + h)} ${P(x + w, y + d, z + h)} ${P(x, y + d, z + h)}"/>`);
    return `<g class="bx ${cls}">${out.join("")}</g>`;
  }
  // la face longue visible d'un objet (pour ses voyants) : celle qui regarde le plus vers nous
  function frontY(y, d) {
    const toward = (b) => -b * SIN + b * COS;
    return toward(1) >= toward(-1) ? y + d : y;
  }
  function leds(x, y, z, w, n, cls = "led") {
    let s = "";
    for (let i = 0; i < n; i++) {
      const [px, py] = proj(x + 6 + (i * (w - 12)) / Math.max(1, n - 1), y, z);
      s += `<circle class="${cls}" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="1.5"/>`;
    }
    return s;
  }
  function tag(x, y, z, text, cls = "tag") {
    const [px, py] = proj(x, y, z);
    return `<text class="${cls}" x="${px.toFixed(1)}" y="${(py - 9 * L.fs).toFixed(1)}" text-anchor="middle">${esc(text)}</text>`;
  }
  function ellipse(x, y, z, r, cls) {
    const [px, py] = proj(x, y, z);
    return `<ellipse class="${cls}" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" rx="${(r * 1.2247).toFixed(1)}" ry="${(r * 0.7071).toFixed(1)}"/>`;
  }
  // vitesse du trafic : plus le port est chargé, plus ça file (même échelle que la carte)
  const flowDur = (bps) => { const v = bps > 0 ? 12 + Math.min(100, Math.max(0, Math.log10(bps) - 3) * 17) : 18; return (17 / v).toFixed(2); };

  function device(d, p, z, lite) {
    const k = kindOf(d), [w, dd, h0] = SIZE[k], h = k === "rack" ? (["esxi", "hypervisor"].includes(d.role) ? L.rackH : L.rackH * 0.78) : h0;
    const x = p.x - w / 2, y = p.y - dd / 2, st = stClass(d);
    let s = ellipse(p.x, p.y, z + h / 2, Math.max(16, Math.max(w, dd) * 0.62), "hit");   // une cible facile à cliquer, même pour un téléphone
    if (d.alarm) s += ellipse(p.x, p.y, z, k === "rack" ? 38 : k === "switch" ? 44 : 30, `halo ${d.alarm === "down" ? "h-down" : "h-warn"}`);
    if (k === "desk") {
      s += box(x, y, z, w, dd, h, "desk");
      s += box(x + 4, y + 2, z + h, 26, 3, 20, "screen");
      const [cx, cy] = proj(p.x, y + 4, z + 14);
      s += `<circle class="led scr" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="2"/>`;
    } else if (k === "ap") {
      s += ellipse(p.x, p.y, z + 1, 11, "ap-base") + ellipse(p.x, p.y, z + 4, 11, "ap-top");
      const [cx, cy] = proj(p.x, p.y, z + 4);
      s += `<circle class="led" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="2"/>`;
      if (!lite) s += ellipse(p.x, p.y, z + 4, 11, "wave");
    } else {
      s += box(x, y, z, w, dd, h, k);
      if (!lite) {
        const fy = frontY(y, dd);
        if (k === "switch") s += leds(x, fy, z + h * 0.5, w, 12);
        else if (k === "edge") s += leds(x, fy, z + h * 0.5, w, 6, "led edge-led");
        else if (k === "rack") for (let r = h - 16; r > 10; r -= 20) s += leds(x, fy, z + r, w, 5);
        else if (k === "nas") s += leds(x, fy, z + h * 0.6, w, 3);
        else if (k === "printer") s += leds(x, fy, z + h * 0.7, w, 2);
      }
    }
    if (!lite && (k === "switch" || k === "edge" || k === "rack" || k === "nas")) {
      const nm = String(App.nm(d.name) || ""), label = (nm.length > 16 ? `${nm.slice(0, 15)}…` : nm) + (d.vms ? ` · ${t("bd.vms", { n: d.vms })}` : "");
      s += tag(p.x, p.y, z + h, label);
    }
    const title = [App.nm(d.name), d.ip, LABEL(d)].filter(Boolean).join(" · ");
    return `<g class="dev k-${k} ${st}" data-id="${esc(d.id)}"><title>${esc(title)}</title>${s}</g>`;
  }
  const LABEL = (d) => (d.alarm === "down" ? t("status.down") : d.alarm === "warning" ? t("status.warning") : App.LABELS[d.status] || "");

  // ------------------------------------------------------------ la scène
  function slab(f, i, z) {
    const W = L.W, Dp = L.D, th = 6;
    let s = `<g class="slab">${box(0, 0, z - th, W, Dp, th)}`;
    for (let k = 1; k < Math.round(W / 50); k++) { const x = (k * W) / Math.round(W / 50); s += `<line class="grid" x1="${proj(x, 0, z)[0].toFixed(1)}" y1="${proj(x, 0, z)[1].toFixed(1)}" x2="${proj(x, Dp, z)[0].toFixed(1)}" y2="${proj(x, Dp, z)[1].toFixed(1)}"/>`; }
    for (let k = 1; k < Math.round(Dp / 50); k++) { const y = (k * Dp) / Math.round(Dp / 50); s += `<line class="grid" x1="${proj(0, y, z)[0].toFixed(1)}" y1="${proj(0, y, z)[1].toFixed(1)}" x2="${proj(W, y, z)[0].toFixed(1)}" y2="${proj(W, y, z)[1].toFixed(1)}"/>`; }
    s += "</g>";
    // étiquette à gauche, sur le coin le plus à gauche à l'écran
    const corners = [[0, 0], [W, 0], [W, Dp], [0, Dp]].map(([x, y]) => proj(x, y, z));
    const [lx, ly] = corners.reduce((a, b) => (b[0] < a[0] ? b : a));
    const bad = (f.count || {}).down;
    const k = L.fs;
    s += `<g class="flabel" data-floor="${esc(f.id)}"><line x1="${(lx - 8).toFixed(1)}" y1="${ly.toFixed(1)}" x2="${(lx - 66 * k).toFixed(1)}" y2="${ly.toFixed(1)}"/>
      <text class="flr" x="${(lx - 74 * k).toFixed(1)}" y="${(ly - 5 * k).toFixed(1)}" text-anchor="end">${esc(levelName(f))}${bad ? ` <tspan class="flr-bad">● ${bad}</tspan>` : ""}</text>
      <text class="flr-s" x="${(lx - 74 * k).toFixed(1)}" y="${(ly + 13 * k).toFixed(1)}" text-anchor="end">${esc(subText(f))}</text></g>`;
    return s;
  }
  // câbles au sol : du switch vers chaque rangée (chemins de câbles), le trafic y circule
  function trays(f, z) {
    const devs = L.byFloor.get(f.id) || [], pos = L.pos;
    const groups = new Map();
    devs.forEach((d) => {
      if (!d.sw || !pos[d.sw] || !pos[d.id] || (devs.find((s) => s.id === d.sw) || {}).floor !== f.id) return;
      const key = `${d.sw}|${Math.round(pos[d.id].y)}`;
      if (!groups.has(key)) groups.set(key, { sw: d.sw, y: pos[d.id].y, xs: [], bps: 0, down: true });
      const g = groups.get(key); g.xs.push(pos[d.id].x); g.bps += d.bps || 0; g.down = g.down && d.alarm === "down";
    });
    let s = "";
    for (const g of groups.values()) {
      const a = pos[g.sw], xs = g.xs.sort((p, q) => p - q), near = Math.abs(xs[0] - a.x) < Math.abs(xs[xs.length - 1] - a.x) ? xs[0] : xs[xs.length - 1];
      const far = near === xs[0] ? xs[xs.length - 1] : xs[0];
      const pts = [proj(a.x, a.y, z), proj(near, a.y, z), proj(near, g.y, z), proj(far, g.y, z)];
      const dpath = "M" + pts.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" L");
      s += `<path class="tray-bg" d="${dpath}"/><path class="tray flow${g.down ? " down" : ""}" style="--sp:${flowDur(g.bps)}s" d="${dpath}"/>`;
    }
    return s;
  }
  function riser(a, b, cls, bps) {
    const d = `M${a[0].toFixed(1)},${a[1].toFixed(1)} L${b[0].toFixed(1)},${b[1].toFixed(1)}`;
    return `<path class="riser-bg ${cls}" d="${d}"/><path class="riser flow ${cls}" style="--sp:${flowDur(bps)}s" d="${d}"/>`;
  }
  function pill(d, p, z) {
    const [px, py] = proj(p.x, p.y, z);
    const k = L.fs, txt = [App.nm(d.name), portTxt(d.port)].filter(Boolean).join(" · "), w = (18 + txt.length * 6.6) * k;
    return `<g class="pill" data-id="${esc(d.id)}"><rect x="${(px + 22).toFixed(1)}" y="${(py - 13 * k).toFixed(1)}" rx="${10 * k}" width="${w.toFixed(0)}" height="${22 * k}"/><text x="${(px + 22 + 9 * k).toFixed(1)}" y="${(py + 2 * k).toFixed(1)}">${esc(txt)}</text></g>`;
  }

  function scene(lite) {
    const { floors, W, D: Dp, gapZ, pos } = L;
    CX = W / 2; CY = Dp / 2;
    const zOf = new Map(floors.map((f, i) => [f.id, i * gapZ]));
    const devById = new Map(D.devices.map((d) => [d.id, d]));
    let s = "";
    const [gx, gy] = proj(W / 2, Dp / 2, -20);
    s += `<ellipse class="glow" cx="${gx.toFixed(1)}" cy="${gy.toFixed(1)}" rx="${((W + Dp) * 0.75).toFixed(0)}" ry="${((W + Dp) * 0.3).toFixed(0)}"/>`;
    floors.forEach((f, i) => {
      const z = zOf.get(f.id), devs = (L.byFloor.get(f.id) || []).filter((d) => pos[d.id]);
      s += `<g class="floor${flat === f.id ? " on" : ""}" data-floor="${esc(f.id)}" style="--i:${i}">${slab(f, i, z)}`;
      if (!lite) s += trays(f, z);
      devs.sort((a, b) => depth(pos[a.id].x, pos[a.id].y) - depth(pos[b.id].x, pos[b.id].y));
      devs.forEach((d) => {
        // pendant un quart de tour d'un grand bâtiment : les étages, les switchs et les serveurs seulement
        if (lite && !["switch", "edge", "rack"].includes(kindOf(d))) return;
        s += device(d, pos[d.id], z, lite);
      });
      const more = L.plans[i].more;
      if (more > 0) { const [mx, my] = proj(W - 30, Dp - 16, z); s += `<text class="more" x="${mx.toFixed(1)}" y="${my.toFixed(1)}" text-anchor="end">${esc(t("bd.more", { n: more }))}</text>`; }
      s += "</g>";
    });
    // liaisons entre étages : du switch du dessous au switch de l'étage (colonne montante)
    D.devices.forEach((d) => {
      const up = d.sw && devById.get(d.sw);
      if (!up || !pos[d.id] || !pos[up.id] || up.floor === d.floor || !zOf.has(d.floor) || !zOf.has(up.floor)) return;
      const k = kindOf(d);   // un switch monte vers celui du dessous ; un équipement posé à un autre étage que son switch aussi
      const a = proj(pos[up.id].x, pos[up.id].y, zOf.get(up.floor) + SIZE.switch[2] + 1), b = proj(pos[d.id].x, pos[d.id].y, zOf.get(d.floor) + 1);
      s += riser(a, b, d.alarm === "down" ? "down" : k === "switch" ? "" : "thin", d.bps);
    });
    // Internet, par le pare-feu ; ou l'autre bâtiment par lequel on y passe
    const edge = D.edge && pos[D.edge.id] ? D.edge : null, out = (D.outside || [])[0];
    if (edge || out) {
      const from = edge ? pos[edge.id] : pos[out.switch], fz = zOf.get(edge ? edge.floor : (devById.get(out.switch) || {}).floor);
      const g = globeAt();
      if (from && fz != null) s += riser(proj(from.x, from.y, fz + 14), g, (edge ? D.internet.status === "down" : out.status === "down") ? "down" : "fast", edge ? null : out.bps);
      if (edge) {
        s += `<g class="globe${D.internet.status === "down" ? " down" : ""}"><circle class="g-ball" cx="${g[0].toFixed(1)}" cy="${g[1].toFixed(1)}" r="32"/>
          <ellipse class="g-line" cx="${g[0].toFixed(1)}" cy="${g[1].toFixed(1)}" rx="13" ry="32"/><line class="g-line" x1="${(g[0] - 32).toFixed(1)}" y1="${g[1].toFixed(1)}" x2="${(g[0] + 32).toFixed(1)}" y2="${g[1].toFixed(1)}"/>
          ${lite ? "" : `<circle class="ping" cx="${g[0].toFixed(1)}" cy="${g[1].toFixed(1)}" r="32"/>`}
          <text class="tag" x="${g[0].toFixed(1)}" y="${(g[1] + 44 + 10 * L.fs).toFixed(1)}" text-anchor="middle">${esc(D.internet.latency_ms != null ? t("bd.internetMs", { ms: fmt.ms(D.internet.latency_ms) }) : "Internet")}</text></g>`;
      } else {
        const [x, y] = g, q = (dx, dy) => `${(x + dx).toFixed(1)},${(y + dy).toFixed(1)}`;   // un autre bâtiment, vu de loin
        s += `<g class="other-bld"><polygon class="fl" points="${q(-24, -6)} ${q(0, 6)} ${q(0, 40)} ${q(-24, 28)}"/><polygon class="fr" points="${q(0, 6)} ${q(24, -6)} ${q(24, 28)} ${q(0, 40)}"/>
          <polygon class="ft" points="${q(-24, -6)} ${q(0, -18)} ${q(24, -6)} ${q(0, 6)}"/></g>
          <text class="tag" x="${x.toFixed(1)}" y="${(y + 62).toFixed(1)}" text-anchor="middle">${esc(`${App.nm(out.to)} · ${I18n.name(out.site || "")}`)}</text>`;
      }
    }
    if (!lite) {
      D.devices.filter((d) => d.alarm === "down" && pos[d.id] && zOf.has(d.floor) && d.id !== cardFor).slice(0, 4)
        .forEach((d) => { s += pill(d, pos[d.id], zOf.get(d.floor)); });
    }
    return s;
  }

  // Internet (ou l'autre bâtiment) : en haut à droite du bâtiment à l'écran, jamais posé sur un étage
  function globeAt() {
    const top = (L.floors.length - 1) * L.gapZ, pts = [[0, 0], [L.W, 0], [L.W, L.D], [0, L.D]].map(([x, y]) => proj(x, y, top));
    return [Math.max(...pts.map((p) => p[0])) + 30, Math.min(...pts.map((p) => p[1])) - 40];
  }
  // cadre de l'angle donné (animé quand on tourne) ; un minimum, pour qu'un petit bâtiment reste petit à l'écran
  function frame(deg) {
    const { W, D: Dp, gapZ, floors } = L;
    CX = W / 2; CY = Dp / 2;
    setAngle(deg);
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const top = Math.max(0, floors.length - 1) * gapZ;
    const pts = [[0, 0, -20], [W, 0, -20], [W, Dp, -20], [0, Dp, -20], [0, 0, top + 90], [W, Dp, top + 90], [W, 0, top + 90], [0, Dp, top + 90]];
    for (const p of pts) { const [x, y] = proj(...p); x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    if (D.edge || (D.outside || []).length) { const [gx, gy] = globeAt(); x1 = Math.max(x1, gx + 70); y0 = Math.min(y0, gy - 40); }
    let lx = Infinity;   // étiquettes des étages, à gauche du coin le plus à gauche
    floors.forEach((f, i) => { lx = Math.min(lx, ...[[0, 0], [W, 0], [W, Dp], [0, Dp]].map(([x, y]) => proj(x, y, i * gapZ)[0])); });
    x0 = Math.min(x0, lx - (80 + 8.2 * Math.max(...floors.map((f) => Math.max(levelName(f).length, subText(f).length * 0.8)))) * L.fs);
    x0 -= 30; x1 += 50; y0 -= 60; y1 += 40;
    const w = Math.max(x1 - x0, 880), h = Math.max(y1 - y0, 560);
    return [(x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - h / 2, w, h];
  }
  function setVB(vb) { VB = vb; const el = $("#bld-svg"); if (el) el.setAttribute("viewBox", vb.map((v) => v.toFixed(1)).join(" ")); }

  // ------------------------------------------------------------ dessin et animation d'angle
  let VB = null;
  function paint(lite) {
    const el = $("#bld-svg");
    if (!el || !L) return;
    setAngle(phi);
    el.innerHTML = `<defs><radialGradient id="bld-glow"><stop offset="0" class="glow-in"/><stop offset="1" class="glow-out"/></radialGradient>
      <radialGradient id="bld-red"><stop offset="0" class="hr-in"/><stop offset="1" class="hr-out"/></radialGradient>
      <radialGradient id="bld-amber"><stop offset="0" class="ha-in"/><stop offset="1" class="ha-out"/></radialGradient>
      <radialGradient id="bld-globe" cx=".35" cy=".3"><stop offset="0" class="gl-in"/><stop offset="1" class="gl-out"/></radialGradient></defs>${scene(lite)}`;
    if (!lite) placeCard();
  }
  function draw(first) {
    if (!root || !D) return;
    L = layout(D);
    const el = $("#bld-svg");
    // textes lisibles quelle que soit la taille du bâtiment et de l'écran : on regarde l'échelle à laquelle il est dessiné
    const r = el.getBoundingClientRect(), vb = frame(phi), sc = Math.min(r.width / vb[2], r.height / vb[3]) || 1;
    L.fs = Math.max(1, Math.min(r.width < 600 ? 2.2 : 1.8, 0.95 / sc));
    setVB(frame(phi));
    el.style.setProperty("--fs", L.fs.toFixed(2));
    if (first && fxOn()) { el.classList.add("rise"); setTimeout(() => el.classList.remove("rise"), 1700); }
    pickCard();
    paint(false);
    stats();
    if (flat) drawFlat();
    if (draft && !$("#bld-side").contains(document.activeElement)) panel();   // pas pendant qu'on écrit un nom
  }
  function turn(by) {
    const from = phi, to = phi + by;
    cancelAnimationFrame(anim);
    const done = () => { phi = ((to % 360) + 360) % 360; if (draft) draft.angle = phi; else store.set("bld.angle", phi); paint(false); angleButtons(); };
    if (!fxOn()) { setVB(frame(to)); done(); return; }
    const t0 = performance.now(), dur = 650, big = D.devices.length > 250, v0 = VB, v1 = frame(to);
    $("#bld-card").classList.add("hidden"); $("#bld-lead").innerHTML = "";
    const step = (now) => {
      const k = Math.min(1, (now - t0) / dur), e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
      phi = from + (to - from) * e;
      setVB(v0.map((v, i) => v + (v1[i] - v) * e));
      if (k < 1) { paint(big); anim = requestAnimationFrame(step); } else done();
    };
    anim = requestAnimationFrame(step);
  }

  // ------------------------------------------------------------ la carte du problème principal (comme dans le film)
  function pickCard() {
    const bad = D.devices.filter((d) => d.alarm && L.pos[d.id] && L.byFloor.has(d.floor))
      .sort((a, b) => (a.alarm === "down" ? 0 : 1) - (b.alarm === "down" ? 0 : 1) || (b.since || 0) - (a.since || 0));
    cardFor = bad.length ? bad[0].id : null;
  }
  function placeCard() {
    const card = $("#bld-card");
    if (!card) return;
    const d = cardFor && D.devices.find((x) => x.id === cardFor);
    const el = d && $(`#bld-svg [data-id="${CSS.escape(d.id)}"]`);
    if (!d || !el || flat) { card.classList.add("hidden"); $("#bld-lead").innerHTML = ""; return; }
    const f = D.floors.find((x) => x.id === d.floor) || {}, sw = D.devices.find((x) => x.id === d.sw);
    const down = d.alarm === "down", vm = (d.vms_bad || []).find((v) => ["down", "critical"].includes(v.status));
    const head = ["down", "critical"].includes(d.status) ? (d.since ? t("bd.downSince", { t: fmt.time(d.since) }) : t("bd.downNow"))
      : vm ? t(d.since ? "bd.vmDownSince" : "bd.vmDown", { vm: App.nm(vm.name), t: fmt.time(d.since) }) : (d.summary || LABEL(d));
    const where = [levelName(f), useText(f), sw ? `${App.nm(sw.name)}${d.port ? ` ${portTxt(d.port)}` : ""}` : ""].filter(Boolean).join(" · ");
    card.className = `bld-card ${down ? "down" : "warn"}`;
    card.dataset.id = d.id;
    card.innerHTML = `<div class="bc-h"><span class="dot"></span>${esc(head)}</div><b>${esc(App.nm(d.name))}</b><div class="bc-w">${esc(where)}</div>`;
    const box = root.getBoundingClientRect(), r = el.getBoundingClientRect(), lead = $("#bld-lead");
    if (!r.width || focus || draft) { card.classList.add("hidden"); lead.innerHTML = ""; return; }
    card.classList.remove("hidden");
    const cw = card.offsetWidth, ch = card.offsetHeight, dx = r.left - box.left + r.width / 2, dy = r.top - box.top + Math.min(r.height / 2, 30);
    const narrow = box.width < 760;
    let x = narrow ? 12 : Math.max(dx + 90, box.width - cw - 28), y = narrow ? box.height - ch - 14 : dy - ch / 2 - 40;
    if (!narrow && x + cw > box.width - 12) x = Math.max(12, dx - cw - 90);
    y = Math.max(124, Math.min(box.height - ch - 70, y));
    card.style.left = `${x}px`; card.style.top = `${y}px`;
    const ex = narrow ? dx : x > dx ? x : x + cw, ey = narrow ? y : y + ch / 2;
    lead.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
    lead.innerHTML = `<path d="M${dx.toFixed(1)},${dy.toFixed(1)} L${(narrow ? dx : (dx + ex) / 2).toFixed(1)},${(narrow ? (dy + ey) / 2 : ey).toFixed(1)} L${ex.toFixed(1)},${ey.toFixed(1)}"/><circle cx="${dx.toFixed(1)}" cy="${dy.toFixed(1)}" r="3.5"/>`;
    lead.setAttribute("class", `bld-lead ${card.classList.contains("warn") ? "warn" : ""}`);
  }

  // ------------------------------------------------------------ vue de dessus d'un étage : la vue de tous les jours
  const ICON = { switch: "switch", edge: "shield", rack: "server", nas: "database", desk: "monitor", printer: "printer", ap: "wifi", phone: "phone", camera: "camera", mobile: "mobile", box: "monitor" };
  const FLAT = { switch: [70, 24], edge: [66, 26], rack: [44, 40], nas: [36, 36], desk: [40, 30], printer: [38, 32], ap: [26, 26], phone: [22, 22], camera: [22, 22], mobile: [20, 22], box: [24, 24] };
  function drawFlat() {
    const box = $("#bld-flat");
    const f = L.floors.find((x) => x.id === flat);
    if (!f) { closeFlat(); return; }
    const i = L.floors.indexOf(f), devs = L.byFloor.get(f.id) || [], pos = L.pos, W = L.W, Dp = L.D;
    const all = devs.filter((d) => pos[d.id]), rest = devs.filter((d) => !pos[d.id]);
    let s = `<rect class="fl-floor" x="0" y="0" width="${W.toFixed(0)}" height="${Dp.toFixed(0)}" rx="10"/>`;
    for (let x = 50; x < W; x += 50) s += `<line class="grid" x1="${x}" y1="0" x2="${x}" y2="${Dp.toFixed(0)}"/>`;
    for (let y = 50; y < Dp; y += 50) s += `<line class="grid" x1="0" y1="${y}" x2="${W.toFixed(0)}" y2="${y}"/>`;
    all.forEach((d) => {
      const a = d.sw && pos[d.sw] && (devs.find((x) => x.id === d.sw) || {}).floor === f.id ? pos[d.sw] : null;
      if (a) s += `<path class="fl-cable${d.alarm === "down" ? " down" : ""}" d="M${a.x.toFixed(1)},${a.y.toFixed(1)} H${pos[d.id].x.toFixed(1)} V${pos[d.id].y.toFixed(1)}"/>`;   // en équerre, comme dans un chemin de câbles
    });
    const names = all.length <= 70;
    all.forEach((d) => {
      const k = kindOf(d), [w, h] = FLAT[k], p = pos[d.id];
      s += `<g class="fd k-${k} ${stClass(d)}${draft ? " drag" : ""}" data-id="${esc(d.id)}" transform="translate(${p.x.toFixed(1)},${p.y.toFixed(1)})"><title>${esc([App.nm(d.name), d.ip, portTxt(d.port), LABEL(d)].filter(Boolean).join(" · "))}</title>
        ${d.alarm ? `<circle class="halo ${d.alarm === "down" ? "h-down" : "h-warn"}" r="${(Math.max(w, h) * 0.85).toFixed(0)}"/>` : ""}
        ${k === "ap" ? `<circle class="fd-b" r="13"/>` : `<rect class="fd-b" x="${-w / 2}" y="${-h / 2}" width="${w}" height="${h}" rx="6"/>`}
        <svg x="-8" y="-8" width="16" height="16" viewBox="0 0 24 24" class="fd-i">${App.ICONS[ICON[k]]}</svg>
        ${names || k !== "desk" ? `<text class="fd-n" y="${(h / 2 + 11).toFixed(0)}" text-anchor="middle">${esc(String(App.nm(d.name) || "").slice(0, 18))}</text>` : ""}</g>`;
    });
    const nf = L.floors.length;
    box.innerHTML = `<div class="fl-head floating">
        <button class="sm" data-act="back">${svg("arrow")}<span>${esc(t("bd.whole"))}</span></button>
        <button class="sm" data-act="down" ${i === 0 ? "disabled" : ""} aria-label="${esc(t("bd.below"))}" title="${esc(t("bd.below"))}">▼</button>
        <div class="fl-title"><b>${esc(levelName(f))}</b><span class="muted">${esc(subText(f))}</span></div>
        <button class="sm" data-act="up" ${i === nf - 1 ? "disabled" : ""} aria-label="${esc(t("bd.above"))}" title="${esc(t("bd.above"))}">▲</button></div>
      <svg class="fl-svg" viewBox="-30 -30 ${(W + 60).toFixed(0)} ${(Dp + 70).toFixed(0)}" preserveAspectRatio="xMidYMid meet">${s}</svg>
      ${rest.length ? `<div class="muted fl-rest">${esc(t("bd.more", { n: rest.length }))}</div>` : ""}
      ${draft ? `<div class="fl-hint floating">${esc(t("bd.dragHint"))}</div>` : ""}`;
    $$("[data-act]", box).forEach((b) => b.addEventListener("click", () => {
      const a = b.dataset.act;
      if (a === "back") closeFlat();
      else openFlat(L.floors[i + (a === "up" ? 1 : -1)].id);
    }));
  }
  function openFlat(fid) { flat = fid; root.classList.add("flat"); $("#bld-flat").classList.remove("hidden"); drawFlat(); paint(false); }
  function closeFlat() { flat = null; root.classList.remove("flat"); $("#bld-flat").classList.add("hidden"); $("#bld-flat").innerHTML = ""; paint(false); }

  // glisser un équipement (mode édition, vue de dessus) : sa place est gardée pour toute l'équipe
  function dragStart(e) {
    const g = e.target.closest(".fd.drag");
    if (!g || !draft) return;
    const sv = g.ownerSVGElement, id = g.dataset.id;
    const pt = (ev) => { const m = sv.getScreenCTM().inverse(); const q = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m); return { x: Math.max(8, Math.min(L.W - 8, q.x)), y: Math.max(8, Math.min(L.D - 8, q.y)) }; };
    dragging = { id, moved: false };
    g.setPointerCapture(e.pointerId);
    const move = (ev) => { const q = pt(ev); dragging.moved = true; g.setAttribute("transform", `translate(${q.x.toFixed(1)},${q.y.toFixed(1)})`); dragging.q = q; };
    const up = () => {
      g.removeEventListener("pointermove", move); g.removeEventListener("pointerup", up); g.removeEventListener("pointercancel", up);
      if (dragging.moved && dragging.q) {
        draft.pos[id] = [+(dragging.q.x / L.W).toFixed(4), +(dragging.q.y / L.D).toFixed(4)]; changed();
        setTimeout(() => { dragging = null; }, 0);       // le clic qui suit un glisser n'ouvre rien
      } else dragging = null;
    };
    g.addEventListener("pointermove", move); g.addEventListener("pointerup", up); g.addEventListener("pointercancel", up);
  }

  // ------------------------------------------------------------ un switch : sa face avant, comme l'écran Switchs
  async function openSwitch(id) {
    focus = id;
    placeCard();
    const side = $("#bld-side");
    side.classList.remove("hidden"); side.innerHTML = '<span class="spinner"></span>';
    zoomTo(id);
    let n;
    try { n = await App.api(`api/node?id=${encodeURIComponent(id)}`); } catch (e) { side.innerHTML = esc(t("d.notFound")); return; }
    if (focus !== id) return;
    const sw = n.switch, ports = (sw && sw.ports) || [];
    const named = ports.length >= 4 && ports.every((p) => /\d/.test(p.name));
    const grid = named ? `<div class="ports">${ports.map((p) => {
      const dev = p.devices[0], bad = p.devices.some((x) => ["down", "critical"].includes(x.status));
      const up = p.mac_count > 6 || p.devices.some((x) => ["switch", "network", "firewall", "router"].includes(x.role));
      const cls = dev || p.vms ? `dev${bad ? " bad" : ""}${up ? " uplink" : ""}` : p.up ? "up" : "";
      const tip = `${p.name} : ${p.devices.map((x) => x.name).join(", ") || (p.up ? t("sw.active") : t("sw.free"))}${p.vms ? ` + ${p.vms} VM` : ""}`;
      return `<div class="port ${cls}" title="${esc(tip)}" ${dev ? `data-node="${esc(dev.id)}"` : ""}>${esc((p.name.match(/(\d+)\D*$/) || [, p.name])[1])}</div>`;
    }).join("")}</div>` : `<div class="muted">${esc(t("bd.noPorts"))}</div>`;
    const used = ports.filter((p) => p.devices.length).length;
    side.innerHTML = `<div class="bs-h"><div class="tile-ic" style="--c:var(--${esc(n.status)})">${roleIcon(n.role)}</div>
        <div><h3>${esc(App.nm(n.name))}</h3><div class="muted"><span class="mono">${esc(n.ip || "")}</span>${n.brand ? ` · ${esc(n.brand)}` : ""}</div></div>
        <button class="sm bs-x" data-act="close" aria-label="${esc(t("close"))}">✕</button></div>
      <h4>${esc(t("bd.faceplate"))}${ports.length ? ` · ${esc(t("bd.usedPorts", { u: used, n: ports.length }))}` : ""}</h4>${grid}
      <div class="legend"><span><i class="sq" style="--c:var(--info)"></i>${t("sw.legDev")}</span><span><i class="sq" style="--c:var(--magenta)"></i>${t("sw.legUp")}</span><span><i class="sq" style="--c:var(--up)"></i>${t("sw.legActive")}</span></div>
      <div class="d-actions"><button data-act="sheet">${esc(t("bd.openSheet"))}</button></div>`;
    $$("[data-node]", side).forEach((el) => el.addEventListener("click", () => App.openNode(el.dataset.node)));
    $("[data-act=close]", side).addEventListener("click", closeSide);
    $("[data-act=sheet]", side).addEventListener("click", () => App.openNode(id));
  }
  function closeSide() { focus = null; $("#bld-side").classList.add("hidden"); zoomTo(null); }
  function zoomTo(id) {
    const el = $("#bld-svg");
    if (!el || !VB) return;
    let target = VB;
    if (id && L.pos[id]) {
      const d = D.devices.find((x) => x.id === id), zi = L.floors.findIndex((f) => f.id === d.floor);
      setAngle(phi); CX = L.W / 2; CY = L.D / 2;
      const [x, y] = proj(L.pos[id].x, L.pos[id].y, zi * L.gapZ);
      const w = VB[2] / 2.1, h = VB[3] / 2.1;
      target = [x - w * 0.42, y - h / 2, w, h];
    }
    const from = (el.getAttribute("viewBox") || "").split(" ").map(Number);
    if (!id) target = frame(phi);
    if (!fxOn() || from.length !== 4) { el.setAttribute("viewBox", target.map((v) => v.toFixed(1)).join(" ")); return; }
    const t0 = performance.now();
    const step = (now) => {
      const k = Math.min(1, (now - t0) / 550), e = 1 - Math.pow(1 - k, 3);
      el.setAttribute("viewBox", from.map((v, i) => (v + (target[i] - v) * e).toFixed(1)).join(" "));
      if (!id && k >= 1) VB = target;
      if (k < 1) requestAnimationFrame(step); else placeCard();
    };
    requestAnimationFrame(step);
  }

  // ------------------------------------------------------------ mode édition : l'assistant
  function startEdit() {
    draft = { floors: D.floors.map((f) => ({ id: f.id, name: f.name, use: f.use, kind: f.kind, level: f.level, switches: [...f.switches], nets: [...f.nets], infra: !!f.infra })),
      place: Object.assign({}, D.place || {}), pos: Object.assign({}, D.pos || {}), angle: phi };
    root.classList.add("editing");
    editLabel();
    placeCard();
    panel();
    if (flat) drawFlat();
  }
  function stopEdit() { clearTimeout(previewT); draft = null; root.classList.remove("editing"); $("#bld-move").classList.add("hidden"); editLabel(); closeSide(); sig = ""; App.refresh(false); }
  function editLabel() { const b = $("#bld-edit span"); if (b) b.textContent = t(draft ? "bd.editing" : "bd.edit"); $("#bld-edit").classList.toggle("on", !!draft); }
  function newId() { let i = 0; while (draft.floors.some((f) => f.id === `f${i}`)) i++; return `f${i}`; }
  function changed() {
    clearTimeout(previewT);
    previewT = setTimeout(async () => {
      if (!draft) return;                              // enregistré ou annulé entre-temps
      try {
        const v = await App.post("api/building", Object.assign({ site: D.site, preview: true }, draft));
        if (!draft) return;
        D = Object.assign(v, { place: draft.place });
        draw(false);
      } catch (e) { if (draft) App.toast(t("bd.saveErr")); }
    }, 180);
  }
  function panel() {
    const side = $("#bld-side");
    side.classList.remove("hidden");
    const floors = [...draft.floors].sort((a, b) => b.level - a.level);
    const devs = new Map(D.devices.map((d) => [d.id, d]));
    const switches = D.devices.filter((d) => kindOf(d) === "switch").sort(natural);
    const served = (sid) => D.devices.filter((d) => d.sw === sid && kindOf(d) !== "switch").length;
    const floorOf = (sid) => (draft.floors.find((f) => f.switches.includes(sid)) || {}).id || "";
    const opt = (sel) => [`<option value="">${esc(t("bd.noFloor"))}</option>`, ...floors.map((f) => `<option value="${esc(f.id)}" ${f.id === sel ? "selected" : ""}>${esc(levelName(f))}${f.name ? "" : useText(f) ? ` · ${esc(useText(f))}` : ""}</option>`)].join("");
    const pend = (D.pending || []).map((id) => devs.get(id)).filter(Boolean);
    const loose = D.nets.filter((net) => D.devices.some((d) => !d.sw && d.ip && d.cat !== "servers" && !EDGE.has(d.role) && kindOf(d) !== "switch" && netHas(net, d.ip)));
    const counts = new Map(D.floors.map((f) => [f.id, f.count || {}]));
    const placed = Object.keys(draft.place).map((id) => devs.get(id)).filter(Boolean);
    side.innerHTML = `<div class="bs-h"><div class="tile-ic" style="--c:var(--violet)">${App.icon("building")}</div><div><h3>${esc(t("bd.editTitle", { b: I18n.name(D.site) }))}</h3><div class="muted">${esc(t("bd.editHint"))}</div></div></div>
      ${pend.length ? `<div class="bs-pending">${pend.map((d) => `<label>${esc(t("bd.pending", { name: App.nm(d.name), n: served(d.id) }))}<select data-sw="${esc(d.id)}">${opt("")}</select></label>`).join("")}</div>` : ""}
      <h4>${esc(t("bd.floors"))}</h4>
      <div class="bs-floors">${floors.map((f, i) => `<div class="bs-floor" data-f="${esc(f.id)}">
          <div class="bs-lv"><button class="sm" data-act="up" ${i === 0 ? "disabled" : ""} aria-label="${esc(t("bd.moveUp"))}" title="${esc(t("bd.moveUp"))}">▲</button><button class="sm" data-act="down" ${i === floors.length - 1 ? "disabled" : ""} aria-label="${esc(t("bd.moveDown"))}" title="${esc(t("bd.moveDown"))}">▼</button></div>
          <div class="bs-in"><input data-k="name" maxlength="40" value="${esc(f.name || "")}" placeholder="${esc(levelName(Object.assign({}, f, { name: null })))}" aria-label="${esc(t("bd.name"))}">
            <input data-k="use" maxlength="40" value="${esc(f.use || "")}" placeholder="${esc(useText(Object.assign({}, f, { use: null })) || t("bd.usePh"))}" aria-label="${esc(t("bd.use"))}">
            <span class="muted">${esc(countText(Object.assign({}, f, { count: counts.get(f.id) })))}</span></div>
          <button class="sm" data-act="rm" ${draft.floors.length < 2 ? "disabled" : ""} aria-label="${esc(t("bd.remove"))}" title="${esc(t("bd.remove"))}">✕</button></div>`).join("")}</div>
      <button class="sm" data-act="add">+ ${esc(t("bd.add"))}</button>
      ${switches.length ? `<h4>${esc(t("bd.switches"))}</h4><div class="bs-list">${switches.map((d) => `<label><span>${App.lamp(d.status)}<span class="bs-nm"><b>${esc(App.nm(d.name))}</b><small class="muted">${esc(t("bd.devices", { n: served(d.id) }))}</small></span></span><select data-sw="${esc(d.id)}">${opt(floorOf(d.id))}</select></label>`).join("")}</div>` : ""}
      ${loose.length ? `<h4>${esc(t("bd.nets"))}</h4><div class="bs-list">${loose.map((net) => `<label><span class="mono">${esc(net)}</span><select data-net="${esc(net)}">${opt((draft.floors.find((f) => f.nets.includes(net)) || {}).id || "")}</select></label>`).join("")}</div>` : ""}
      ${placed.length ? `<h4>${esc(t("bd.placed"))}</h4><div class="bs-list">${placed.map((d) => `<label><span>${esc(App.nm(d.name))}</span><select data-dev="${esc(d.id)}"><option value="">${esc(t("bd.follow"))}</option>${floors.map((f) => `<option value="${esc(f.id)}" ${draft.place[d.id] === f.id ? "selected" : ""}>${esc(levelName(f))}</option>`).join("")}</select></label>`).join("")}</div>` : ""}
      <h4>${esc(t("bd.angle"))}</h4><div class="bs-angle">${[0, 90, 180, 270].map((a) => `<button class="sm ${Math.round(phi) % 360 === a ? "on" : ""}" data-angle="${a}">${a}°</button>`).join("")}<span class="muted">${esc(t("bd.angleHint"))}</span></div>
      <div class="bs-foot"><button class="sm" data-act="auto">${esc(t("bd.auto"))}</button><span></span><button class="sm" data-act="cancel">${esc(t("bd.cancel"))}</button><button class="primary" data-act="save">${esc(t("bd.save"))}</button>
        ${D.saved ? `<button class="link bs-reset" data-act="reset">${esc(t("bd.reset"))}</button>` : ""}</div>`;
    App.hydrateIcons(side);
    const relevel = (list) => list.forEach((f, i) => { f.level = base + (list.length - 1 - i); });
    const base = Math.min(...draft.floors.map((f) => f.level));
    $$("[data-f]", side).forEach((row) => {
      const f = draft.floors.find((x) => x.id === row.dataset.f);
      $$("input", row).forEach((inp) => inp.addEventListener("change", () => { f[inp.dataset.k] = inp.value.trim() || null; changed(); }));
      $$("[data-act]", row).forEach((b) => b.addEventListener("click", () => {
        const list = [...draft.floors].sort((a, c) => c.level - a.level), i = list.indexOf(f);
        if (b.dataset.act === "up" && i > 0) { [list[i - 1], list[i]] = [list[i], list[i - 1]]; relevel(list); }
        if (b.dataset.act === "down" && i < list.length - 1) { [list[i + 1], list[i]] = [list[i], list[i + 1]]; relevel(list); }
        if (b.dataset.act === "rm") {
          const near = list[i + 1] || list[i - 1];
          near.switches.push(...f.switches); near.nets.push(...f.nets); near.infra = near.infra || f.infra;
          Object.keys(draft.place).forEach((k) => { if (draft.place[k] === f.id) draft.place[k] = near.id; });
          draft.floors = draft.floors.filter((x) => x !== f); relevel([...draft.floors].sort((a, c) => c.level - a.level));
        }
        panel(); changed();
      }));
    });
    $$("select[data-sw]", side).forEach((s) => s.addEventListener("change", () => {
      draft.floors.forEach((f) => { f.switches = f.switches.filter((x) => x !== s.dataset.sw); });
      const f = draft.floors.find((x) => x.id === s.value); if (f) f.switches.push(s.dataset.sw);
      changed();
    }));
    $$("select[data-net]", side).forEach((s) => s.addEventListener("change", () => {
      draft.floors.forEach((f) => { f.nets = f.nets.filter((x) => x !== s.dataset.net); });
      const f = draft.floors.find((x) => x.id === s.value); if (f) f.nets.push(s.dataset.net);
      changed();
    }));
    $$("select[data-dev]", side).forEach((s) => s.addEventListener("change", () => { if (s.value) draft.place[s.dataset.dev] = s.value; else delete draft.place[s.dataset.dev]; panel(); changed(); }));
    $$("[data-angle]", side).forEach((b) => b.addEventListener("click", () => { const a = +b.dataset.angle; let d = a - (phi % 360); if (d > 180) d -= 360; if (d < -180) d += 360; turn(d); setTimeout(panel, 700); }));
    $("[data-act=add]", side).addEventListener("click", () => {
      const top = Math.max(...draft.floors.map((f) => f.level));
      draft.floors.push({ id: newId(), name: null, use: null, kind: "offices", level: top + 1, switches: [], nets: [], infra: false });
      panel(); changed();
    });
    $("[data-act=auto]", side).addEventListener("click", () => {
      draft.floors = (D.proposal || []).map((f) => Object.assign({}, f, { switches: [...f.switches], nets: [...f.nets] }));
      draft.place = {}; draft.pos = {};
      panel(); changed();
    });
    $("[data-act=cancel]", side).addEventListener("click", stopEdit);
    $("[data-act=save]", side).addEventListener("click", save);
    const r = $("[data-act=reset]", side);
    if (r) r.addEventListener("click", async () => {
      try { D = await App.post("api/building", { site: D.site, reset: true }); App.toast(t("bd.resetDone")); } catch (e) { App.toast(t("bd.saveErr")); }
      draft = null; root.classList.remove("editing"); editLabel(); closeSide(); sig = ""; draw(false);
    });
  }
  function netHas(net, ip) {
    const m = /^(\d+\.\d+\.\d+\.\d+)\/(\d+)$/.exec(net || "");
    if (!m || !/^\d+\.\d+\.\d+\.\d+$/.test(ip || "")) return false;
    const toN = (a) => a.split(".").reduce((x, o) => x * 256 + Number(o), 0), size = 2 ** (32 - Math.min(32, +m[2]));
    return Math.floor(toN(ip) / size) === Math.floor(toN(m[1]) / size);
  }
  async function save() {
    if (busy) return;
    busy = true;
    clearTimeout(previewT);                            // un nom tapé puis « Enregistrer » : l'aperçu en attente n'a plus lieu d'être
    try {
      D = await App.post("api/building", Object.assign({ site: D.site }, draft, { angle: ((Math.round(phi) % 360) + 360) % 360 }));
      draft = null; root.classList.remove("editing"); editLabel(); closeSide(); sig = ""; phi = D.angle; store.set("bld.angle", null);
      App.toast(t("bd.saved")); draw(false);
    } catch (e) { App.toast(`${t("bd.saveErr")}${e && e.message ? ` (${e.message})` : ""}`); }
    busy = false;
  }
  // un équipement déplacé à la main (mode édition) : vers quel étage ?
  function moveMenu(d, at) {
    const m = $("#bld-move");
    const floors = [...draft.floors].sort((a, b) => b.level - a.level);
    m.innerHTML = `<b>${esc(App.nm(d.name))}</b><label>${esc(t("bd.floor"))} <select>${floors.map((f) => `<option value="${esc(f.id)}" ${d.floor === f.id ? "selected" : ""}>${esc(levelName(f))}</option>`).join("")}</select></label>
      ${draft.place[d.id] ? `<button class="sm" data-act="follow">${esc(t("bd.follow"))}</button>` : ""}<button class="sm" data-act="sheet">${esc(t("bd.openSheet"))}</button>`;
    const box = root.getBoundingClientRect();
    m.style.left = `${Math.min(box.width - 240, Math.max(10, at.clientX - box.left + 10))}px`; m.style.top = `${Math.max(60, at.clientY - box.top + 10)}px`;
    m.classList.remove("hidden");
    $("select", m).addEventListener("change", (e) => { draft.place[d.id] = e.target.value; m.classList.add("hidden"); panel(); changed(); });
    const f = $("[data-act=follow]", m);
    if (f) f.addEventListener("click", () => { delete draft.place[d.id]; m.classList.add("hidden"); panel(); changed(); });
    $("[data-act=sheet]", m).addEventListener("click", () => { m.classList.add("hidden"); App.openNode(d.id); });
  }

  // ------------------------------------------------------------ cadre de la vue
  function stats() {
    const devs = D.devices.length, postes = D.devices.filter((d) => d.cat === "workstations").length;
    const down = D.devices.filter((d) => d.alarm === "down").length, warn = D.devices.filter((d) => d.alarm === "warning").length;
    const el = $("#bld-stats");
    el.innerHTML = `<span><b>${D.floors.length}</b> <span class="muted">${esc(t("bd.floorsWord", { n: D.floors.length }))}</span></span>
      <span><b>${devs}</b> <span class="muted">${esc(t("tp.devices"))}</span></span><span><b>${postes}</b> <span class="muted">${esc(t("bd.postesWord", { n: postes }))}</span></span>
      ${down ? `<span style="color:var(--down)"><b>${down}</b> ${esc(t("tp.down"))}</span>` : ""}${warn ? `<span style="color:var(--warning)"><b>${warn}</b> ${esc(t("bd.warnWord", { n: warn }))}</span>` : ""}
      ${(D.unplaced || []).length ? `<button class="sm warnb" data-act="unplaced">${esc(t("bd.unplaced", { n: D.unplaced.length }))}</button>` : ""}`;
    const u = $("[data-act=unplaced]", el);
    if (u) u.addEventListener("click", () => { if (!draft) startEdit(); });
    const picker = $("#bld-sites");
    const bl = D.buildings || [];
    picker.classList.toggle("hidden", bl.length < 2);
    picker.innerHTML = bl.map((b) => `<button class="sm ${b.name === D.site ? "on" : ""}" data-site="${esc(b.name)}" title="${esc(t("bd.siteTip", { d: b.devices, p: b.postes }))}">${esc(I18n.name(b.name))}<span class="muted"> · ${esc(t("bd.postes", { n: b.postes }))}</span></button>`).join("");
    $$("[data-site]", picker).forEach((b) => b.addEventListener("click", () => {
      if (draft) return;
      const seg = $(`#site-seg button[data-site="${CSS.escape(b.dataset.site)}"]`);
      site = b.dataset.site; flat = null;
      if (App.state.site && seg) seg.click(); else App.refresh(true);
    }));
    angleButtons();
  }
  function angleButtons() { const b = $("#bld-angle"); if (b) b.textContent = `${((Math.round(phi) % 360) + 360) % 360}°`; }

  function build(container) {
    container.innerHTML = `
      <div class="bld" id="bld">
        <svg id="bld-svg" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(t("bd.aria"))}"></svg>
        <div id="bld-flat" class="hidden"></div>
        <svg class="bld-lead" id="bld-lead" aria-hidden="true"></svg>
        <div class="bld-card hidden" id="bld-card" role="button" tabindex="0"></div>
        <div class="bld-move floating hidden" id="bld-move"></div>
        <div class="topo-bar">
          <div class="floating">${Topo.switcher("building")}</div>
          <div class="floating bld-sites hidden" id="bld-sites"></div>
          <div class="floating"><button class="sm" id="bld-left" aria-label="${esc(t("bd.rotL"))}" title="${esc(t("bd.rotL"))}">⟲</button><span class="mono muted" id="bld-angle">0°</span><button class="sm" id="bld-right" aria-label="${esc(t("bd.rotR"))}" title="${esc(t("bd.rotR"))}">⟳</button>
            <button class="sm" id="bld-edit">${svg("hand")}<span>${esc(t("bd.edit"))}</span></button></div>
          <div class="floating topo-stats" id="bld-stats"></div>
        </div>
        <aside class="bld-side hidden" id="bld-side" aria-live="polite"></aside>
        <div class="floating topo-legend">
          <span>${App.lamp("down")}${esc(t("status.down"))}</span><span>${App.lamp("warning")}${esc(t("status.warning"))}</span><span>${App.lamp("absent")}${esc(t("tp.legAbsent"))}</span>
          <span><i class="ln"></i>${esc(t("bd.legFlow"))}</span><span class="dim">${esc(t("bd.hint"))}</span>
        </div>
      </div>`;
    root = $("#bld");
    $("#bld-left").addEventListener("click", () => turn(-90));
    $("#bld-right").addEventListener("click", () => turn(90));
    $("#bld-edit").addEventListener("click", () => (draft ? stopEdit() : startEdit()));
    $("#bld-card").addEventListener("click", () => cardFor && App.openNode(cardFor));
    $("#bld-card").addEventListener("keydown", (e) => { if (e.key === "Enter" && cardFor) App.openNode(cardFor); });
    $("#bld-svg").addEventListener("click", (e) => {
      const dev = e.target.closest("[data-id]"), fl = e.target.closest("[data-floor]");
      if (dev) {
        const d = D.devices.find((x) => x.id === dev.dataset.id);
        if (!d) return;
        if (draft) moveMenu(d, e);
        else if (kindOf(d) === "switch") openSwitch(d.id);
        else App.openNode(d.id);
      } else if (fl) openFlat(fl.dataset.floor);   // en mode édition aussi : on y glisse les équipements
    });
    $("#bld-flat").addEventListener("pointerdown", dragStart);
    $("#bld-flat").addEventListener("click", (e) => {
      const g = e.target.closest(".fd");
      if (!g || dragging) return;
      const d = D.devices.find((x) => x.id === g.dataset.id);
      if (!d) return;
      if (draft) moveMenu(d, e); else if (kindOf(d) === "switch") openSwitch(d.id); else App.openNode(d.id);
    });
    ro.disconnect(); ro.observe(root);
  }
  const ro = new ResizeObserver(() => { if (root && L) placeCard(); });
  document.addEventListener("mousedown", (e) => { const m = $("#bld-move"); if (m && !m.contains(e.target) && !e.target.closest(".dev,.fd")) m.classList.add("hidden"); });

  async function render(container, first) {
    if (first || !root || !document.getElementById("bld")) { build(container); sig = ""; draft = null; flat = null; focus = null; }
    if (draft) return;                                   // en cours de modification : le brouillon reste à l'écran
    const want = App.state.site || site;
    const d = await App.api(`api/building${want ? `?site=${encodeURIComponent(want)}` : ""}`);
    if (draft) return;
    site = d.site || "";
    $("#page-sub").textContent = d.site ? `${App.words().one}${I18n.lang === "fr" ? " : " : ": "}${I18n.name(d.site)} · ${t("bd.beta")}` : t("bd.beta");
    if (!d.floors.length) {
      D = d; L = null;
      $("#bld-svg").innerHTML = "";
      $("#bld-stats").innerHTML = "";
      $("#bld-side").classList.remove("hidden");
      $("#bld-side").innerHTML = `<div class="bs-h"><div class="tile-ic" style="--c:var(--violet)">${App.icon("building")}</div><div><h3>${esc(t("bd.emptyT"))}</h3><div class="muted">${esc(t("bd.empty"))}</div></div></div>`;
      App.hydrateIcons($("#bld-side"));
      return;
    }
    const load = {};   // trafic par étage, à la dizaine près : la vitesse change quand le trafic change vraiment
    d.devices.forEach((x) => { load[x.floor] = (load[x.floor] || 0) + (x.bps || 0); });
    const s = JSON.stringify([d.site, d.floors, d.devices.map((x) => [x.id, x.floor, x.status, x.alarm, (x.vms_bad || []).length]), d.pos, d.angle, d.saved,
      Object.values(load).map((v) => Math.round(Math.log10(v + 1))), I18n.lang, document.documentElement.dataset.theme]);
    if (s === sig && !first) return;
    const firstDraw = !L || first;
    sig = s; D = d;
    if (phi == null || (d.saved && store.get("bld.angle", null) == null)) phi = d.angle || 0;
    if (focus && !d.devices.some((x) => x.id === focus)) closeSide();
    if (!focus) $("#bld-side").classList.add("hidden");
    draw(firstDraw);
    if (flat && !d.floors.some((f) => f.id === flat)) closeFlat();
  }
  function leave() { cancelAnimationFrame(anim); clearTimeout(previewT); ro.disconnect(); root = null; D = null; L = null; draft = null; flat = null; focus = null; sig = ""; }

  // écran mural (mode télé) : le bâtiment seul, à l'angle choisi par l'équipe, sans boutons ni édition
  function wall(container, d) {
    if (!container) return;
    if (!root || root.parentNode !== container) {
      container.innerHTML = `<div class="bld bld-tv" id="bld"><svg id="bld-svg" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(t("bd.aria"))}"></svg>
        <svg class="bld-lead" id="bld-lead" aria-hidden="true"></svg><div class="bld-card hidden" id="bld-card"></div>
        <div class="hidden"><div id="bld-flat"></div><div id="bld-move"></div><div id="bld-side"></div><div id="bld-stats"></div><div id="bld-sites"></div><span id="bld-angle"></span></div></div>`;
      root = $("#bld"); sig = ""; draft = null; flat = null; focus = null;
      ro.disconnect(); ro.observe(root);
    }
    if (!d || !d.floors.length) return;
    const first = !L;
    D = d; phi = d.angle || 0;
    draw(first);
  }

  App.onRestyle(() => { sig = ""; });
  return { render, leave, levelName, wall };
})();
