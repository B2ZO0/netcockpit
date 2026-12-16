/* Schéma pour le papier : la topologie en pages A4 paysage, une par bâtiment (plus si besoin), en SVG.
   Fonction pure, sans DOM : pages(graph, opts) renvoie [{ title, svg }]. Tout est dessiné : pas de police, d'image ni de script
   extérieur dans le fichier. Les noms viennent du réseau (DNS, SNMP, NetBIOS…) : chaque texte passe par xml(). */
"use strict";
const Paper = (() => {
  const W = 1123, H = 794, M = 36, HEAD = 62, FOOT = 26;                  // A4 paysage à 96 points par pouce
  const TOP = M + HEAD, BOTTOM = H - M - FOOT;
  const BW = 156, BH = 44, GX = 40, GY = 10, COL = BW + GX;                // boîte d'équipement, espace entre colonnes et entre lignes
  const LH = 13.5, LP = 9, LC = 196;                                      // liste d'équipements : ligne, marge, largeur d'une colonne
  const INK = "#1b1e2c", SOFT = "#5a6076", LINE = "#8a90a6", RULE = "#d5d8e2", ACCENT = "#6a4cf0";
  const EDGE = { network: "#4b5064", servers: "#6a4cf0", net: "#0b6f9c" };
  const FONT = "font-family=\"Arial, Helvetica, sans-serif\"";

  const xml = (s) => String(s ?? "").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f￾￿]/g, "").replace(/[\ud800-\udbff](?![\udc00-\udfff])|(^|[^\ud800-\udbff])[\udc00-\udfff]/g, "$1")
    .replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // largeur approchée d'un texte en Arial : assez juste pour couper un nom trop long, sans mesurer dans une page
  const width = (s, size) => [...String(s)].reduce((w, c) => w + (/[iljtfrI.,:;|'!()[\]/ -]/.test(c) ? 0.31 : /[MWmw@%]/.test(c) ? 0.87 : /[A-Z0-9_#&]/.test(c) ? 0.64 : 0.54), 0) * size;
  function cut(s, max, size) {
    s = String(s ?? "");
    if (width(s, size) <= max) return s;
    let a = [...s];
    while (a.length > 1 && width(a.join("") + "…", size) > max) a.pop();
    return a.join("") + "…";
  }
  const n1 = (v) => Math.round(v * 10) / 10;
  const text = (x, y, s, size, o = {}) => `<text x="${n1(x)}" y="${n1(y)}" ${FONT} font-size="${size}"${o.bold ? ' font-weight="700"' : ""} fill="${o.fill || INK}"${o.anchor ? ` text-anchor="${o.anchor}"` : ""}>${xml(s)}</text>`;
  const ipKey = (ip) => (/^\d+\.\d+\.\d+\.\d+$/.test(ip || "") ? ip.split(".").map((x) => x.padStart(3, "0")).join(".") : "~" + (ip || ""));
  const byPort = (a, b) => String(a.link || "~").localeCompare(String(b.link || "~"), "en", { numeric: true }) || ipKey(a.ip).localeCompare(ipKey(b.ip)) || String(a.name).localeCompare(String(b.name));

  /* opts : { t(key, vars), name(s), icon(role) -> tracés SVG fixes de l'interface, org, date, site (un seul bâtiment) } */
  function pages(graph, opts) {
    const t = opts.t, nm = opts.name || ((s) => s);
    const nodes = graph.nodes.filter((n) => n.id !== undefined), byId = new Map(nodes.map((n) => [n.id, n]));
    const kids = new Map();
    nodes.forEach((n) => { if (n.parent != null && byId.has(n.parent)) (kids.get(n.parent) || kids.set(n.parent, []).get(n.parent)).push(n); });
    const plain = (n) => !["internet", "isp", "site"].includes(n.role);
    const siteNames = [...new Set(nodes.filter((n) => plain(n) && n.site).map((n) => n.site))];
    const order = opts.sites || [];
    siteNames.sort((a, b) => ((order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99)) || String(a).localeCompare(String(b)));
    const wanted = opts.site ? siteNames.filter((s) => s === opts.site) : siteNames;
    const out = [];

    const icon = (role, x, y, size, color) => `<g transform="translate(${n1(x)} ${n1(y)}) scale(${size / 24})" fill="none" stroke="${color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${opts.icon ? opts.icon(role) : ""}</g>`;
    const color = (n) => (n.role === "subnet" ? EDGE.net : EDGE[n.category] || EDGE.network);

    function box(n, x, y, o = {}) {
      const c = o.again ? LINE : color(n), sub = [n.role === "subnet" ? n.subnet : n.ip !== n.name ? n.ip : "", n.link === "Wi-Fi" ? n.link : n.link ? t("pa.port", { p: String(n.link).replace(/^Port /, "") }) : "", o.elsewhere ? t("pa.in", { s: nm(n.site) }) : ""].filter(Boolean).join(" · ");
      const l2 = o.again ? t("pa.again") : sub || (opts.role ? opts.role(n) : "");
      return `<g><rect x="${n1(x)}" y="${n1(y)}" width="${BW}" height="${BH}" rx="7" fill="#ffffff" stroke="${c}" stroke-width="${o.again ? 1 : 1.5}"${o.again || o.elsewhere || n.role === "subnet" ? ' stroke-dasharray="5 3"' : ""}/>`
        + icon(n.role, x + 8, y + 13, 18, c) + text(x + 32, y + 19, cut(nm(n.name) || n.ip, BW - 38, 11), 11, { bold: true, fill: o.again ? SOFT : INK })
        + text(x + 32, y + 33, cut(l2, BW - 38, 9.5), 9.5, { fill: SOFT }) + `</g>`;
    }

    // une page : en-tête, pied, contenu ajouté au fil du dessin
    function sheet(title, sub) {
      const p = { title, body: [], trunk: [] };
      p.head = text(M, M + 18, cut(title, 640, 19), 19, { bold: true }) + text(M, M + 36, cut(sub, 780, 11), 11, { fill: SOFT })
        + (opts.org ? text(W - M, M + 18, cut(opts.org, 320, 13), 13, { bold: true, anchor: "end" }) : "")
        + text(W - M, M + 36, opts.date || "", 11, { fill: SOFT, anchor: "end" })
        + `<path d="M${M} ${M + 48}H${W - M}" stroke="${ACCENT}" stroke-width="2"/>`;
      out.push(p);
      return p;
    }

    // --------------------------------------------------------- page d'ensemble : le chemin vers Internet, puis les bâtiments
    const count = (list) => ["network", "servers", "workstations", "printers", "phones", "cameras", "mobile", "other"]
      .map((k) => [k, list.filter((n) => n.category === k && n.role !== "subnet" && n.role !== "group").length]).filter(([, v]) => v);
    function overview() {
      const p0 = () => sheet(t("pa.all"), t("pa.allSub", { n: wanted.length, d: nodes.filter((n) => plain(n) && n.role !== "subnet").length }));
      let p = p0(), x = M, y = TOP + 8;
      const start = nodes.find((n) => n.role === "internet"), path = [];
      for (let n = start; n && path.length < 5; n = (kids.get(n.id) || []).find((c) => ["isp", "firewall", "router", "gateway"].includes(c.role))) path.push(n);
      path.forEach((n, i) => {
        if (i) p.body.push(`<path d="M${x - GX} ${y + BH / 2}H${x}" stroke="${ACCENT}" stroke-width="2"/>`);
        p.body.push(box(n, x, y)); x += COL;
      });
      y += BH + 28;
      const cw = (W - 2 * M - 2 * 18) / 3;
      let col = 0, rowH = 0;
      wanted.forEach((s) => {
        const list = nodes.filter((n) => plain(n) && n.site === s), nets = list.filter((n) => n.role === "subnet");
        const shown = nets.slice(0, 7), cats = count(list), h = 44 + shown.length * 15 + (nets.length > 7 ? 15 : 0) + 12 + Math.ceil(cats.length / 2) * 15 + 12;
        if (col === 3) { col = 0; y += rowH + 18; rowH = 0; }
        if (y + h > BOTTOM) { p = p0(); y = TOP + 8; col = 0; rowH = 0; }
        const bx = M + col * (cw + 18);
        let ty = y + 24;
        p.body.push(`<rect x="${n1(bx)}" y="${n1(y)}" width="${n1(cw)}" height="${n1(h)}" rx="10" fill="#ffffff" stroke="${LINE}"/>`, icon("site", bx + 12, y + 11, 18, ACCENT), text(bx + 38, ty, cut(nm(s), cw - 50, 13.5), 13.5, { bold: true }));
        ty += 22;
        shown.forEach((n) => { p.body.push(text(bx + 14, ty, cut(n.subnet || n.name, 110, 10.5), 10.5), text(bx + 128, ty, cut(nm(n.name) === n.subnet ? "" : nm(n.name), cw - 140, 10.5), 10.5, { fill: SOFT })); ty += 15; });
        if (nets.length > 7) { p.body.push(text(bx + 14, ty, t("pa.more", { n: nets.length - 7 }), 10.5, { fill: SOFT })); ty += 15; }
        p.body.push(`<path d="M${n1(bx + 14)} ${n1(ty - 6)}H${n1(bx + cw - 14)}" stroke="${RULE}"/>`);
        ty += 10;
        cats.forEach(([k, v], i) => p.body.push(text(bx + 14 + (i % 2) * (cw / 2 - 8), ty + Math.floor(i / 2) * 15, `${v}  ${t(`cat.${k}`)}`, 10.5)));
        rowH = Math.max(rowH, h); col += 1;
      });
    }

    // --------------------------------------------------------- un bâtiment : l'arbre de gauche à droite, les équipements en listes
    function building(s) {
      const mine = nodes.filter((n) => plain(n) && n.site === s), ids = new Set(mine.map((n) => n.id));
      const inside = (n) => (kids.get(n.id) || []).filter((c) => plain(c));
      const branch = (n) => inside(n).some((c) => !c.site || ids.has(c.id)) || n.role === "subnet" || ["switch", "firewall", "router", "gateway", "esxi", "hypervisor"].includes(n.role);
      const roots = mine.filter((n) => { const p = byId.get(n.parent); return !p || !ids.has(p.id); })
        .sort((a, b) => (a.role === "subnet") - (b.role === "subnet") || ipKey(a.ip || a.subnet).localeCompare(ipKey(b.ip || b.subnet)));
      const nets = mine.filter((n) => n.role === "subnet").map((n) => n.subnet).filter(Boolean);
      const sub = [nets.join("  ·  "), t("pa.devices", { n: mine.filter((n) => n.role !== "subnet").length })].filter(Boolean).join("   —   ");
      let first = true, p, y;
      const maxDepth = Math.floor((W - 2 * M - BW) / COL);
      const open = () => { p = sheet(nm(s) + (first ? "" : ` (${t("pa.next")})`), sub); first = false; y = TOP + 6; };
      const colX = (d) => M + Math.min(d, maxDepth) * COL;
      open();
      const chain = [];                       // ancêtres de ce qu'on dessine : [{ n, depth, page, y }]
      const again = () => {                   // page suivante : les ancêtres reviennent, en pointillés, sur la première ligne
        open();
        chain.forEach((a) => { p.body.push(box(a.n, colX(a.depth), y, { again: true })); a.page = p; a.y = y; if (a.depth && a.depth <= maxDepth) wire(a.depth, y, chain[chain.indexOf(a) - 1], a.n); });
      };
      function wire(depth, toY, from, n) {    // trait depuis le parent : horizontal, ou en équerre s'il est plus haut
        if (!from || from.page !== p || depth > maxDepth) return;
        const x0 = colX(from.depth) + BW, xm = x0 + GX / 2, x1 = colX(depth), y0 = from.y + BH / 2, y1 = toY + BH / 2;
        const dash = (n.link_kind === "lan" || n.link_kind === "wifi") && n.role !== "subnet" ? ' stroke-dasharray="4 3"' : "";
        p.body.push(`<path d="M${n1(x0)} ${n1(y0)}H${n1(xm)}V${n1(y1)}H${n1(x1)}" fill="none" stroke="${LINE}" stroke-width="1.2"${dash}/>`);
      }
      const room = (h) => { if (y + h > BOTTOM) again(); };

      function list(rows, depth, from) {      // équipements sans rien derrière : une liste encadrée, sur la largeur qui reste
        let i = 0;
        const x = Math.min(colX(depth), W - M - LC), cols = Math.max(1, Math.floor((W - M - x) / LC)), fw = cols * LC > W - M - x ? W - M - x : cols * LC;
        while (i < rows.length) {
          if (y + LH * 2 + LP * 2 > BOTTOM) again();
          const fit = Math.max(1, Math.floor((BOTTOM - y - LP * 2) / LH)), left = rows.length - i;
          const nc = Math.min(cols, left), per = Math.min(fit, Math.ceil(left / nc)), take = rows.slice(i, i + per * nc), used = Math.ceil(take.length / per);
          const h = Math.max(BH, per * LH + LP * 2), w = used === cols ? fw : used * LC;
          wire(depth, y, from, take[0].link_kind === "lan" ? { link_kind: "lan" } : {});
          p.body.push(`<rect x="${n1(x)}" y="${n1(y)}" width="${n1(w)}" height="${n1(h)}" rx="7" fill="#fafbfd" stroke="${RULE}"/>`);
          take.forEach((n, k) => {
            const cx = x + Math.floor(k / per) * LC + 8, cy = y + LP + (k % per) * LH + 9.5, port = n.link ? cut(String(n.link).replace(/^Port /, ""), 34, 8) : "";
            const ip = n.ip && n.name !== n.ip ? n.ip : "", pw = port ? 36 : 0;
            p.body.push(icon(n.role, cx, cy - 8.5, 10, color(n)), (port ? text(cx + 14, cy, port, 8, { fill: ACCENT }) : ""),
              text(cx + 14 + pw, cy, cut(nm(n.name) || n.ip, LC - 22 - pw - (ip ? 72 : 8), 9), 9), ip ? text(cx + LC - 14, cy, ip, 8.5, { fill: SOFT, anchor: "end" }) : "");
          });
          i += take.length; y += h + GY;
        }
      }

      const done = new Set();
      function draw(n, depth, from) {
        if (done.has(n.id)) return;           // boucle entre switchs : chacun n'est dessiné qu'une fois
        done.add(n.id);
        room(BH);
        const me = { n, depth, page: p, y };
        p.body.push(box(n, colX(depth), y)); wire(depth, y, from, n);
        const all = inside(n).filter((c) => !done.has(c.id)).sort(byPort);
        const far = all.filter((c) => c.site && !ids.has(c.id)), here = all.filter((c) => !c.site || ids.has(c.id));       // sans bâtiment connu (VM éteinte) : avec son parent
        const deep = here.filter((c) => branch(c)), flat = here.filter((c) => !branch(c));
        if (!all.length) { y += BH + GY; return; }
        chain.push(me);
        far.forEach((c) => { room(BH); p.body.push(box(c, colX(depth + 1), y, { elsewhere: true })); wire(depth + 1, y, me, c); y += BH + GY; });
        deep.forEach((c) => draw(c, depth + 1, me));
        if (flat.length) { flat.forEach((c) => done.add(c.id)); list(flat, depth + 1, me); }
        chain.pop();
      }
      roots.filter(branch).forEach((n) => draw(n, 0, null));
      const loose = roots.filter((n) => !branch(n));
      if (loose.length) list(loose.sort(byPort), 0, null);
    }

    if (!opts.site && wanted.length) overview();
    wanted.forEach(building);
    return out.map((p, i) => ({
      title: p.title,
      svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}"><rect width="${W}" height="${H}" fill="#ffffff"/>${p.head}${p.body.join("")}`
        + `<path d="M${M} ${H - M - 16}H${W - M}" stroke="${RULE}"/>` + text(M, H - M, t("pa.foot"), 9, { fill: SOFT }) + text(W - M, H - M, t("pa.page", { a: i + 1, b: out.length }), 9, { fill: SOFT, anchor: "end" }) + `</svg>`,
    }));
  }

  // un seul fichier : les pages l'une sous l'autre
  function file(list) {
    const gap = 24, h = list.length * H + (list.length - 1) * gap;
    if (list.length === 1) return list[0].svg;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${h}" width="${W}" height="${h}">${list.map((p, i) => p.svg.replace("<svg ", `<svg y="${i * (H + gap)}" `)).join("")}</svg>`;
  }

  return { pages, file, W, H, width, cut };
})();
if (typeof module !== "undefined") module.exports = Paper;
