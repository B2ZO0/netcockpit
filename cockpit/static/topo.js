/* Topologie : arbre Internet → passerelle → sites → réseaux → switchs → équipements → VM, plus la mini-carte de la vue d'ensemble */
"use strict";
const Topo = (() => {
  const { COLORS, esc, $, iconUri, fmt, store } = App;
  const MINOR = new Set(["workstations", "phones", "printers", "mobile", "other", "cameras"]);
  const INFRA = new Set(["internet", "isp", "firewall", "gateway", "router", "site", "subnet", "switch", "network", "esxi", "hypervisor", "dc", "wifi"]);
  const ORDER = { internet: 0, isp: 1, firewall: 2, router: 2, gateway: 2, site: 3, subnet: 4, switch: 5, network: 6, wifi: 7, esxi: 8,
    hypervisor: 8, dc: 9, server: 10, nas: 11, vm: 12, linux: 13, windows: 14, group: 20 };
  const opts = Object.assign({ group: true, vms: true, problems: false, ips: true }, store.get("topo", {}));
  const expanded = new Set();
  let cy = null, data = null, sig = "", blinkTimer = null, shown = null;
  let closeMenu = null;
  const tools = typeof Explore !== "undefined" && !!Explore.mount;

  // ------------------------------------------------------------ la carte ou le bâtiment (bêta) : le choix est gardé
  function viewMode() {
    const q = new URLSearchParams(location.hash.split("?")[1] || "").get("view");
    return q === "building" || q === "map" ? q : opts.view === "building" ? "building" : "map";
  }
  function switcher(cur) {
    return `<div class="seg tview" role="tablist" aria-label="${esc(t("bd.views"))}">${["map", "building"].map((v) =>
      `<button type="button" role="tab" data-tview="${v}" class="${v === cur ? "on" : ""}" aria-selected="${v === cur}">${esc(t(v === "map" ? "bd.map" : "bd.tab"))}${v === "building" ? `<sup class="beta">${esc(t("bd.beta"))}</sup>` : ""}</button>`).join("")}</div>`;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-tview]");
    if (!b || b.classList.contains("on")) return;
    opts.view = b.dataset.tview; store.set("topo", opts);
    history.replaceState(null, "", `#/topology${opts.view === "building" ? "?view=building" : ""}`);
    App.refresh(true);
  });
  let mini = null;

  const nodeColor = (n) => (n.role === "subnet" ? COLORS.net : n.role === "site" ? COLORS.magenta : (COLORS[n.status] || COLORS.unknown));
  const nodeIcon = (n) => iconUri(n.role === "group" ? n.icon_role : n.role, n.role === "subnet" ? COLORS.net : n.role === "site" ? COLORS.magenta : COLORS.text);

  // ------------------------------------------------------------ styles (recalculés à chaque changement de thème)
  function styles() {
    const C = COLORS;
    return [
      { selector: "node", style: {
        width: 46, height: 46, "background-color": C.surface, "border-width": 3, "border-color": "data(color)",
        "background-image": "data(icon)", "background-width": "54%", "background-height": "54%",
        label: "data(label)", "text-wrap": "wrap", "text-max-width": 150, color: C.text, "font-size": 11.5,
        "font-family": "B612, sans-serif", "text-valign": "bottom", "text-margin-y": 7, "line-height": 1.25,
        "text-background-color": C.bg, "text-background-opacity": 0.85, "text-background-padding": 2, "text-background-shape": "roundrectangle" } },
      { selector: 'node[role="internet"]', style: { width: 74, height: 74, "font-size": 14, "font-weight": 700, "border-color": C.magenta } },
      { selector: 'node[role="isp"], node[role="firewall"], node[role="gateway"], node[role="router"]', style: { width: 60, height: 60, "font-weight": 700, "font-size": 12.5 } },
      { selector: 'node[role="site"]', style: { shape: "round-rectangle", width: 190, height: 52, "background-color": C.raised, "border-width": 2,
        label: "data(label)", "font-size": 14, "font-weight": 700, "text-valign": "center", "text-halign": "center", "text-margin-y": 0, "text-margin-x": 16,
        "background-position-x": "14px", "background-width": 22, "background-height": 22, "text-background-opacity": 0 } },
      { selector: 'node[role="subnet"]', style: { shape: "round-rectangle", width: 180, height: 44, "background-color": C.raised, "border-width": 2,
        "font-size": 12.5, "font-weight": 700, "text-valign": "center", "text-halign": "center", "text-margin-y": 0, "text-margin-x": 14,
        "background-position-x": "12px", "background-width": 20, "background-height": 20, "text-background-opacity": 0 } },
      { selector: 'node[role="switch"], node[role="network"], node[role="esxi"], node[role="hypervisor"]', style: { shape: "round-rectangle", width: 58, height: 50, "font-weight": 700 } },
      { selector: 'node[role="vm"]', style: { width: 36, height: 36, "font-size": 10.5, "border-width": 2.5 } },
      { selector: 'node[role="group"]', style: { shape: "round-rectangle", width: 150, height: 40, "border-style": "dashed",
        "border-width": 2, "text-valign": "center", "text-halign": "center", "text-margin-y": 0, "text-margin-x": 14, "font-size": 11.5,
        "background-position-x": "12px", "background-width": 18, "background-height": 18, "text-background-opacity": 0 } },
      { selector: "node.minor", style: { width: 32, height: 32, "font-size": 10, "border-width": 2 } },
      { selector: 'node[status="absent"], node[status="off"]', style: { opacity: 0.55, "border-style": "dashed" } },
      { selector: "node.problem", style: { "border-width": 5, color: C.down, "z-index": 10 } },
      { selector: "node.problem.blink", style: { "border-width": 12, "border-opacity": 0.45 } },
      { selector: "node:selected, node.hl", style: { "overlay-color": C.magenta, "overlay-opacity": 0.18, "overlay-padding": 9 } },
      { selector: "edge", style: { width: 1.6, "line-color": C.line2, "curve-style": "taxi", "taxi-direction": "downward", "taxi-turn": 34,
        "target-label": "data(label)", "target-text-offset": 30, "font-size": 9.5, "font-family": "B612 Mono, monospace", color: C.violet, "text-background-color": C.bg,      /* près de l'équipement : au milieu, les prises d'un même switch s'écrivaient l'une sur l'autre */
        "text-background-opacity": 0.9, "text-background-padding": 2, "text-opacity": 0, "source-endpoint": "outside-to-node", "target-endpoint": "outside-to-node" } },
      { selector: 'edge[kind="route"]', style: { width: 4, "line-color": C.magenta, "curve-style": "bezier" } },
      { selector: 'edge[kind="site"]', style: { width: 3, "line-color": C.violet } },
      { selector: 'edge[kind="switch"]', style: { width: 2.6, "line-color": C.violet, "line-opacity": 0.75 } },
      { selector: 'edge[kind="lan"]', style: { "line-style": "dashed", "line-dash-pattern": [4, 4], "line-color": C.line2 } },
      { selector: 'edge[kind="wifi"]', style: { width: 1.6, "line-style": "dotted", "line-color": C.violet, "line-opacity": 0.75 } },
      { selector: 'edge[kind="vm"]', style: { width: 1.2, "line-color": C.line2 } },
      { selector: 'edge[kind="extra"]', style: { "line-style": "dotted", "line-color": C.violet, "curve-style": "bezier" } },
      { selector: "edge.flow", style: { "line-style": "dashed", "line-dash-pattern": [16, 6] } },
      { selector: 'edge[kind="route"].flow', style: { "line-dash-pattern": [18, 5] } },
      { selector: 'edge[status="down"]', style: { "line-color": C.down, "line-style": "dashed", width: 2.6 } },
      { selector: "edge.lbl", style: { "text-opacity": 1 } },
      { selector: ".faded", style: { opacity: 0.12 } },
      // les outils de la carte (explore.js) : la route allumée, l'équipement qu'on fait tomber
      { selector: "node.trail", style: { "overlay-color": C.magenta, "overlay-opacity": 0.16, "overlay-padding": 9, "z-index": 12 } },
      { selector: "edge.trail", style: { width: 5, "line-color": C.magenta, "line-opacity": 1, "text-opacity": 0, "z-index": 11 } },
      { selector: "edge.trail.flow", style: { "line-dash-pattern": [14, 6] } },
      { selector: "node.cause", style: { "border-width": 7, "border-color": C.down, "overlay-color": C.down, "overlay-opacity": 0.28, "overlay-padding": 16, "z-index": 13 } },
    ];
  }
  App.onRestyle(() => {
    [cy, mini].forEach((c) => {
      if (!c) return;
      c.style(c === mini ? miniStyles(miniLast) : styles());
      c.nodes().forEach((n) => { const d = n.data("_n"); if (d) n.data({ color: nodeColor(d), icon: nodeIcon(d) }); });
      flow(c);
    });
  });

  // ------------------------------------------------------------ le trafic qui circule sur les liens (style Nouveau, effets activés)
  // Plus le lien est chargé (débit du port de switch lu en SNMP), plus ça file. Sans mesure : vitesse calme selon le type de lien.
  const FLOW_KINDS = new Set(["route", "site", "switch", "extra"]);
  const flows = new Map();
  const flowOn = () => typeof Look !== "undefined" && Look.fx() && document.documentElement.dataset.style === "new";
  function speed(e) {
    const b = e.data("bps");
    if (b > 0) return 12 + Math.min(100, Math.max(0, Math.log10(b) - 3) * 17);   // 1 kb/s : 12 px/s … 1 Gb/s : 114 px/s
    return e.data("kind") === "route" ? 34 : 20;
  }
  function flow(c) {
    if (!c || c.destroyed()) return;
    const on = flowOn();
    c.batch(() => c.edges().forEach((e) => e.toggleClass("flow", on && e.data("status") !== "down" && (FLOW_KINDS.has(e.data("kind")) || e.data("bps") > 0))));
    if (!on || flows.has(c)) return;
    const t0 = performance.now(); let last = 0;
    const tick = (now) => {
      if (c.destroyed() || !flowOn()) { flows.delete(c); return; }
      flows.set(c, requestAnimationFrame(tick));
      if (now - last < 40 || document.hidden) return;
      last = now;
      const sec = (now - t0) / 1000;
      c.batch(() => c.edges(".flow").forEach((e) => e.style("line-dash-offset", (e.data("rev") ? 1 : -1) * ((sec * (e.hasClass("trail") ? 70 : speed(e))) % 2200))));
    };
    flows.set(c, requestAnimationFrame(tick));
  }

  function build(container) {
    container.innerHTML = `
      <div id="topo"></div>
      <div class="topo-bar">
        <div class="floating">${switcher("map")}</div>
        <div class="floating">
          <label><input type="checkbox" id="o-group"> ${t("tp.group")}</label>
          <label><input type="checkbox" id="o-vms"> ${t("tp.vms")}</label>
          <label><input type="checkbox" id="o-ips"> ${t("tp.ips")}</label>
          <label><input type="checkbox" id="o-problems"> ${t("tp.problems")}</label>
        </div>
        <div class="floating"><button class="sm" id="o-fit">${t("tp.fit")}</button><span class="menu-wrap"><button class="sm" id="o-export" aria-haspopup="true" aria-expanded="false">${t("tp.export")} ▾</button><div class="menu hidden" id="o-menu" role="menu">
          ${[["print", "tp.print", "tp.printHint"], ["svg", "tp.svg", "tp.svgHint"], ["drawio", "tp.drawio", "tp.drawioHint"], ["png", "tp.png", "tp.pngHint"]].map(([k, a, b]) => `<button type="button" role="menuitem" id="o-${k}"><b>${t(a)}</b><small>${esc(t(b))}</small></button>`).join("")}</div></span><button class="sm" id="o-3d" data-tview="building" title="${esc(t("tp.3dHint"))}">${t("tp.3d")}</button></div>
        ${typeof Explore !== "undefined" ? Explore.buttons() : ""}
        <div class="floating topo-stats" id="topo-stats"></div>
      </div>
      <div class="floating topo-legend">
        <span>${App.lamp("up")}${t("status.up")}</span><span>${App.lamp("warning")}${t("status.warning")}</span><span>${App.lamp("down")}${t("status.down")}</span>
        <span>${App.lamp("absent")}${t("tp.legAbsent")}</span><span><i class="ln"></i>${t("tp.legSeen")}</span><span><i class="ln dash"></i>${t("tp.legLan")}</span>
        <span class="dim">${t("tp.hint")}</span>
      </div>`;
    for (const k of ["group", "vms", "ips", "problems"]) {
      const el = $(`#o-${k}`); el.checked = opts[k];
      el.addEventListener("change", () => { opts[k] = el.checked; store.set("topo", opts); sig = ""; draw(); });
    }
    $("#o-fit").addEventListener("click", () => cy && cy.animate({ fit: { padding: 50 } }, { duration: 400 }));
    const menu = $("#o-menu"), eb = $("#o-export"), show = (on) => { menu.classList.toggle("hidden", !on); eb.setAttribute("aria-expanded", on); };
    eb.addEventListener("click", (e) => { e.stopPropagation(); show(menu.classList.contains("hidden")); });
    menu.addEventListener("click", () => show(false));
    if (closeMenu) { document.removeEventListener("click", closeMenu); document.removeEventListener("keydown", closeMenu); }
    closeMenu = (e) => { if (e.type === "click" || e.key === "Escape") show(false); };
    document.addEventListener("click", closeMenu); document.addEventListener("keydown", closeMenu);
    // pour le papier : pas ce qui est à l'écran, mais tout le bâtiment choisi (ou tous), mis en page en A4
    const paper = () => Paper.pages(data, { t, name: App.nm, role: App.roleLabel, icon: (r) => App.ICONS[App.ROLE_ICON[r]] || App.ICONS.monitor, site: App.state.site || "",
      sites: (data.features && data.features.sites) || [], org: typeof Look !== "undefined" ? Look.get().org : "", date: new Date().toLocaleDateString(I18n.locale, { dateStyle: "long" }) });
    $("#o-svg").addEventListener("click", () => {
      const pg = paper(); if (!pg.length) return;
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([Paper.file(pg)], { type: "image/svg+xml" }));
      a.download = `network-diagram-${new Date().toISOString().slice(0, 10)}.svg`; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    });
    $("#o-print").addEventListener("click", () => {
      const pg = paper(); if (!pg.length) return;
      const box = document.createElement("div"); box.id = "print-pages";
      box.innerHTML = pg.map((p) => `<div class="print-page">${p.svg}</div>`).join("");
      const old = $("#print-pages"); if (old) old.remove();
      document.body.appendChild(box);
      window.addEventListener("afterprint", () => box.remove(), { once: true });
      window.print();
    });
    $("#o-png").addEventListener("click", () => {
      const a = document.createElement("a"); a.href = cy.png({ full: true, scale: 2, bg: COLORS.bg });
      a.download = `topology-${new Date().toISOString().slice(0, 10)}.png`; a.click();
    });
    $("#o-drawio").addEventListener("click", () => {
      // ce qui est à l'écran (filtres et groupes compris), positions comprises
      const nodes = cy.nodes().map((n) => ({ id: n.id(), label: n.data("label"), role: n.data("role"), color: n.data("color"), x: n.position("x"), y: n.position("y") }));
      const edges = cy.edges().map((e) => ({ source: e.data("source"), target: e.data("target"), label: e.data("label"), kind: e.data("kind") }));
      const blob = new Blob([DrawIO.build(nodes, edges, `NetCockpit ${App.state.site ? I18n.name(App.state.site) : ""}`.trim())], { type: "application/xml" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
      a.download = `topology-${new Date().toISOString().slice(0, 10)}.drawio`; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    });
    // « Vue 3D » : le bâtiment en vrai 3D (postes, switchs, baies), plus une carte plate penchée
    cy = cytoscape({ container: $("#topo"), wheelSensitivity: 0.25, minZoom: 0.05, maxZoom: 2.5, boxSelectionEnabled: false, style: styles() });
    cy.on("tap", "node", (e) => {
      const n = e.target;
      if (n.data("role") === "group") { const k = n.id(); expanded.has(k) ? expanded.delete(k) : expanded.add(k); sig = ""; draw(); return; }
      if (tools && Explore.tap(n.id())) return;                     // un outil est ouvert : le clic choisit l'équipement
      App.openNode(n.id());
    });
    cy.on("tap", (e) => { if (e.target === cy && !(tools && Explore.busy())) cy.elements().removeClass("faded"); });
    cy.on("zoom", labels);
    clearInterval(blinkTimer);
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) blinkTimer = setInterval(() => cy && !(tools && Explore.busy()) && cy.nodes(".problem").toggleClass("blink"), 800);
    if (tools) Explore.mount(container, { data: () => data, redraw: (again) => { if (again) sig = ""; draw(); } });
  }

  function labels() { const z = cy.zoom() > 0.9 && !(tools && Explore.busy()); cy.edges().forEach((e) => e.toggleClass("lbl", z && !!e.data("label"))); }

  // ------------------------------------------------------------ préparation (groupes, filtres)
  function prepare(d, pins = new Set()) {                             // pins : à montrer un par un, quels que soient les filtres
    const byId = new Map(d.nodes.map((n) => [n.id, n]));
    const kids = new Map();
    d.nodes.forEach((n) => { if (n.parent && byId.has(n.parent)) { if (!kids.has(n.parent)) kids.set(n.parent, []); kids.get(n.parent).push(n); } });
    const nodes = d.nodes.filter((n) => opts.vms || pins.has(n.id) || n.role !== "vm" || ["down", "critical", "warning"].includes(n.status));
    const keepIds = new Set(nodes.map((n) => n.id));
    const out = [], groups = new Map();
    for (const n of nodes) {
      const isLeaf = !kids.has(n.id);
      if (opts.group && !pins.has(n.id) && MINOR.has(n.category) && isLeaf && n.parent) {
        const gid = `grp:${n.parent}:${n.category}`;
        const sib = (kids.get(n.parent) || []).filter((s) => s.category === n.category && !kids.has(s.id));
        if (sib.length >= 4 && !expanded.has(gid)) {
          if (!groups.has(gid)) groups.set(gid, { id: gid, parent: n.parent, role: "group", category: n.category, members: [], link_kind: n.link_kind });
          groups.get(gid).members.push(n); continue;
        }
      }
      out.push(n);
    }
    for (const g of groups.values()) {
      const c = { down: 0, absent: 0, warning: 0 };
      g.members.forEach((m) => { if (m.status === "down" || m.status === "critical") c.down++; else if (m.status === "absent" || m.status === "off") c.absent++; else if (m.status === "warning") c.warning++; });
      const [one, many] = t(`grp.${g.category}`) instanceof Array ? t(`grp.${g.category}`) : t("grp.other");
      g.name = `${g.members.length} ${g.members.length > 1 ? many : one}`;
      g.sub = [c.down && t("grp.down", { n: c.down }), c.warning && t("grp.warn", { n: c.warning }), c.absent && t("grp.absent", { n: c.absent })].filter(Boolean).join(", ");
      g.status = c.down ? "down" : c.warning ? "warning" : "up";
      g.icon_role = { workstations: "windows", phones: "phone", printers: "printer", cameras: "camera", mobile: "mobile" }[g.category] || "device";
      out.push(g);
    }
    if (opts.problems) {
      const keep = new Set(["internet"]);
      const byOut = new Map(out.map((n) => [n.id, n]));
      out.filter((n) => pins.has(n.id) || ["down", "critical", "warning"].includes(n.status) || (n.alerts && n.alerts.length)).forEach((n) => {
        let p = n.id; while (p && !keep.has(p)) { keep.add(p); p = byOut.get(p) && byOut.get(p).parent; }
      });
      return out.filter((n) => keep.has(n.id));
    }
    return out.filter((n) => !n.parent || keepIds.has(n.parent) || n.id.startsWith("grp:"));
  }

  // ------------------------------------------------------------ placement en arbre (maison)
  function layout(nodes) {
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const kids = new Map();
    const roots = [];
    nodes.forEach((n) => {
      if (n.parent && byId.has(n.parent)) { if (!kids.has(n.parent)) kids.set(n.parent, []); kids.get(n.parent).push(n); }
      else roots.push(n);
    });
    const sortK = (a, b) => (ORDER[a.role] ?? 15) - (ORDER[b.role] ?? 15) || (b._size || 0) - (a._size || 0) || String(a.name).localeCompare(String(b.name), "fr", { numeric: true });
    const W = 150, H = 150, GW = 118, GH = 88;
    const pos = {};
    function size(n) {
      const ch = (kids.get(n.id) || []).sort(sortK);
      ch.forEach(size);
      n._size = ch.reduce((a, c) => a + (c._size || 1), 0) || 1;
      n._subs = ch.filter((c) => kids.has(c.id));
      n._leaves = ch.filter((c) => !kids.has(c.id));
      const nl = n._leaves.length;
      n._cols = nl >= 4 ? Math.min(nl, Math.max(2, Math.ceil(Math.sqrt(nl * (n._subs.length ? 1.2 : 2))))) : nl;
      n._blockW = nl ? n._cols * GW + (nl >= 4 ? 30 : 0) : 0;
      const minW = W + (n.role === "site" || n.role === "subnet" ? 60 : 0);
      n._w = Math.max(minW, n._subs.reduce((a, c) => a + c._w, 0) + n._blockW);
    }
    function place(n, x, depth) {
      const childXs = [];
      let cx = x + Math.max(0, (n._w - (n._subs.reduce((a, c) => a + c._w, 0) + n._blockW)) / 2);
      const half = Math.ceil(n._subs.length / 2);
      const left = n._subs.slice(0, half), right = n._subs.slice(half);
      left.forEach((c) => { place(c, cx, depth + 1); childXs.push(pos[c.id].x); cx += c._w; });
      if (n._leaves.length) {
        const cols = n._cols, bx = cx + (n._blockW - (cols - 1) * GW) / 2;
        n._leaves.forEach((c, i) => {
          pos[c.id] = { x: bx + (i % cols) * GW, y: (depth + 1) * H + Math.floor(i / cols) * GH };
          if (i < cols) childXs.push(pos[c.id].x);
        });
        cx += n._blockW;
      }
      right.forEach((c) => { place(c, cx, depth + 1); childXs.push(pos[c.id].x); cx += c._w; });
      pos[n.id] = { x: childXs.length ? (Math.min(...childXs) + Math.max(...childXs)) / 2 : x + n._w / 2, y: depth * H };
    }
    roots.sort(sortK);
    roots.forEach(size);
    let x = 0;
    roots.forEach((r) => { place(r, x, 0); x += r._w + 80; });
    return pos;
  }

  // ------------------------------------------------------------ rendu
  function label(n) {
    if (n.role === "group") return n.sub ? `${n.name}\n${n.sub}` : n.name;
    if (n.role === "site" || n.role === "subnet") return App.nm(n.name);
    const ip = opts.ips && n.ip && n.ip !== n.name ? `\n${n.ip}` : "";
    const lat = n.role === "isp" && n.latency_ms != null ? `, ${fmt.ms(n.latency_ms)}` : "";
    return `${App.nm(n.name)}${ip}${lat}`;
  }

  function sync(c, nodes, extra, pos) {
    const ids = new Set(nodes.map((n) => n.id));
    c.batch(() => {
      c.elements().forEach((el) => { if (!ids.has(el.isNode() ? el.id() : el.data("child"))) el.remove(); });
      nodes.forEach((n) => {
        const d = { id: n.id, label: label(n), short: App.nm(n.name) || "", role: n.role, status: n.status, color: nodeColor(n), icon: nodeIcon(n), _n: n };
        let el = c.getElementById(n.id);
        if (el.empty()) el = c.add({ group: "nodes", data: d, position: pos ? pos[n.id] : { x: 0, y: 0 } });
        else el.data(d);
        el.toggleClass("problem", n.status === "down" || n.status === "critical");
        el.toggleClass("minor", MINOR.has(n.category) && !["group", "site", "subnet", "internet", "isp"].includes(n.role));
      });
      nodes.forEach((n) => {
        if (n.parent && ids.has(n.parent)) {
          const eid = `e:${n.parent}>${n.id}`;
          const ed = { id: eid, source: n.parent, target: n.id, child: n.id, kind: n.link_kind || "lan", bps: n.link_bps || 0,
            label: [n.link, n.link_bps != null ? fmt.bps(n.link_bps) : ""].filter(Boolean).join(" · "),
            status: (n.role === "group" ? n.status === "down" && !!n.members && n.members.every((x) => ["down", "absent", "off"].includes(x.status)) : ["down", "critical"].includes(n.status)) ? "down" : "up" };
          const e = c.getElementById(eid); if (e.empty()) c.add({ group: "edges", data: ed }); else e.data(ed);
        }
      });
      (extra || []).forEach((x, i) => {
        if (!ids.has(x.source) || !ids.has(x.target)) return;
        const eid = `x:${i}:${x.source}>${x.target}`;
        if (c.getElementById(eid).empty()) c.add({ group: "edges", data: { id: eid, source: x.source, target: x.target, child: x.target, kind: "extra", label: x.label || "" } });
      });
    });
    if (pos) c.nodes().forEach((n) => { if (pos[n.id()]) n.position(pos[n.id()]); });
  }

  function draw() {
    if (!data || !cy) return;
    const v = tools ? Explore.view(data) : { d: data };
    const nodes = prepare(v.d, v.pins);
    const newSig = nodes.map((n) => n.id).sort().join("|");
    const relayout = newSig !== sig; sig = newSig;
    const pos = relayout ? layout(nodes) : null;
    sync(cy, nodes, data.extra_edges, pos);
    flow(cy);
    if (relayout && !(tools && Explore.framed())) {
      cy.fit(undefined, 50);
      if (cy.zoom() < 0.62) {          // trop large : on garde une taille lisible, en haut de l'arbre, Internet au milieu
        cy.zoom(0.62);
        const bb = cy.elements().boundingBox(), top = cy.getElementById("internet"), x = top.empty() ? (bb.x1 + bb.x2) / 2 : top.position("x");
        cy.pan({ x: cy.width() / 2 - x * cy.zoom(), y: (cy.width() > 760 ? 84 : 170) - bb.y1 * cy.zoom() });
      }
    }
    labels();
    if (tools) Explore.paint(cy, relayout);
    const s = data.stats || {};
    $("#topo-stats").innerHTML = `<span><b>${s.total ?? 0}</b> <span class="muted">${t("tp.devices")}</span></span>
      <span style="color:var(--up)"><b>${s.up ?? 0}</b> ${t("tp.ok")}</span>
      <span style="color:${s.down ? "var(--down)" : "var(--muted)"}"><b>${s.down ?? 0}</b> ${t("tp.down")}</span>
      <span style="color:${s.warning ? "var(--warning)" : "var(--muted)"}"><b>${s.warning ?? 0}</b> ${t("tp.alerts")}</span>
      <span class="muted"><b>${(s.absent ?? 0) + (s.off ?? 0)}</b> ${t("tp.absent")}</span>`;
  }

  function highlight(id) {
    if (!cy) return;
    cy.nodes().removeClass("hl");
    if (!id) return;
    const el = cy.getElementById(id);
    if (!el.empty()) { el.addClass("hl"); cy.animate({ center: { eles: el } }, { duration: 350 }); }
  }

  // ------------------------------------------------------------ mini-carte : l'ossature de l'infra + ce qui est en panne
  // Placée au pixel près (zoom 1), pour que les noms se lisent toujours : ce qui ne tient pas est regroupé, jamais rétréci.
  const BONE = new Set(["internet", "isp", "firewall", "gateway", "router", "site", "switch", "network", "esxi", "hypervisor"]);
  let miniSig = "";
  /* nodes : la carte entière ; w, h : la place en pixels. Rend { nodes, pos, u } : u = l'échelle des icônes et des textes. */
  function miniPlan(all, w, h) {
    const byId = new Map(all.map((n) => [n.id, n])), bad = (n) => ["down", "critical"].includes(n.status);
    const narrow = w < 520, skip = (n) => narrow && ["internet", "isp", "firewall", "gateway", "router"].includes(n.role) && !bad(n);   // téléphone : la route vers Internet est déjà au-dessus
    const keep = (n) => (BONE.has(n.role) && !skip(n)) || bad(n);
    let nodes = all.filter(keep).map((n) => {
      let p = n.parent; const seen = new Set();
      while (p && byId.has(p) && !keep(byId.get(p)) && !seen.has(p)) { seen.add(p); p = byId.get(p).parent; }
      return Object.assign({}, n, { parent: p && byId.has(p) && keep(byId.get(p)) ? p : null });
    });
    const tree = () => { const k = new Map(); nodes.forEach((n) => { const p = n.parent || ""; if (!k.has(p)) k.set(p, []); k.get(p).push(n); }); return k; };
    let kids = tree();
    const leaves = () => nodes.filter((n) => !kids.has(n.id)).length, room = Math.max(3, Math.floor((h - 14) / 36));
    // trop de lignes : les feuilles sans problème d'un même parent deviennent « + 12 », les plus grosses familles d'abord
    for (const least of [3, 2, 1]) {
      for (const [p, list] of [...kids].sort((x, y) => y[1].length - x[1].length)) {
        if (leaves() <= room) break;
        const plain = list.filter((n) => !kids.has(n.id) && !bad(n) && n.role !== "site" && n.role !== "group");
        if (!p || plain.length <= least) continue;
        const show = least === 1 ? 0 : least - 1, cut = plain.slice(show);
        const gone = new Set(cut.map((n) => n.id));
        nodes = nodes.filter((n) => !gone.has(n.id));
        nodes.push({ id: `mini:${p}`, name: `+ ${cut.length}`, role: "group", icon_role: cut[0].role, status: "up", category: "network", parent: p, link_kind: "switch" });
        kids = tree();
      }
    }
    const depth = new Map(), row = new Map(); let next = 0;
    const walk = (n, d, seen) => {
      if (seen.has(n.id)) return; seen.add(n.id); depth.set(n.id, d);
      const ch = (kids.get(n.id) || []).slice().sort((x, y) => (ORDER[x.role] ?? 30) - (ORDER[y.role] ?? 30) || String(x.name).localeCompare(String(y.name), "en", { numeric: true }));
      ch.forEach((c) => walk(c, d + 1, seen));
      const ys = ch.map((c) => row.get(c.id)).filter((v) => v != null);
      row.set(n.id, ys.length ? (Math.min(...ys) + Math.max(...ys)) / 2 : next++);
    };
    const seen = new Set();
    (kids.get("") || []).forEach((n) => walk(n, 0, seen));
    nodes = nodes.filter((n) => depth.has(n.id));
    const cols = Math.max(1, ...depth.values()) + 1, rows = Math.max(1, next);
    const gx = w / cols, gy = (h - 14) / rows, u = Math.max(0.85, Math.min(2, Math.min(gx / 88, gy / 40)));
    const pos = {};
    nodes.forEach((n) => { pos[n.id] = { x: gx * (depth.get(n.id) + 0.5), y: 7 + gy * (row.get(n.id) + 0.5) - 7 * u }; });
    return { nodes, pos, u, gx, gy };
  }
  function miniStyles({ u, gx }) {
    const C = COLORS, px = (v) => Math.round(v * u * 10) / 10, max = Math.max(40, gx - 6);
    return [
      { selector: "node", style: { width: px(25), height: px(25), "background-color": C.surface, "border-width": px(1.8), "border-color": "data(color)", "background-image": "data(icon)", "background-width": "56%", "background-height": "56%",
        label: "data(short)", color: C.text, "font-size": px(11), "font-weight": 600, "font-family": getComputedStyle(document.body).fontFamily, "text-valign": "bottom", "text-margin-y": px(3), "text-wrap": "ellipsis", "text-max-width": max,
        "text-background-color": C.sunken, "text-background-opacity": 0.75, "text-background-padding": 1, "text-background-shape": "roundrectangle" } },
      { selector: 'node[role="switch"], node[role="network"], node[role="esxi"], node[role="hypervisor"], node[role="site"]', style: { shape: "round-rectangle" } },
      { selector: 'node[role="group"]', style: { shape: "round-rectangle", width: px(42), height: px(20), "border-style": "dashed", "border-width": px(1.2), "background-image": "none", "text-valign": "center", "text-margin-y": 0, "text-background-opacity": 0 } },
      { selector: "node.problem", style: { "border-width": px(2.6), color: C.down, "z-index": 10 } },
      { selector: "edge", style: { width: px(1.4), "line-color": C.violet, "line-opacity": 0.7, "curve-style": "taxi", "taxi-direction": "rightward", "taxi-turn": "50%", "source-endpoint": "outside-to-node", "target-endpoint": "outside-to-node" } },
      { selector: 'edge[kind="route"]', style: { width: px(2.2), "line-color": C.magenta, "line-opacity": 1 } },
      { selector: 'edge[kind="lan"]', style: { "line-color": C.line2, "line-opacity": 1 } },
      { selector: "edge.flow", style: { "line-style": "dashed", "line-dash-pattern": [8, 4] } },
      { selector: 'edge[status="down"]', style: { "line-color": C.down, "line-opacity": 1, "line-style": "dashed", "line-dash-pattern": [4, 3] } },
    ];
  }
  let miniLast = null;
  function drawMini(container, d) {
    if (!container) return;
    const w = container.clientWidth, h = container.clientHeight;
    if (!w || !h) return;
    const plan = miniPlan(d.nodes, w, h);
    if (!mini || mini.container() !== container) {
      if (mini) mini.destroy();
      mini = cytoscape({ container, style: miniStyles(plan), userZoomingEnabled: false, userPanningEnabled: false, boxSelectionEnabled: false, autoungrabify: true });
      mini.on("tap", "node", (e) => { const id = e.target.id(); if (id.startsWith("mini:")) location.hash = "#/topology?view=map"; else App.openNode(id); });
      miniSig = "";
    }
    const s = plan.nodes.map((n) => n.id).sort().join("|") + `@${w}x${h}`, moved = s !== miniSig;
    miniSig = s; miniLast = plan;
    if (moved) mini.style(miniStyles(plan));
    sync(mini, plan.nodes, [], moved ? plan.pos : null);
    mini.resize(); mini.viewport({ zoom: 1, pan: { x: 0, y: 0 } });
    flow(mini);
  }
  function dropMini() { if (mini) { mini.destroy(); mini = null; } }

  App.register("topology", {
    full: true,
    needs: () => [viewMode() === "building" ? Building.path() : "api/graph"],
    async render(container, first) {
      if (viewMode() === "building") {
        if (shown !== "building") { first = true; if (tools) Explore.unmount(); clearInterval(blinkTimer); if (cy) { cy.destroy(); cy = null; } }
        shown = "building";
        return Building.render(container, first);
      }
      if (shown === "building") { Building.leave(); first = true; }
      shown = "map";
      if (first || !cy || !document.getElementById("topo")) { sig = ""; if (cy) cy.destroy(); build(container); }
      data = await App.api("api/graph");
      App.setFeatures(data.features);
      $("#page-sub").textContent = App.state.site ? `${App.words().one}${I18n.lang === "fr" ? " : " : ": "}${I18n.name(App.state.site)}` : App.allSites();
      draw();
      if (tools) Explore.refreshed(first);
    },
    leave() { if (tools) Explore.unmount(); clearInterval(blinkTimer); if (cy) { cy.destroy(); cy = null; } if (shown === "building") Building.leave(); shown = null; },
  });
  return { highlight, drawMini, dropMini, switcher, miniPlan };
})();
