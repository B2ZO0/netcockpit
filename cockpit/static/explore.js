/* Explorer la carte : le chemin entre deux équipements, ce qui tomberait avec un équipement, et les derniers jours rejoués.
   Tout est calculé dans le navigateur à partir de la carte, des VLAN et du Journal : rien n'est envoyé sur le réseau. */
"use strict";
const Explore = (() => {
  // ============================================================ calculs, sans page (tests/test_explore.py)
  const EDGE = new Set(["internet", "isp", "firewall", "gateway", "router"]);
  const LOGICAL = new Set(["site", "subnet", "group"]);
  const HOLDS = new Set(["switch", "network", "esxi", "hypervisor", "wifi"]);
  const alive = (n) => ["up", "warning", "critical"].includes(n.status);
  const index = (nodes) => new Map(nodes.map((n) => [n.id, n]));

  /* de l'équipement jusqu'à la racine */
  function chain(byId, id) {
    const out = [], seen = new Set();
    for (let n = byId.get(id); n && !seen.has(n.id); n = byId.get(n.parent)) { seen.add(n.id); out.push(n.id); }
    return out;
  }
  /* le chemin dans l'arbre : on monte jusqu'au premier point commun, puis on descend */
  function climb(byId, a, b) {
    const up = chain(byId, a), down = chain(byId, b), i = up.findIndex((x) => down.includes(x));
    return i < 0 ? null : up.slice(0, i + 1).concat(down.slice(0, down.indexOf(up[i])).reverse());
  }

  /* qui fait passer un réseau vers les autres : lu dans les VLAN, sinon le pare-feu au-dessus */
  function routerOf(byId, routers, n) {
    if (EDGE.has(n.role)) return { id: n.id };
    const r = (routers || []).find((x) => byId.has(x.id) && x.nets.some((q) => q.net === n.subnet));
    if (r) return { id: r.id, vlan: r.nets.find((q) => q.net === n.subnet).vlan };
    const up = chain(byId, n.id).find((x) => ["firewall", "gateway", "router"].includes(byId.get(x).role));
    return up ? { id: up, guess: true } : null;
  }

  /* Par où ça passe de a à b. hops : les équipements dans l'ordre ; link : la liaison qui mène au suivant ;
     routed : où le trafic change de réseau ; broken : le premier équipement en panne sur la route. */
  function path(nodes, routers, a, b) {
    const byId = index(nodes), A = byId.get(a), B = byId.get(b);
    if (!A || !B || a === b) return null;
    let stops = [a, b], routed = null;
    if (A.subnet !== B.subnet && !EDGE.has(A.role) && !EDGE.has(B.role)) {
      const ra = routerOf(byId, routers, A), rb = routerOf(byId, routers, B);
      if (ra && rb) {
        stops = [a, ra.id, rb.id, b];
        routed = [...new Set([ra.id, rb.id])].map((id) => ({ id, name: byId.get(id).name }));
        routed.vlans = [ra.vlan, rb.vlan]; routed.guess = !!(ra.guess || rb.guess);
      }
    }
    let ids = [a];
    for (let i = 1; i < stops.length; i++) {
      if (stops[i] === stops[i - 1]) continue;
      const leg = climb(byId, stops[i - 1], stops[i]);
      if (!leg) return null;
      ids = ids.concat(leg.slice(1));
    }
    const hops = [];
    let seen = true, port = null, kind = null, bps = null;
    for (let i = 0; i < ids.length; i++) {
      const n = byId.get(ids[i]);
      if (i) {
        const p = byId.get(ids[i - 1]), child = n.parent === p.id ? n : p;
        if (child.link_kind === "lan" || child.link_kind === "site") seen = false;      // rattaché au réseau, prise inconnue
        else { port = child.link || port; bps = child.link_bps != null ? child.link_bps : bps; }
        kind = child.link_kind;
      }
      if (LOGICAL.has(n.role)) continue;
      if (hops.length) hops[hops.length - 1].link = { port, kind, bps, seen };
      hops.push({ id: n.id, name: n.name, role: n.role, status: n.status, ip: n.ip });
      seen = true; port = null; kind = null; bps = null;
    }
    const broken = hops.find((h) => !["up", "warning", "critical", "net"].includes(h.status)) || null;
    return { ids, hops, routed, broken, sure: hops.every((h) => !h.link || h.link.seen) };
  }

  /* Ce qui tomberait avec cet équipement. cut : profondeur de chaque équipement coupé (la panne se propage) ;
     wan : c'est la sortie Internet, le réseau local continue. */
  function impact(nodes, extra, routers, id) {
    const byId = index(nodes), me = byId.get(id);
    if (!me) return null;
    const near = new Map(nodes.map((n) => [n.id, []]));
    const tie = (a, b) => { if (near.has(a) && near.has(b)) { near.get(a).push(b); near.get(b).push(a); } };
    nodes.forEach((n) => { if (n.parent) tie(n.parent, n.id); });
    (extra || []).forEach((e) => tie(e.source, e.target));
    const reach = (from) => {
      const at = new Map([[from, 0]]), todo = [from];
      while (todo.length) { const x = todo.shift(); near.get(x).forEach((y) => { if (y !== id && !at.has(y)) { at.set(y, at.get(x) + 1); todo.push(y); } }); }
      return at;
    };
    const wan = EDGE.has(me.role);
    const kept = me.parent && byId.has(me.parent) ? reach(me.parent) : new Map();
    const cut = new Map();
    near.get(id).filter((x) => x !== me.parent && !kept.has(x)).forEach((x) => reach(x).forEach((d, y) => {
      if (!kept.has(y) && (!cut.has(y) || cut.get(y) > d + 1)) cut.set(y, d + 1);
    }));
    const lost = [...cut.keys()].map((x) => byId.get(x)).filter((n) => !LOGICAL.has(n.role) && alive(n));
    const below = new Set(nodes.filter((n) => !LOGICAL.has(n.role) && alive(n) && n.id !== id && chain(byId, n.id).includes(id)).map((n) => n.id));
    const dcs = nodes.filter((n) => n.id !== id && alive(n) && (n.role === "dc" || /\bAD\b|\bDC\d*\b/.test(String(n.name))));
    const vlans = ((routers || []).find((r) => r.id === id) || { nets: [] }).nets.filter((q) => q.vlan != null).map((q) => q.vlan);
    const by = {};
    lost.forEach((n) => { by[n.category] = (by[n.category] || 0) + 1; });
    return { id, wan, cut, lost: lost.map((n) => n.id), by, vlans: [...new Set(vlans)],
      servers: lost.filter((n) => n.category === "servers").map((n) => n.id),
      saved: [...below].filter((x) => !cut.has(x)),                 // une deuxième liaison les garde en ligne
      dcAll: dcs.length > 0 && dcs.every((n) => cut.has(n.id)), dcCut: dcs.filter((n) => cut.has(n.id)).map((n) => n.id), dcLeft: dcs.filter((n) => !cut.has(n.id)).map((n) => n.id) };
  }
  /* de quoi dépend le plus de monde (hors sortie Internet, qui coupe toujours tout) */
  function weakest(nodes, extra, routers, max) {
    return nodes.filter((n) => HOLDS.has(n.role) && alive(n)).map((n) => { const r = impact(nodes, extra, routers, n.id); return { id: n.id, n: r.lost.length, servers: r.servers.length }; })
      .filter((x) => x.n > 0).sort((a, b) => b.n - a.n || b.servers - a.servers).slice(0, max || 5);
  }

  /* L'état de chaque équipement à l'instant t : l'événement qui suit t dit ce qu'il était juste avant. */
  const BEFORE = { down: "up", up: "down", off: "up", on: "off", new: "absent", gone: "absent", back: "absent" };
  function at(nodes, events, t, now) {
    if (t >= now) return nodes;
    const next = new Map();
    events.forEach((e) => { if (e.t > t && BEFORE[e.kind] && (!next.has(e.node) || e.t < next.get(e.node).t)) next.set(e.node, e); });
    const then = nodes.map((n) => {
      if (LOGICAL.has(n.role)) return n;
      const st = next.has(n.id) ? BEFORE[next.get(n.id).kind] : ["warning", "critical"].includes(n.status) ? "up" : n.status;   // le Journal ne garde pas les alertes
      return st === n.status ? n : Object.assign({}, n, { status: st, alerts: [] });
    });
    // derrière un switch tombé, rien ne répondait non plus
    const byId = index(then), dead = then.filter((n) => n.status === "down" && (n.role === "switch" || n.role === "network")).map((n) => n.id);
    if (!dead.length) return then;
    return then.map((n) => (alive(n) && !LOGICAL.has(n.role) && chain(byId, n.id).slice(1).some((x) => dead.includes(x)) ? Object.assign({}, n, { status: "absent" }) : n));
  }
  const lib = { path, impact, weakest, at, chain };
  if (typeof App === "undefined" || !App.svg) return { lib };

  // ============================================================ la page
  const { esc, $, $$, svg, fmt, nm, lamp } = App;
  let mode = null, topo = null, box = null, routers = null;
  let from = null, to = null, cause = null, wave = 99;              // chemin ; et si
  let days = 7, events = [], now = 0, clock = 0, playing = null, last = null;   // rejouer
  let found = null, waveTimer = null, raf = null;
  const fx = () => typeof Look !== "undefined" && Look.fx();
  const node = (id) => (topo && topo.data() ? topo.data().nodes.find((n) => n.id === id) : null);
  const real = (n) => n && !LOGICAL.has(n.role);

  const TOOLS = [["path", "route"], ["cut", "unplug"], ["replay", "rewind"]];
  function buttons() {
    return `<div class="floating ex-tools" role="group" aria-label="${esc(t("ex.tools"))}">${TOOLS.map(([k, i]) =>
      `<button type="button" class="sm" data-ex="${k}" aria-pressed="false" title="${esc(t(`ex.${k}Hint`))}">${svg(i)}<span>${t(`ex.${k}`)}</span></button>`).join("")}</div>`;
  }

  // l'adresse garde l'outil ouvert : on peut l'envoyer à un collègue ou recharger la page
  function readHash() {
    const q = new URLSearchParams(location.hash.split("?")[1] || "");
    if (q.has("from") || q.has("to")) { from = q.get("from"); to = q.get("to"); return "path"; }
    if (q.has("cut")) { cause = q.get("cut") || null; return "cut"; }
    if (q.has("replay")) { days = [1, 7, 30].includes(+q.get("replay")) ? +q.get("replay") : 7; return "replay"; }
    return null;
  }
  function writeHash() {
    const q = new URLSearchParams({ view: "map" });
    if (mode === "path") { if (from) q.set("from", from); if (to) q.set("to", to); if (!from && !to) q.set("from", ""); }
    if (mode === "cut") q.set("cut", cause || "");
    if (mode === "replay") q.set("replay", days);
    history.replaceState(null, "", mode ? `#/topology?${q}` : "#/topology");
  }

  /* appelé quand la carte est construite : t donne { cy(), data(), redraw(fit) } */
  function mount(container, api) {
    topo = api; box = document.createElement("div"); box.id = "ex"; box.className = "floating hidden"; container.appendChild(box);
    $$("[data-ex]", container).forEach((b) => b.addEventListener("click", () => open(mode === b.dataset.ex ? null : b.dataset.ex)));
    mode = null; from = to = cause = null; stop();
    const m = readHash();
    if (m) open(m, true);
  }
  function unmount() { stop(); clearTimeout(waveTimer); cancelAnimationFrame(raf); mode = null; topo = null; box = null; document.body.classList.remove("exploring"); }

  async function open(m, kept) {
    stop(); clearTimeout(waveTimer); found = null; last = null;
    if (!kept) { from = to = cause = null; }
    mode = m; wave = 99;
    document.body.classList.toggle("exploring", !!m);
    $$("[data-ex]").forEach((b) => { b.classList.toggle("on", b.dataset.ex === m); b.setAttribute("aria-pressed", b.dataset.ex === m); });
    box.className = m ? `floating ex-${m}` : "floating hidden";
    writeHash();
    if (!m) { box.innerHTML = ""; if (topo.data()) topo.redraw(true); return; }
    const mine = topo;
    if (m === "replay") {
      box.innerHTML = `<span class="spinner"></span>`;
      try { events = (await App.fetch(`api/history?days=${days}`)).events || []; } catch (e) { events = []; }
      if (topo !== mine || mode !== m) return;
      now = Date.now() / 1000; clock = now;
      events = events.filter((e) => e.t <= now).sort((a, b) => a.t - b.t);
    } else if (!routers) {
      try { routers = (await App.fetch("api/vlans?site=")).routers || []; } catch (e) { routers = []; }
      if (topo !== mine || mode !== m) return;
    }
    draw(); if (topo.data()) topo.redraw(true);
  }

  // ------------------------------------------------------------ choisir un équipement : au clavier, ou d'un clic sur la carte
  const label = (n) => (n ? nm(n.name) || n.ip || "" : "");
  const field = (id, text, val) => `<label class="ex-f"><span>${text}</span><input id="${id}" autocomplete="off" spellcheck="false" role="combobox" aria-expanded="false" aria-controls="${id}-l" placeholder="${esc(t("ex.ph"))}" value="${esc(label(node(val)))}"><div class="ex-list hidden" id="${id}-l" role="listbox"></div></label>`;
  function combo(id, pick) {
    const i = $(`#${id}`), l = $(`#${id}-l`); let rows = [], sel = 0;
    const close = () => { l.classList.add("hidden"); i.setAttribute("aria-expanded", "false"); };
    const paint = () => { l.innerHTML = rows.map((n, k) => `<div role="option" aria-selected="${k === sel}" class="${k === sel ? "sel" : ""}" data-k="${k}">${lamp(n.status)}<b>${esc(label(n))}</b><span class="muted mono">${esc(n.ip || "")}</span></div>`).join("") || `<div class="muted">${t("search.none")}</div>`; };
    const list = () => {
      const q = i.value.trim().toLowerCase(), all = topo.data() ? topo.data().nodes.filter(real) : [];
      const hit = (n) => [n.name, n.ip, label(n)].some((v) => v && String(v).toLowerCase().includes(q));
      const rank = (n) => (EDGE.has(n.role) || HOLDS.has(n.role) || n.role === "dc" ? 0 : n.category === "servers" ? 1 : 2);
      rows = all.filter(hit).sort((a, b) => rank(a) - rank(b) || String(label(a)).localeCompare(label(b), undefined, { numeric: true })).slice(0, 30); sel = 0;
      paint(); l.classList.remove("hidden"); i.setAttribute("aria-expanded", "true");
    };
    i.addEventListener("focus", () => { i.select(); list(); });
    i.addEventListener("input", list);
    i.addEventListener("blur", () => setTimeout(close, 150));
    i.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (rows.length) { sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length; paint(); const s = $(".sel", l); if (s) s.scrollIntoView({ block: "nearest" }); } }
      if (e.key === "Enter" && rows[sel]) { e.preventDefault(); close(); pick(rows[sel].id); }
      if (e.key === "Escape") { e.stopPropagation(); close(); i.blur(); }
    });
    l.addEventListener("mousedown", (e) => { const r = e.target.closest("[data-k]"); if (r) { e.preventDefault(); close(); pick(rows[+r.dataset.k].id); } });
  }
  function setPath(a, b, typed) { from = a; to = b; found = null; writeHash(); draw(); topo.redraw(true); if (typed && from && !to) { const i = $("#ex-to"); if (i) i.focus({ preventScroll: true }); } }
  function setCause(id) {
    cause = id; found = null; writeHash(); clearTimeout(waveTimer);
    const deep = id && fx() ? 1 : 99; wave = deep;
    draw(); topo.redraw(true);
    const step = () => { wave++; topo.redraw(false); if (found && wave <= found.deep) waveTimer = setTimeout(step, 260); else wave = 99; };
    if (deep === 1) waveTimer = setTimeout(step, 420);              // la panne se propage, étage par étage
  }
  /* un clic sur la carte pendant qu'un outil est ouvert : vrai si l'outil l'a pris */
  function tap(id) {
    if (mode === "path" && real(node(id))) { if (!from || (from && to)) setPath(id, null); else if (id !== from) setPath(from, id); return true; }
    if (mode === "cut" && real(node(id))) { setCause(id); return true; }
    return false;
  }

  // ------------------------------------------------------------ ce que la carte doit montrer
  const missing = (id) => id && topo.data() && !node(id);
  /* les équipements tels que l'outil les raconte (états changés), et ceux à sortir de leur groupe */
  function view(d) {
    const pins = new Set();
    if (mode === "path" && from && to) {
      found = path(d.nodes, routers, from, to);
      if (found) found.ids.forEach((x) => pins.add(x));
    } else if (mode === "path") { if (from) pins.add(from); found = null; }
    if (mode === "cut" && cause) {
      found = impact(d.nodes, d.extra_edges, routers, cause);
      if (!found) return { d, pins };
      found.deep = Math.max(0, ...found.cut.values()); pins.add(cause);
      const gone = found.wan ? new Set() : new Set(found.lost.filter((x) => found.cut.get(x) <= wave));
      return { pins, d: Object.assign({}, d, { nodes: d.nodes.map((n) => (n.id === cause || gone.has(n.id) ? Object.assign({}, n, { status: "down", alerts: [] }) : n)) }) };
    }
    if (mode === "replay") {
      const kinds = events.filter((e) => ["down", "up", "off", "on"].includes(e.kind)).slice(-40);
      kinds.forEach((e) => pins.add(e.node));
      return { pins, d: Object.assign({}, d, { nodes: at(d.nodes, events, clock, now) }) };
    }
    return { d, pins };
  }
  /* après le dessin : la route s'allume, le reste s'efface */
  function paint(cy, moved) {
    cancelAnimationFrame(raf); const old = $("#ex-dot"); if (old) old.remove();
    cy.batch(() => { cy.elements().removeClass("faded trail cause"); cy.edges().removeData("rev"); if (moved) cy.nodes().removeStyle("width height font-size border-width"); });
    if (!mode) return;
    if (mode === "path" && found) {
      let eles = cy.collection(); const legs = [];
      found.ids.forEach((id, i) => {
        eles = eles.union(cy.getElementById(id));
        if (!i) return;
        const p = found.ids[i - 1], dn = cy.getElementById(`e:${p}>${id}`), e = dn.empty() ? cy.getElementById(`e:${id}>${p}`) : dn;
        if (!e.empty()) { e.data("rev", dn.empty() ? 1 : 0); eles = eles.union(e); legs.push([e, dn.empty()]); }
      });
      cy.batch(() => { cy.elements().difference(eles).addClass("faded"); eles.addClass("trail"); eles.edges().forEach((e) => { if (fx() && e.data("status") !== "down") e.addClass("flow"); }); });
      if (moved) legible(eles.nodes(), frame(cy, eles.nodes()));
      if (fx() && !found.broken) dot(cy, legs);
    } else if (mode === "path" && from) { const el = cy.getElementById(from); el.addClass("trail"); if (moved) frame(cy, el); }
    if (mode === "cut" && found) {
      const el = cy.getElementById(cause); el.addClass("cause");
      if (moved && !el.empty()) { const lost = cy.nodes().filter((n) => n.id() === cause || found.cut.has(n.id()) || (n.data("role") === "group" && found.cut.has(n.data("_n").members[0].id))); legible(el, frame(cy, lost)); }
    }
    if (mode === "replay" && last) {
      const el = cy.getElementById(last.node); el.addClass("trail");
      if (!el.empty()) { const p = el.renderedPosition(), side = window.innerWidth > 760 ? 90 : 40; if (p.x < side || p.y < 150 || p.x > cy.width() - side || p.y > cy.height() - 190) cy.animate({ center: { eles: el } }, { duration: 320 }); }
    }
  }
  /* cadre la carte sur ces équipements, dans la place que le panneau laisse libre */
  function frame(cy, eles) {
    if (eles.empty()) return;
    const bb = eles.boundingBox(), wide = window.innerWidth > 760, r = box.getBoundingClientRect(), c = cy.container().getBoundingClientRect();
    const L = wide && mode !== "replay" ? r.right - c.left + 50 : 40, bar = $(".topo-bar"), T = wide ? 130 : (bar ? bar.getBoundingClientRect().bottom - c.top : 60) + 34, R = wide ? 100 : 50, B = wide ? 60 : Math.max(60, c.bottom - r.top + 20);
    const w = Math.max(120, cy.width() - L - R), h = Math.max(120, cy.height() - T - B);
    const z = Math.max(0.12, Math.min(1.25, w / Math.max(1, bb.w), h / Math.max(1, bb.h)));
    const to = { zoom: z, pan: { x: L + w / 2 - ((bb.x1 + bb.x2) / 2) * z, y: T + h / 2 - ((bb.y1 + bb.y2) / 2) * z } };
    if (fx()) cy.animate(to, { duration: 520, easing: "ease-in-out-cubic" }); else cy.viewport(to);
    return z;
  }
  /* un long chemin se regarde de loin : ses équipements grossissent d'autant, leurs voisins sont effacés de toute façon */
  function legible(nodes, z) {
    const k = Math.min(1.7, Math.max(1, 0.95 / (z || 1)));
    if (k > 1.02) nodes.forEach((n) => n.style({ width: n.numericStyle("width") * k, height: n.numericStyle("height") * k, "font-size": n.numericStyle("font-size") * k, "border-width": n.numericStyle("border-width") * k }));
  }
  /* un paquet qui suit la route, d'un bout à l'autre */
  function dot(cy, legs) {
    const el = document.createElement("i"); el.id = "ex-dot"; cy.container().appendChild(el);
    const points = () => {
      const out = [];
      legs.forEach(([e, up]) => {
        const all = (e._private && e._private.rscratch && e._private.rscratch.allpts) || [];
        let pts = []; for (let i = 0; i + 1 < all.length; i += 2) pts.push([all[i], all[i + 1]]);
        if (pts.length < 2 || pts.some((p) => !Number.isFinite(p[0] + p[1]))) { const s = e.source().position(), d = e.target().position(); pts = [[s.x, s.y], [d.x, d.y]]; }
        out.push(...(up ? pts.reverse() : pts));
      });
      return out;
    };
    const t0 = performance.now(); let pts = [], total = 0, seen = -1;
    const tick = (n) => {
      if (!el.isConnected || cy.destroyed()) return;
      raf = requestAnimationFrame(tick);
      if (document.hidden) return;
      if (n - seen > 400) { pts = points(); total = pts.slice(1).reduce((s, p, i) => s + Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]), 0); seen = n; }
      if (!total) return;
      const dur = Math.min(4200, Math.max(1500, total * 2.4)), k = ((n - t0) % (dur + 500)) / dur;
      el.style.opacity = k > 1 ? 0 : 1;
      let left = Math.min(1, k) * total, i = 1;
      while (i < pts.length - 1) { const s = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); if (left <= s) break; left -= s; i++; }
      const a = pts[i - 1], b = pts[i], s = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, q = Math.min(1, left / s), z = cy.zoom(), pan = cy.pan();
      el.style.transform = `translate(${(a[0] + (b[0] - a[0]) * q) * z + pan.x}px, ${(a[1] + (b[1] - a[1]) * q) * z + pan.y}px)`;
    };
    raf = requestAnimationFrame(tick);
  }

  // ------------------------------------------------------------ le panneau
  const head = (k) => `<div class="ex-h"><b>${svg(TOOLS.find((x) => x[0] === k)[1])}${t(`ex.${k}`)}</b><button type="button" class="sm ex-x" aria-label="${esc(t("ex.close"))}">✕</button></div>`;
  const link = (id) => { const n = node(id); return n ? `<button type="button" class="linkish" data-open="${esc(id)}">${esc(label(n))}</button>` : ""; };
  const names = (ids, max) => ids.slice(0, max).map(link).join(", ") + (ids.length > max ? ` ${t("ex.more", { n: ids.length - max })}` : "");
  function draw() {
    if (!mode || !box) return;
    box.innerHTML = head(mode) + (mode === "path" ? pathBody() : mode === "cut" ? cutBody() : replayBody());
    $(".ex-x", box).addEventListener("click", () => open(null));
    $$("[data-open]", box).forEach((b) => b.addEventListener("click", () => App.openNode(b.dataset.open)));
    if (mode === "path") {
      combo("ex-from", (id) => setPath(id, id === to ? null : to, true)); combo("ex-to", (id) => setPath(id === from ? null : from, id));
      const s = $("#ex-swap"); s.addEventListener("click", () => setPath(to, from));
    }
    if (mode === "cut") { combo("ex-cause", setCause); $$("[data-cause]", box).forEach((b) => b.addEventListener("click", () => setCause(b.dataset.cause))); }
    if (mode === "replay") wireReplay();
  }
  const other = () => `<p class="muted">${App.state.site ? t("ex.otherSite") : t("d.notFound")}</p>`;

  function pathBody() {
    const f = `<div class="ex-ft">${field("ex-from", t("ex.from"), from)}<button type="button" class="sm" id="ex-swap" aria-label="${esc(t("ex.swap"))}" title="${esc(t("ex.swap"))}">⇅</button>${field("ex-to", t("ex.to"), to)}</div>`;
    if (missing(from) || missing(to)) return f + other();
    if (!from || !to) return `${f}<p class="muted">${from ? t("ex.pathNext") : t("ex.pathHow")}</p>`;
    const p = topo.data() ? path(topo.data().nodes, routers, from, to) : null;
    if (!p) return topo.data() ? `${f}<p class="muted">${t("ex.noPath")}</p>` : f;
    const [va, vb] = (p.routed && p.routed.vlans) || [];
    const tone = p.broken ? "down" : p.sure ? "up" : "warning";
    const via = p.routed ? t(va != null && vb != null && va !== vb ? "ex.routedVlan" : "ex.routed", { a: esc(va), b: esc(vb), r: p.routed.map((r) => `<b>${esc(nm(r.name))}</b>`).join(` ${t("ex.then")} `) }) : t("ex.sameNet");
    const how = (l) => [l.kind === "wifi" ? "Wi-Fi" : l.kind === "vm" ? t("ex.virtual") : l.kind === "route" ? "" : l.seen ? (l.port ? App.portText(l.port) : "") : t("ex.unseen"), l.bps != null ? fmt.bps(l.bps) : ""].filter(Boolean).join(" · ");
    return `${f}<div class="ex-verdict" style="--c:var(--${tone})">${p.broken ? t("ex.brokenAt", { n: `<b>${esc(nm(p.broken.name) || p.broken.ip)}</b>` }) : t("ex.pathOk", { n: p.hops.length - 1 })}<small>${via}</small></div>
      <ol class="ex-hops">${p.hops.map((h) => `<li class="${p.broken === h ? "bad" : ""}"><span class="ex-ic" style="--c:var(--${esc(h.status === "net" ? "up" : h.status)})">${App.roleIcon(h.role)}</span><div><button type="button" class="linkish" data-open="${esc(h.id)}">${esc(nm(h.name) || h.ip)}</button>${h.ip && h.ip !== h.name ? `<span class="mono muted">${esc(h.ip)}</span>` : ""}</div>${h.link ? `<em>${how(h.link)}</em>` : ""}</li>`).join("")}</ol>
      ${p.sure ? "" : `<p class="muted">${t("ex.unsure")}</p>`}${p.routed ? `<p class="muted">${t("vl.rules")}</p>` : ""}`;
  }

  function cutBody() {
    const f = field("ex-cause", t("ex.cause"), cause), d = topo.data();
    if (missing(cause)) return f + other();
    if (!d) return f;
    if (!cause) {
      const w = weakest(d.nodes, d.extra_edges, routers, 5);
      return `${f}<p class="muted">${t("ex.cutHow")}</p>${w.length ? `<h4>${t("ex.weak")}</h4><div class="ex-weak">${w.map((x) => {
        const n = node(x.id); return `<button type="button" data-cause="${esc(x.id)}"><span class="ex-ic" style="--c:var(--${esc(n.status)})">${App.roleIcon(n.role)}</span><span><b>${esc(label(n))}</b><small>${t("ex.holds", { n: x.n })}${x.servers ? `, ${t("ex.holdsSrv", { n: x.servers })}` : ""}</small></span><i style="--w:${Math.round((x.n / w[0].n) * 100)}%"></i></button>`; }).join("")}</div>` : ""}`;
    }
    const r = impact(d.nodes, d.extra_edges, routers, cause), n = node(cause), who = `<b>${esc(label(n))}</b>`;
    const notes = [];
    if (r.wan) notes.push(t("ex.wanLan"));
    if (r.vlans.length > 1) notes.push(t("ex.vlans", { v: esc(r.vlans.join(", ")) }));
    if (!r.wan && r.dcAll) notes.push(t("ex.dcAll")); else if (!r.wan && r.dcCut.length) notes.push(t("ex.dcSome", { a: names(r.dcCut, 2), b: names(r.dcLeft, 2) }));
    if (["esxi", "hypervisor"].includes(n.role) && r.lost.length) notes.push(t("ex.ha"));
    if (r.saved.length) notes.push(t("ex.saved", { n: r.saved.length, l: names(r.saved, 3) }));
    const total = r.lost.length, big = r.wan ? t("ex.wan") : total ? t("ex.cutN", { n: total }) : t("ex.cut0");
    const cats = Object.entries(r.by).sort((a, b) => b[1] - a[1]).map(([k, v]) => { const g = t(`grp.${k}`) instanceof Array ? t(`grp.${k}`) : k === "servers" ? [t("ex.srv1"), t("ex.srvN")] : k === "network" ? [t("ex.net1"), t("ex.netN")] : t("grp.other"); return `<span><b>${v}</b> ${esc(g[v > 1 ? 1 : 0])}</span>`; }).join("");
    return `${f}<div class="ex-verdict" style="--c:var(--${r.wan || total ? "down" : "up"})"><strong>${big}</strong><small>${t(total || r.wan ? "ex.ifDown" : "ex.ifDown0", { n: who })}</small></div>
      ${!r.wan && cats ? `<div class="ex-cats">${cats}</div>` : ""}
      ${!r.wan && r.servers.length ? `<h4>${t("ex.servers")}</h4><p class="ex-names">${names(r.servers, 12)}</p>` : ""}
      ${notes.length ? `<ul class="ex-notes">${notes.map((x) => `<li>${x}</li>`).join("")}</ul>` : ""}
      <p class="muted">${t("ex.cutNote")}</p><button type="button" class="sm" data-cause="">${t("ex.back")}</button>`;
  }

  // ------------------------------------------------------------ rejouer
  const start = () => now - days * 86400;
  const when = (s) => new Date(s * 1000).toLocaleString(I18n.locale, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  function replayBody() {
    const pc = (e) => ((e.t - start()) / (now - start())) * 100;
    return `<div class="ex-play"><button type="button" class="ex-pp" id="ex-pp" aria-label="${esc(t("ex.play"))}" ${events.length ? "" : "disabled"}>${svg("play")}</button>
        <div class="ex-now"><b id="ex-when"></b><span id="ex-say"></span></div>
        <div class="seg ex-days" role="group" aria-label="${esc(t("ex.period"))}">${[1, 7, 30].map((n) => `<button type="button" data-days="${n}" class="${n === days ? "on" : ""}" aria-pressed="${n === days}">${t(`ex.d${n}`)}</button>`).join("")}</div></div>
      <div class="ex-line"><div class="ex-marks" aria-hidden="true">${[...events].sort((a, b) => (a.kind === "down") - (b.kind === "down")).map((e) => `<i style="left:${pc(e).toFixed(2)}%;--c:var(--${App.HCOLOR[e.kind] || "info"})"></i>`).join("")}</div>
        <input type="range" id="ex-at" min="0" max="1000" step="1" value="1000" aria-label="${esc(t("ex.moment"))}"></div>`;
  }
  function wireReplay() {
    const r = $("#ex-at");
    r.addEventListener("input", () => { stop(); seek(+r.value >= 1000 ? now : start() + (r.value / 1000) * (now - start())); });
    $("#ex-pp").addEventListener("click", () => (playing ? stop() : play()));
    $$("[data-days]", box).forEach((b) => b.addEventListener("click", () => { days = +b.dataset.days; open("replay", true); }));
    seek(clock, true);
  }
  function seek(t1, quiet) {
    const was = last && last.t, shown = events.filter((e) => e.t <= t1);
    clock = t1; last = t1 >= now ? null : shown[shown.length - 1] || null;
    const r = $("#ex-at"), k = (t1 - start()) / (now - start());
    if (r) { if (document.activeElement !== r || playing) r.value = Math.round(k * 1000); r.style.setProperty("--k", `${k * 100}%`); r.setAttribute("aria-valuetext", t1 >= now ? t("ex.live") : when(t1)); }
    $("#ex-when").textContent = t1 >= now ? t("ex.live") : when(t1);
    const count = events.filter((e) => e.kind === "down").length;
    $("#ex-say").innerHTML = t1 >= now ? (events.length ? t("ex.said", { n: events.length, d: count }) : t("ex.quiet")) : last ? App.eventText(last) : t("ex.before");
    if (!quiet && (last && last.t) !== was || t1 >= now) topo.redraw(false);
  }
  /* chaque événement a droit au même temps : la nuit calme passe vite, la panne se regarde */
  function play() {
    const marks = [...new Set(events.map((e) => e.t))]; if (!marks.length) return;
    if (clock >= now - 1) clock = Math.max(start(), marks[0] - (now - start()) * 0.02);
    const t0 = clock, stops = [t0, ...marks.filter((x) => x > t0), now], step = Math.min(1500, Math.max(650, 26000 / stops.length)), b0 = performance.now();
    $("#ex-pp").innerHTML = svg("pause"); $("#ex-pp").setAttribute("aria-label", t("ex.pause")); seek(t0);
    const tick = (n) => {
      const k = (n - b0) / step, i = Math.floor(k);
      if (i >= stops.length - 1) { stop(); seek(now); return; }
      const q = Math.min(1, (k - i) / 0.45);                        // on glisse vers l'événement, puis on s'y arrête
      seek(stops[i] + (stops[i + 1] - stops[i]) * (fx() ? q * (2 - q) : 1));
      playing = requestAnimationFrame(tick);
    };
    playing = requestAnimationFrame(tick);
  }
  function stop() { if (playing) cancelAnimationFrame(playing); playing = null; const b = $("#ex-pp"); if (b) { b.innerHTML = svg("play"); b.setAttribute("aria-label", t("ex.play")); } }

  /* la carte vient d'être relue : le panneau suit, sans gêner quelqu'un qui écrit dedans */
  function refreshed(first) { if (mode && mode !== "replay" && (first || !box.contains(document.activeElement))) draw(); }

  /* les deux boutons d'une fiche */
  const actions = (n) => (real(n) && n.role !== "internet" ? `<a href="#/topology?view=map&from=${encodeURIComponent(n.id)}">${svg("route")}${t("ex.path")}</a><a href="#/topology?view=map&cut=${encodeURIComponent(n.id)}">${svg("unplug")}${t("ex.cutThis")}</a>` : "");
  return { lib, buttons, mount, unmount, view, paint, tap, refreshed, actions, busy: () => !!mode, framed: () => (mode === "path" && !!from) || (mode === "cut" && !!cause) };
})();
