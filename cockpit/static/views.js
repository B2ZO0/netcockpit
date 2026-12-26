/* Vues : vue d'ensemble, VMware, switchs, inventaire, alertes, services */
"use strict";
(() => {
  const { icon, roleIcon, roleLabel, esc, $, $$, fmt, bar, meter, lamp, segBar, spark, areaChart, statusBadge, sevBadge, api } = App;
  const CAT_ICON = { servers: "server", workstations: "windows", printers: "printer", phones: "phone", cameras: "camera", network: "switch", mobile: "mobile", other: "monitor" };
  const sevVar = (s) => `var(--${s === "critical" ? "down" : s === "warning" ? "warning" : "info"})`;

  function bindNodes(root) { $$("[data-node]", root).forEach((el) => el.addEventListener("click", (e) => { e.stopPropagation(); App.openNode(el.dataset.node); })); }

  // « Je m'en occupe » : le bouton, ou qui l'a pris (on peut le rendre). Sur l'écran télé : seulement qui l'a pris.
  function ackHtml(a, act) {
    if (a.ack) {
      const who = `<span class="ack-av">${esc((a.ack.by || "?").charAt(0).toUpperCase())}</span>${t("ack.by", { by: esc(a.ack.by), t: fmt.time(a.ack.at) })}`;
      return act ? `<button type="button" class="ack-chip" data-unack="${esc(a.id)}" title="${esc(t("ack.release"))}">${who}</button>` : `<span class="ack-chip">${who}</span>`;
    }
    return act && a.id ? `<button type="button" class="ack-btn" data-ack="${esc(a.id)}">${icon("hand")}${t("ack.take")}</button>` : "";
  }
  const muteBtn = (a, act) => (act && a.id && !a.muted ? `<button type="button" class="mute-btn" data-mute="${esc(a.id)}" aria-label="${esc(t("mute.title"))}" title="${esc(t("mute.title"))}">${icon("bellOff")}</button>` : "");
  function alertItem(a, withDesc, act = true) {
    return `<div class="aitem" ${a.node ? `data-node="${esc(a.node)}"` : ""} ${a.id ? `data-aid="${esc(a.id)}"` : ""}><span class="sev" style="background:${sevVar(a.severity)}"></span>
      <div><b>${App.alertText(a)}</b><div class="meta">${sevBadge(a.severity)}${a.node_name ? `<span>${esc(a.node_name)}${a.node_ip ? ` <span class="mono">${esc(a.node_ip)}</span>` : ""}</span>` : ""}
      ${a.site ? `<span>${esc(I18n.name(a.site))}</span>` : ""}<span class="badge b-src">${esc(a.source)}</span></div>
      ${withDesc && a.description ? `<div class="muted" style="font-size:12px;margin-top:4px">${esc(a.description)}</div>` : ""}</div>
      <div class="when">${a.since ? fmt.ago(a.since) : ""}<span class="when-act">${a.muted ? "" : ackHtml(a, act)}${muteBtn(a, act)}</span></div></div>`;
  }
  // « 1 absent, 5 éteints » : chaque nombre accorde son mot
  const absentOff = (s) => t("g.absentOff", { a: t("g.absentN", { n: s.absent }), o: t("g.offN", { n: s.off }) });
  function askName(done) {
    const body = $("#modal-body");
    body.innerHTML = `<h2>${t("ack.who")}</h2><p class="muted">${t("ack.whoSub")}</p>
      <form id="ack-form" class="ack-form"><label><span class="muted">${t("lk.me")}</span><input id="ack-name" maxlength="30" autocomplete="given-name" required></label>
      <button type="submit" class="ai">${t("ack.take")}</button></form>`;
    $("#modal").classList.remove("hidden"); $("#ack-name").focus();
    $("#ack-form").addEventListener("submit", (e) => {
      e.preventDefault(); const v = $("#ack-name").value.trim(); if (!v) return;
      Look.set({ me: v }); $("#modal").classList.add("hidden"); done(v);
    });
  }
  async function ack(id, release) {
    const send = async (by) => {
      try { await App.post("api/ack", release ? { id, release: true } : { id, by }); App.toast(t(release ? "ack.released" : "ack.done")); }
      catch (e) { App.toast(t(e.status === 401 || e.status === 403 ? "ack.readonly" : "ack.failed")); }
      App.refresh && App.refresh(false);
    };
    if (release) return send();
    const me = typeof Look !== "undefined" ? Look.get().me : "";
    if (me) send(me); else askName(send);
  }
  // « Masquer » : 1 h, 24 h, une durée au choix ou pour toujours, pour toute l'équipe ; revient si l'alerte s'aggrave
  function muteMenu(btn, id) {
    let m = $("#mute-menu");
    if (!m) { m = document.createElement("div"); m.id = "mute-menu"; m.className = "mute-menu hidden"; m.setAttribute("role", "dialog"); document.body.appendChild(m); }
    m.innerHTML = `<b>${t("mute.title")}</b>
      <button type="button" data-for="1h">${t("mute.1h")}</button><button type="button" data-for="24h">${t("mute.24h")}</button>
      <form class="mm-custom"><label><span>${t("mute.custom")}</span><input type="number" min="1" max="90" value="3" aria-label="${esc(t("mute.custom"))}"></label>
        <select aria-label="${esc(t("mute.unit"))}"><option value="60">${t("mute.hours")}</option><option value="1440">${t("mute.days")}</option></select><button type="submit">${t("mute.ok")}</button></form>
      <button type="button" data-for="never" class="mm-never">${t("mute.never")}</button><small>${t("mute.note")}${App.state.features && App.state.features.light ? "" : ` ${t("mute.noteQuiet")}`}</small>`;
    const r = btn.getBoundingClientRect();
    m.classList.remove("hidden");
    m.style.top = `${Math.min(window.innerHeight - m.offsetHeight - 10, r.bottom + 6)}px`;
    m.style.left = `${Math.max(10, Math.min(window.innerWidth - m.offsetWidth - 10, r.right - m.offsetWidth))}px`;
    const go = (dur) => { m.classList.add("hidden"); mute(id, dur); };
    $$("[data-for]", m).forEach((b) => b.addEventListener("click", () => go(b.dataset.for)));
    $(".mm-custom", m).addEventListener("submit", (e) => {
      e.preventDefault();
      const n = Math.max(1, Math.min(90, parseInt($("input", m).value, 10) || 1)), unit = parseInt($("select", m).value, 10);
      go(Math.min(n * unit, 90 * 1440));
    });
    const close = (e) => { if (e.type === "keydown" ? e.key === "Escape" : !m.contains(e.target)) { m.classList.add("hidden"); document.removeEventListener("mousedown", close, true); document.removeEventListener("keydown", close); } };
    setTimeout(() => { document.addEventListener("mousedown", close, true); document.addEventListener("keydown", close); });
    $("button", m).focus();
  }
  async function mute(id, dur, un) {
    const send = async (by) => {
      try {
        const r = await App.post("api/mute", un ? { id, unmute: true } : { id, by, for: dur });
        // quiet false : Alertmanager n'a pas répondu ; absent ou null : pas de notifications à couper (installation légère, démo)
        App.toast(t(un ? (r.quiet ? "mute.stillQuiet" : "mute.shown") : r.quiet === false ? "mute.noisy" : r.quiet ? "mute.quiet" : "mute.done"));
      }
      catch (e) { App.toast(t(e.status === 401 || e.status === 403 ? "ack.readonly" : "ack.failed")); }
      App.refresh(false);
    };
    if (un) return send();
    const me = typeof Look !== "undefined" ? Look.get().me : "";
    if (me) send(me); else askName(send);
  }
  // un seul écouteur pour tous les écrans : « Je m'en occupe », « rendre », « Masquer », « Réafficher »
  document.getElementById("view").addEventListener("click", (e) => {
    const b = e.target.closest("[data-ack], [data-unack], [data-mute], [data-unmute]"); if (!b) return;
    e.stopPropagation(); e.preventDefault();
    if (b.dataset.mute) return muteMenu(b, b.dataset.mute);
    if (b.dataset.unmute) return mute(b.dataset.unmute, null, true);
    ack(b.dataset.ack || b.dataset.unack, !!b.dataset.unack);
  }, true);
  // écran ou carte sans rien à montrer : une icône, une phrase, et quoi faire
  const empty = (ic, txt, hint = "") => `<div class="empty">${icon(ic)}<b>${txt}</b>${hint ? `<span class="muted">${hint}</span>` : ""}</div>`;
  const nothing = (ic, txt) => `<div class="nothing">${icon(ic)}<span>${txt}</span></div>`;       // la même chose dans une carte
  const calm = (txt) => `<div class="calm">${icon("check")}<b>${txt}</b></div>`;

  // ================================================================ VUE D'ENSEMBLE
  let graphCache = { t: 0, site: null, d: null };
  // « Ça va arriver » : one line per thing that will happen, with how sure it is
  function upWhen(u) {
    if (u.days == null) return fmt.pct(u.pct);
    if (u.kind === "cert") return t("up.expIn", { n: Math.max(0, Math.round(u.days)) });
    if (u.days < 1) return t("up.fullInH", { n: Math.max(1, Math.round(u.days * 24)) });
    const a = Math.floor(u.days), b = Math.round(u.days_hi || u.days);
    return b - u.days >= 1 ? t("up.fullRange", { a, b }) : t("up.fullIn", { n: Math.max(1, a) });
  }
  function upSub(u) {
    if (u.kind === "cert") return esc(u.what || "");
    if (u.kind === "datastore") return t("up.dsSub");
    const rate = u.basis === "runaway" ? t("up.perHour", { v: fmt.bytes(u.per_hour) }) : t("up.perDay", { v: fmt.bytes(u.per_day) });
    const why = t("up.why." + (u.basis || "trend"), { n: u.since });
    return [why, rate, u.pct != null ? t("up.used", { pct: fmt.pct(u.pct) }) : ""].filter(Boolean).join(" · ");
  }
  // fullest moment of each day, then where it goes: dashed up to full, between the soonest and the latest date
  function upSpark(u) {
    const s = u.spark || [];
    if (s.length < 2 || u.days == null) return "";
    const W = 300, H = 40, n = s.length - 1, ahead = Math.min(Math.max(u.days_hi || u.days, u.days), 30);
    const span = n + Math.max(ahead, 1), lo = Math.max(0, Math.min(...s) - 4);
    const X = (d) => ((d / span) * W).toFixed(1), Y = (v) => (H - 3 - ((Math.min(v, 100) - lo) / (100 - lo)) * (H - 6)).toFixed(1);
    const pts = s.map((v, i) => `${X(i)},${Y(v)}`).join(" ");
    const soon = n + Math.min(u.days, 30);
    return `<svg class="up-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">
      <line class="full" x1="0" y1="${Y(100)}" x2="${W}" y2="${Y(100)}"/>
      <polygon class="area" points="0,${H} ${pts} ${X(n)},${H}"/>
      <polygon class="cone" points="${X(n)},${Y(s[n])} ${X(soon)},${Y(100)} ${X(n + ahead)},${Y(100)}"/>
      <polyline class="past" points="${pts}"/>
      <line class="next" x1="${X(n)}" y1="${Y(s[n])}" x2="${X(soon)}" y2="${Y(100)}"/>
      <line class="now" x1="${X(n)}" y1="${Y(s[n])}" x2="${X(n)}" y2="${Y(s[n])}"/></svg>`;
  }
  function upItem(u) {
    const name = u.kind === "disk" ? t("up.disk", { name: esc(u.name), what: esc(u.what || "") }) : u.kind === "cert" ? t("up.cert", { name: esc(u.name) }) : t("up.ds", { name: esc(u.name) });
    const soon = u.days != null ? (u.days <= 7 ? "bad" : u.days <= 15 ? "warn" : "") : u.pct >= 90 ? "bad" : "warn";
    return `<div class="up-item ${u.node ? "click" : ""}${u.kind === "disk" ? " is-disk" : ""}" ${u.node ? `data-node="${esc(u.node)}"` : ""}>
      <div class="up-top"><b>${name}</b><span class="up-when ${soon}">${upWhen(u)}</span></div>
      ${u.kind === "disk" ? upSpark(u) : u.pct != null ? bar(u.pct, 80, 90) : ""}<small class="muted">${upSub(u)}</small></div>`;
  }

  const cardIn = (k, cls) => `data-card="${k}" class="${cls}${typeof Look !== "undefined" && Look.hidden(k) ? " off" : ""}"`;
  const hashView = () => new URLSearchParams(location.hash.split("?")[1] || "").get("view");            // onglet dans l'adresse : #/switches?view=vlans
  App.register("overview", {
    needs: () => ["api/overview", "api/setup"],
    async render(el, first) {
      const [d, su] = await Promise.all([api("api/overview"), api("api/setup").catch(() => null)]);
      const left = su ? App.setupBadge(su) : 0;
      App.setFeatures(d.features); App.setAlertCount(d.alerts_count);
      const s = d.stats, ac = d.alerts_count, light = d.features.light;
      $("#page-sub").textContent = App.state.site ? I18n.name(App.state.site) : App.allSites();
      const inetHop = d.internet_path.find((h) => h.role === "isp") || d.internet_path[d.internet_path.length - 2];
      const inetUp = (d.internet_path.find((h) => h.role === "internet") || {}).status;
      const ok = s.up + s.warning;
      const nSites = d.sites.filter((x) => x.name !== "Autres réseaux" && (!App.state.site || x.name === App.state.site)).length || 1;

      // 1. verdict
      const problems = ac.critical + ac.warning;
      const mood = inetUp === "down" || ac.critical ? "bad" : problems ? "warn" : "ok";
      const headline = inetUp === "down" ? t("ov.outage") : problems ? t("ov.problems", { n: problems }) : t("ov.nominal");
      const verdict = `<div class="verdict ${mood}"><span class="beacon"></span><div><h2>${esc(headline)}</h2>
        <div class="facts">${t("ov.facts", { total: s.total, n: nSites, w: (nSites === 1 ? App.words().one : App.words().many).toLowerCase(), t: fmt.time(d.features.last_scan) })}</div></div></div>`;

      // 2. route vers Internet (la « magenta line »)
      const path = d.internet_path.slice();
      const route = path.map((h, i) => {
        const hop = `<div class="hop" data-node="${esc(h.id)}"><div class="ring" style="--c:var(--${esc(h.status || "unknown")})">${roleIcon(h.role)}</div><b>${esc(App.nm(h.name))}</b><small class="mono">${esc(h.ip || roleLabel(h))}</small></div>`;
        if (i === path.length - 1) return hop;
        const next = path[i + 1];
        const lat = next.role === "internet" ? (d.internet_series.length ? d.internet_series[d.internet_series.length - 1][1] : null) : next.latency_ms;
        return hop + `<div class="leg ${h.status === "down" || next.status === "down" ? "down" : ""}"><span>${lat != null ? fmt.ms(lat) : ""}</span></div>`;
      }).join("");

      // 3. bande d'instruments
      const g = (cls, lab, ic, val, sub, extra = "", attrs = "") => `<div class="gauge ${cls}" ${attrs}><div class="lab">${icon(ic)}${lab}</div><div class="val">${val}</div><div class="sub">${sub}</div>${extra}</div>`;
      const gauges = [
        g(s.down ? "bad calm-val" : "", t("g.devices"), "network", `${ok}<small>${t("g.online", { n: s.total })}</small>`,
          s.down ? `<b style="color:var(--down)">${t("g.down", { n: s.down })}</b>, ${absentOff(s)}` : absentOff(s),
          segBar([{ v: s.up, c: "var(--up)" }, { v: s.warning, c: "var(--warning)" }, { v: s.down, c: "var(--down)" }, { v: s.absent + s.off, c: "var(--line2)" }])),
        g(`click ${ac.critical ? "bad" : ac.warning ? "warn" : ""}`, t("g.alerts"), "bell", problems,
          t("g.alertsSub", { c: t("g.critN", { n: ac.critical }), w: ac.warning, i: ac.info }), "", `data-go="#/alerts"`),
        g(inetUp === "down" ? "bad" : "", t("g.internet"), "globe", inetUp === "down" ? t("g.cut") : inetHop && inetHop.latency_ms != null ? fmt.ms(inetHop.latency_ms) : "OK",
          inetHop ? esc(App.nm(inetHop.name)) : t("g.noPath"), spark(d.internet_series, { w: 90, h: 26 })),
        light ? "" : g(d.agents.total && d.agents.alive < d.agents.total ? "bad" : "", t("g.agents"), "server", `${d.agents.alive}<small>/ ${d.agents.total}</small>`,
          d.agents.total ? (d.agents.alive < d.agents.total ? t("g.silent", { n: d.agents.total - d.agents.alive }) : t("g.allReport")) : t("g.noAgent")),
        d.vmware ? g(`click calm-val ${d.vmware.hosts_ok < d.vmware.hosts ? "bad" : d.vmware.alarms ? "warn" : ""}`, t("g.vmware"), "layers", `${d.vmware.vms_on}<small>${t("g.vmOn", { n: d.vmware.vms })}</small>`,
          t("g.vmSub", { ok: d.vmware.hosts_ok, h: d.vmware.hosts, ds: fmt.pct(d.vmware.datastore_max) }) + (d.vmware.alarms ? `, <b style="color:var(--warning)">${t("g.vmAlarms", { n: d.vmware.alarms })}</b>` : ""), "", `data-go="#/vmware"`)
          : (d.virt_detected ? g("click warn", t("g.vmware"), "layers", `<span style="font-size:17px">${t("g.vmSeen")}</span>`, esc(d.virt_detected), "", `data-go="#/setup"`) : ""),
        d.zabbix ? g(d.zabbix.problems ? "warn" : "", t("g.zabbix"), "alert", d.zabbix.up ? `${d.zabbix.problems}<small>${t("g.zProblems", { n: d.zabbix.problems })}</small>` : "—", d.zabbix.up ? t("g.zSub") : t("g.zDown"))
          : g("", t("g.lastScan"), "clock", fmt.time(d.features.last_scan), t("g.scanDur", { n: Math.round(d.features.scan_duration || 0) })),
      ].filter(Boolean);

      // 4. contenu
      const sites = d.sites.filter((x) => !App.state.site || x.name === App.state.site).map((st) => {
        const tt = st.stats;
        const cats = st.categories.map((c) => `<div class="cat">${icon(CAT_ICON[c.key] || "monitor")}<div><b>${c.total}</b><small>${esc(t(`cat.${c.key}`) || c.label)}</small>${c.down ? `<span class="warnc">${t("cat.down", { n: c.down })}</span>` : c.warning ? `<span class="warnc" style="color:var(--warning)">${t("cat.warn", { n: c.warning })}</span>` : c.absent ? `<small>${t("cat.absent", { n: c.absent })}</small>` : ""}</div></div>`).join("");
        return `<div class="site" data-site="${esc(st.name)}" title="${esc(t("site.open"))}"><div class="site-head">${roleIcon("site")}
          <div style="min-width:0"><h3>${esc(I18n.name(st.name))}</h3><div class="nets mono">${st.subnets.map(esc).join("  ") || t("site.noNets")}</div></div>
          <div class="right"><button type="button" class="sm b3d" data-b3d="${esc(st.name)}" title="${esc(t("bd.open3d"))}">${icon("cube")}<span>3D</span></button><span class="badge b-up">${lamp("up")}${t("site.online", { n: tt.up + tt.warning })}</span>${tt.down ? `<span class="badge b-down">${t("site.down", { n: tt.down })}</span>` : ""}${st.alerts ? `<span class="badge b-warning">${t("site.alerts", { n: st.alerts })}</span>` : ""}</div></div>
          <div class="cats">${cats}</div></div>`;
      }).join("");
      const servers = d.servers.slice().sort((a, b) => Math.max(b.cpu || 0, b.mem || 0, b.disk || 0) - Math.max(a.cpu || 0, a.mem || 0, a.disk || 0)).slice(0, 8);
      const cell = (v, w, c) => `<td style="width:21%">${bar(v, w, c)}<span class="muted" style="font-size:11px">${fmt.pct(v)}</span></td>`;
      const srvHtml = servers.length ? `<table class="t"><thead><tr><th>${t("col.server")}</th><th>CPU</th><th>RAM</th><th>${t("col.disk")}</th></tr></thead><tbody>${servers.map((x) =>
        `<tr class="row" data-node="${esc(x.id)}"><td><div class="namecell">${lamp(x.status)}<b>${esc(x.name)}</b></div></td>${cell(x.cpu, 75, 90)}${cell(x.mem, 85, 95)}${cell(x.disk, 80, 90)}</tr>`).join("")}</tbody></table>`
        : nothing("server", t("ov.noAgent"));
      const mutedLine = d.muted_count ? `<div class="muted-line">${icon("bellOff")}${t("mute.list", { n: d.muted_count })} <a href="#/alerts">${t("mute.see")}</a></div>` : "";
      const alerts = (d.alerts.length ? `<div class="alist">${d.alerts.slice(0, 7).map((a) => alertItem(a)).join("")}</div>` : calm(t("ov.noProblem"))) + mutedLine;
      const upc = (d.upcoming || []).length ? `<div class="up-list">${d.upcoming.map(upItem).join("")}</div>` : nothing("trend", t("up.none"));
      const news = d.new_devices.length ? `<div class="alist">${d.new_devices.slice(0, 6).map((n) => `<div class="aitem" data-node="${esc(n.id)}"><span class="sev" style="background:var(--info)"></span><div><b>${esc(n.name)}</b><div class="meta"><span class="mono">${esc(n.ip)}</span><span>${esc(roleLabel(n))}</span><span>${esc(I18n.name(n.site || ""))}</span></div></div><span></span></div>`).join("")}</div>`
        : nothing("check", t("ov.noNew"));
      const svc = d.services.length ? d.services.map((x) => `<div class="meter" style="grid-template-columns:1fr auto auto"><span>${lamp(x.up === 1 ? "up" : x.up === 0 ? "down" : "unknown")} ${esc(x.name)}</span>
        <span class="muted">${x.duration_ms != null ? x.duration_ms + " ms" : ""}</span><span class="${x.cert_days != null && x.cert_days < 15 ? "badge b-warning" : "muted"}">${x.cert_days != null ? t("ov.cert", { n: x.cert_days }) : ""}</span></div>`).join("")
        : nothing("globe", t("ov.noWeb"));

      // ce qui reste à déclarer : affiché tant que la config ne couvre pas ce que le cockpit voit
      const autoNets = d.features.auto_sites ? (d.sites[0] || {}).subnets || [] : [];
      const und = (d.undeclared || []).filter((u) => !autoNets.includes(u.subnet));
      const todo = d.features.auto_sites ? t("ov.auto", { nets: autoNets.map(esc).join(", ") || "?" })
        : und.length ? t("ov.undeclared", { list: und.map((u) => `<b class="mono">${esc(u.subnet)}</b> (${t("ov.devices_n", { n: u.count })})`).join(", ") }) : "";
      const setupLine = left ? `${t("su.remaining", { n: left })} <a href="#/setup">${t("su.see")}</a>` : "";
      const notice = todo || setupLine ? `<div class="notice todo">${todo ? `${todo} <a href="${App.guideUrl()}" target="_blank" rel="noopener">${t("ov.guide")} ↗</a>` : ""}${todo && setupLine ? "<br>" : ""}${setupLine}</div>` : "";
      el.innerHTML = `${verdict}${notice}
        <div class="hero">
          <div ${cardIn("route", "panel")}><h2>${t("ov.route")}<span class="hint">${t("ov.routeHint")}</span></h2><div class="route">${route}</div></div>
          <div ${cardIn("mini", "panel")}><h2>${t("ov.mini")}<span class="right"><a href="#/topology">${t("ov.openTopo")}</a></span></h2><div class="mini-wrap"><div id="mini"></div></div></div>
        </div>
        <div ${cardIn("gauges", gauges.length < 6 ? "gauges few" : "gauges")}>${gauges.join("")}</div>
        <div class="grid g-main mt">
          <div class="stack">
            <div ${cardIn("problems", "panel")}><h2>${t("ov.problemsTitle")}<span class="right"><a href="#/alerts">${t("ov.seeAll")}</a></span></h2>${alerts}</div>
            ${light && !d.upcoming.length ? "" : `<div ${cardIn("upcoming", "panel")}><h2>${icon("trend")}${t("up.title")}<span class="hint">${t("up.hint")}</span></h2>${upc}</div>`}
            ${light ? "" : `<div ${cardIn("busiest", "panel")}><h2>${t("ov.busiest")}<span class="right"><a href="#/inventory">${t("ov.inventory")}</a></span></h2>${srvHtml}</div>`}
          </div>
          <div class="stack">
            <div ${cardIn("sites", "panel")}><h2>${esc(App.words().many)}</h2>${sites}</div>
            <div ${cardIn("new", "panel")}><h2>${t("ov.new")}</h2>${news}</div>
            ${light ? "" : `<div ${cardIn("web", "panel")}><h2>${t("ov.web")}</h2>${svc}</div>`}
          </div>
        </div>`;
      if (typeof Look !== "undefined") Look.arrange(el);
      $$(".stack", el).forEach((st) => st.classList.toggle("off", ![...st.children].some((c) => !c.classList.contains("off"))));
      if (first && typeof Look !== "undefined") Look.enter(el);
      bindNodes(el);
      $$("[data-go]", el).forEach((c) => c.addEventListener("click", () => { location.hash = c.dataset.go; }));
      $$(".site", el).forEach((c) => c.addEventListener("click", () => { App.state.site = c.dataset.site; App.store.set("site", c.dataset.site); location.hash = "#/topology"; }));
      // le même bâtiment, en 3D étage par étage (vue Bâtiment)
      $$("[data-b3d]", el).forEach((b) => b.addEventListener("click", (e) => {
        e.stopPropagation();
        App.state.site = b.dataset.b3d; App.store.set("site", b.dataset.b3d);
        App.store.set("topo", Object.assign(App.store.get("topo", {}), { view: "building" }));
        location.hash = "#/topology?view=building";
      }));
      // mini-topologie (graphe rechargé au plus toutes les 60 s)
      try {
        if (!graphCache.d || Date.now() - graphCache.t > 60000 || graphCache.site !== App.state.site) graphCache = { t: Date.now(), site: App.state.site, d: await api("api/graph") };
        Topo.drawMini($("#mini"), graphCache.d);
      } catch (e) { /* la mini-carte est un bonus : la vue reste utilisable sans */ }
    },
    leave() { Topo.dropMini(); },
  });

  // ================================================================ MODE TÉLÉ
  // Pour l'écran au mur du service informatique : plusieurs pages qui défilent, lisibles de loin, sans menu.
  // Les données sont rechargées toutes les 20 s (comme les autres écrans) ; les pages tournent entre deux chargements.
  // #/tv?every=30 change la durée d'une page, #/tv?page=servers en fige une. ← → pour changer, Espace pour figer.
  // S'ouvre sans mot de passe depuis COCKPIT_TRUSTED_NETWORKS ; Échap ou ✕ pour revenir.
  const TV = { data: null, sw: null, page: 0, paused: false, rot: null, clock: null, keys: null, el: null, shownAt: 0 };
  const tvOpt = () => new URLSearchParams(location.hash.split("?")[1] || "");
  const tvPages = () => {
    const d = TV.data; if (!d) return [];
    const p = ["overview"];
    if (d.servers.length) p.push("servers");
    if (d.servers.some((x) => x.net_in != null) || (TV.sw && TV.sw.switches.length) || d.internet_series.length) p.push("network");
    if (d.alerts.length > 3) p.push("alerts");
    p.push("map");
    const off = typeof Look !== "undefined" ? Look.get().tvOff : [];
    // le bâtiment en 3D, une fois que l'équipe a enregistré ses étages (vue Bâtiment) ; ou épinglé par #/tv?page=building
    if (TV.bld && TV.bld.floors.length && (TV.bld.saved || tvOpt().get("page") === "building")) p.push("building");
    // pages retirées dans Personnaliser ; jamais toutes, et une page épinglée dans l'adresse se montre quand même
    const keep = p.filter((x) => !off.includes(x) || x === tvOpt().get("page"));
    return keep.length ? keep : ["overview"];
  };
  const tvBar = (v, warn, bad) => `<div class="tv-bar"><span style="width:${Math.max(0, Math.min(100, v || 0))}%;background:${v == null ? "var(--line2)" : v >= bad ? "var(--down)" : v >= warn ? "var(--warning)" : "var(--up)"}"></span></div>`;

  // A list of alerts as long as the screen allows: tvFit hides what does not fit and counts it in the last line.
  const tvList = (alerts, max) => `<div class="alist tv-alerts">${alerts.slice(0, max).map((a) => alertItem(a, false, false)).join("")}</div><div class="muted tv-more" data-total="${alerts.length}">${alerts.length > 1 ? t("tv.more", { n: alerts.length }) : ""}</div>`;

  function tvFit(root) {
    const z = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--tvz")) || 1;      // taille du texte : les mesures à l'écran en tiennent compte
    root.querySelectorAll(".tv-fit").forEach((box) => {
      const list = box.querySelector(".tv-alerts"), more = box.querySelector(".tv-more");
      if (!list || !more) return;
      const items = [...list.children], total = Number(more.dataset.total) || items.length;
      items.forEach((it) => { it.style.display = ""; });
      const bottom = box.getBoundingClientRect().bottom - (parseFloat(getComputedStyle(box).paddingBottom || 0) + more.offsetHeight + 8) * z;
      let shown = items.length;
      while (shown > 1 && items[shown - 1].getBoundingClientRect().bottom > bottom) items[--shown].style.display = "none";
      more.textContent = total > shown ? t("tv.more", { n: total - shown }) : "";
    });
    // servers: the cards that fit, in rows stretched to the height of the screen (at least 3 rows, so a few
    // servers keep the usual size); the others are counted in the last line
    root.querySelectorAll(".tv-srvs").forEach((grid) => {
      const cards = [...grid.children], css = getComputedStyle(grid);
      const cols = css.gridTemplateColumns.split(" ").filter(Boolean).length || 1, gap = parseFloat(css.rowGap) || 0;
      cards.forEach((c) => { c.style.display = ""; });
      grid.style.gridTemplateRows = "none";
      const h = Math.max(1, ...cards.map((c) => c.offsetHeight));
      const fit = Math.max(1, Math.floor((grid.clientHeight + gap) / (h + gap)));
      const keep = Math.min(cards.length, fit * cols);
      cards.forEach((c, i) => { c.style.display = i < keep ? "" : "none"; });
      grid.style.gridTemplateRows = `repeat(${Math.min(fit, Math.max(3, Math.ceil(keep / cols)))}, minmax(0, 1fr))`;
      const more = grid.nextElementSibling, total = Number(grid.dataset.total) || cards.length;
      if (more && more.classList.contains("tv-more")) more.textContent = total > keep ? t("tv.moreSrv", { n: total - keep }) : "";
    });
    // sites: what each one holds only if every site still fits
    root.querySelectorAll(".tv-sites").forEach((box) => {
      const cats = box.querySelectorAll(".tv-cats");
      cats.forEach((c) => { c.style.display = ""; });
      if (box.scrollHeight > box.clientHeight + 1) cats.forEach((c) => { c.style.display = "none"; });
    });
  }

  function tvPage(name) {
    const d = TV.data, s = d.stats, ac = d.alerts_count;
    const inetUp = (d.internet_path.find((h) => h.role === "internet") || {}).status;
    const inetHop = d.internet_path.find((h) => h.role === "isp") || d.internet_path[d.internet_path.length - 2];
    const problems = ac.critical + ac.warning;
    const tile = (cls, lab, val, sub) => `<div class="tv-tile ${cls}"><div class="lab">${lab}</div><div class="val">${val}</div><div class="sub">${sub}</div></div>`;
    if (name === "overview") {
      const tiles = [
        tile(s.down ? "bad" : "", t("g.devices"), `${s.up + s.warning}<small>/ ${s.total}</small>`, s.down ? t("g.down", { n: s.down }) : absentOff(s)),
        tile(ac.critical ? "bad" : ac.warning ? "warn" : "", t("g.alerts"), problems, t("g.alertsSub", { c: t("g.critN", { n: ac.critical }), w: ac.warning, i: ac.info })),
        tile(inetUp === "down" ? "bad" : "", t("g.internet"), inetUp === "down" ? t("g.cut") : inetHop && inetHop.latency_ms != null ? fmt.ms(inetHop.latency_ms) : "OK", inetHop ? esc(App.nm(inetHop.name)) : ""),
        d.agents.total ? tile(d.agents.alive < d.agents.total ? "bad" : "", t("g.agents"), `${d.agents.alive}<small>/ ${d.agents.total}</small>`,
          d.agents.alive < d.agents.total ? t("g.silent", { n: d.agents.total - d.agents.alive }) : t("g.allReport")) : "",
        d.vmware ? tile(d.vmware.hosts_ok < d.vmware.hosts ? "bad" : d.vmware.alarms ? "warn" : "", t("g.vmware"), `${d.vmware.vms_on}<small>/ ${d.vmware.vms}</small>`,
          t("tv.vms", { ok: d.vmware.hosts_ok, h: d.vmware.hosts, ds: fmt.pct(d.vmware.datastore_max) })) : "",
      ].join("");
      const list = d.alerts.length ? tvList(d.alerts, 12) : calm(t("ov.noProblem"));
      const shown = d.sites.filter((x) => !App.state.site || x.name === App.state.site);
      const sites = shown.map((st) => {
        const tt = st.stats, c = tt.down ? "bad" : st.alerts ? "warn" : "ok";
        // few sites: what each one holds, so the panel tells something instead of staying empty
        const cats = shown.length <= 3 ? `<div class="cats tv-cats">${st.categories.map((k) => `<div class="cat">${icon(CAT_ICON[k.key] || "monitor")}<div><b>${k.total}</b><small>${esc(t(`cat.${k.key}`) || k.label)}</small>${k.down ? `<span class="warnc">${t("cat.down", { n: k.down })}</span>` : k.absent ? `<small>${t("cat.absent", { n: k.absent })}</small>` : ""}</div></div>`).join("")}</div>` : "";
        return `<div class="tv-site ${c}"><div class="tv-site-h"><span class="beacon"></span><b>${esc(I18n.name(st.name))}</b><span>${t("site.online", { n: tt.up + tt.warning })}${tt.down ? ` · ${t("site.down", { n: tt.down })}` : ""}${st.alerts ? ` · ${t("site.alerts", { n: st.alerts })}` : ""}</span></div>${cats}</div>`;
      }).join("");
      return `<div class="tv-tiles">${tiles}</div><div class="tv-body"><div class="panel tv-fit"><h2>${t("ov.problemsTitle")}</h2>${list}</div>
        <div class="panel tv-sites-panel"><h2>${esc(App.words().many)}</h2><div class="tv-sites">${sites}</div></div></div>`;
    }
    if (name === "servers") {
      const top = d.servers.slice().sort((a, b) => (b.status === "down") - (a.status === "down") || Math.max(b.cpu || 0, b.mem || 0, b.disk || 0) - Math.max(a.cpu || 0, a.mem || 0, a.disk || 0)).slice(0, 12);
      const hot = (x) => (x.cpu >= 90 || x.mem >= 95 || x.disk >= 90 ? "bad" : x.cpu >= 75 || x.mem >= 85 || x.disk >= 80 || x.status === "warning" ? "warn" : "");
      const card = (x) => `<div class="tv-srv ${x.status === "down" ? "bad" : hot(x)}"><div class="tv-srv-h">${lamp(x.status)}<b>${esc(x.name)}</b></div>
        ${[["CPU", x.cpu, 75, 90], ["RAM", x.mem, 85, 95], [t("col.disk"), x.disk, 80, 90]].map(([l, v, w, b]) => `<div class="tv-m"><span>${l}</span>${tvBar(v, w, b)}<b>${fmt.pct(v)}</b></div>`).join("")}
        ${x.net_in != null ? `<div class="tv-m tv-netline"><span>${t("tv.net")}</span><span class="mono">↓ ${fmt.bps(x.net_in)}  ↑ ${fmt.bps(x.net_out)}</span></div>` : ""}</div>`;
      return `<div class="tv-srvs" data-total="${d.servers.length}">${top.map(card).join("")}</div><div class="muted tv-more">${d.servers.length > 12 ? t("tv.moreSrv", { n: d.servers.length - 12 }) : ""}</div>`;
    }
    if (name === "network") {
      const lat = d.internet_series.length ? d.internet_series[d.internet_series.length - 1][1] : null;
      const inet = `<div class="panel tv-inet-panel"><h2>${t("tv.internet")}</h2><div class="val">${inetUp === "down" ? t("g.cut") : fmt.ms(lat)}</div><div class="tv-inet">${areaChart(d.internet_series, { unit: "ms" })}</div></div>`;
      const flows = d.servers.filter((x) => x.net_in != null).map((x) => ({ x, v: (x.net_in || 0) + (x.net_out || 0) })).sort((a, b) => b.v - a.v).slice(0, 8);
      const max = Math.max(1, ...flows.map((f) => f.v));
      const srv = flows.length ? `<div class="panel"><h2>${t("tv.flows")}</h2>${flows.map(({ x, v }) => `<div class="tv-flow"><b title="${esc(x.name)}">${esc(x.name)}</b>${tvBar((v / max) * 100, 101, 101)}<span class="mono">↓ ${fmt.bps(x.net_in)} · ↑ ${fmt.bps(x.net_out)}</span></div>`).join("")}</div>` : "";
      const sws = TV.sw && TV.sw.switches.length ? `<div class="panel tv-span"><h2>${t("nav.switches")}</h2><div class="tv-sws">${TV.sw.switches.slice(0, 10).map((w) => {
        const known = w.ports.filter((p) => p.up != null), up = known.filter((p) => p.up).length;
        const busy = w.ports.filter((p) => p.in_bps != null).sort((a, b) => (b.in_bps + b.out_bps) - (a.in_bps + a.out_bps))[0];
        return `<div class="tv-sw ${w.status === "down" ? "bad" : ""}">${lamp(w.status)}<b>${esc(w.name)}</b><span class="muted">${known.length ? t("tv.ports", { up, n: known.length }) : t("tv.portsSeen", { n: w.ports.length })}${busy ? `<br>${t("tv.busiest", { p: esc(busy.name), v: fmt.bps(busy.in_bps + busy.out_bps) })}` : ""}</span></div>`;
      }).join("")}</div></div>` : "";
      return `<div class="tv-net">${inet}${srv}${sws}</div>`;
    }
    if (name === "alerts") return `<div class="panel tv-full-panel tv-fit"><h2>${t("ov.problemsTitle")} · ${problems}</h2>${tvList(d.alerts, 20)}</div>`;
    if (name === "building") return `<div class="panel tv-full-panel tv-map-panel"><h2>${esc(I18n.name(TV.bld.site))}</h2><div class="tv-map tv-bld" id="tv-bld"></div></div>`;
    return `<div class="panel tv-full-panel tv-map-panel"><h2>${t("ov.mini")}</h2><div class="tv-map" id="tv-map"></div></div>`;
  }

  async function tvShow() {
    const el = TV.el; if (!el || !TV.data) return;
    const pages = tvPages(); if (TV.page >= pages.length) TV.page = 0;
    const name = pages[TV.page], d = TV.data, ac = d.alerts_count;
    const inetUp = (d.internet_path.find((h) => h.role === "internet") || {}).status;
    const problems = ac.critical + ac.warning;
    const mood = inetUp === "down" || ac.critical ? "bad" : problems ? "warn" : "ok";
    const headline = inetUp === "down" ? t("ov.outage") : problems ? t("ov.problems", { n: problems }) : t("ov.nominal");
    const scope = App.state.site ? I18n.name(App.state.site) : App.allSites();
    Topo.dropMini();
    if (typeof Building !== "undefined") Building.leave();
    el.innerHTML = `<div class="tv">
      <div class="tv-head verdict ${mood}"><span class="beacon"></span><div><h2>${esc(headline)}</h2><div class="facts">${esc(scope)} · ${t("tv.updated", { t: fmt.time(TV.shownAt / 1000) })}</div></div><div class="tv-clock mono" id="tv-clock"></div></div>
      <div class="tv-lost">${esc(t("tv.lost"))}</div>
      <div class="tv-page" data-page="${name}">${tvPage(name)}</div>
      <div class="tv-foot"><div class="tv-dots">${pages.map((p, i) => `<button type="button" class="${i === TV.page ? "on" : ""}" data-i="${i}">${esc(t(`tv.p.${p}`))}</button>`).join("")}${TV.paused ? `<span class="tv-paused">${esc(t("tv.paused"))}</span>` : ""}</div>
        <div class="tv-actions"><button type="button" id="tv-full">${esc(t("tv.full"))}</button><button type="button" id="tv-exit" aria-label="${esc(t("tv.exit"))}" title="${esc(t("tv.exit"))}">✕</button></div></div></div>`;
    const tick = () => { const c = $("#tv-clock"); if (c) c.textContent = new Date().toLocaleTimeString(I18n.lang === "fr" ? "fr-FR" : "en-GB", { hour: "2-digit", minute: "2-digit" }); };
    tick();
    tvFit(el);
    if (!TV.fitWired) { TV.fitWired = true; window.addEventListener("resize", () => { if (TV.el && document.body.classList.contains("tv-mode")) tvFit(TV.el); }); }
    $$(".tv-dots button", el).forEach((b) => b.addEventListener("click", () => { TV.page = +b.dataset.i; TV.paused = true; tvShow(); }));
    $("#tv-exit").addEventListener("click", () => { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); location.hash = "#/overview"; });
    const fb = $("#tv-full");
    if (!document.documentElement.requestFullscreen || document.fullscreenElement) fb.classList.add("hidden");
    fb.addEventListener("click", () => { document.documentElement.requestFullscreen().then(() => fb.classList.add("hidden")).catch(() => {}); });
    if (name === "building" && typeof Building !== "undefined") Building.wall($("#tv-bld"), TV.bld);
    if (name === "map") {
      try {
        if (!graphCache.d || Date.now() - graphCache.t > 60000 || graphCache.site !== App.state.site) graphCache = { t: Date.now(), site: App.state.site, d: await api("api/graph") };
        Topo.drawMini($("#tv-map"), graphCache.d);
      } catch (e) { /* la carte est un bonus */ }
    }
  }

  App.register("tv", {
    needs: () => ["api/overview", "api/switches", "api/building"],
    full: true,
    async render(el) {
      document.body.classList.add("tv-mode");
      TV.el = el;
      const [d, sw, bld] = await Promise.all([api("api/overview"), api("api/switches").catch(() => null), api("api/building").catch(() => null)]);
      App.setAlertCount(d.alerts_count);
      TV.data = d; TV.sw = sw; TV.bld = bld; TV.shownAt = Date.now();
      const o = tvOpt(), pin = o.get("page");
      if (pin && tvPages().includes(pin)) { TV.page = tvPages().indexOf(pin); TV.paused = true; }
      if (!TV.rot) {
        const every = Math.max(10, Math.min(300, +o.get("every") || (typeof Look !== "undefined" ? Look.get().tvEvery : 20))) * 1000;
        TV.rot = setInterval(() => { if (!TV.paused && !document.hidden) { TV.page = (TV.page + 1) % Math.max(1, tvPages().length); tvShow(); } }, every);
      }
      if (!TV.clock) TV.clock = setInterval(() => { const c = $("#tv-clock"); if (c) c.textContent = new Date().toLocaleTimeString(I18n.lang === "fr" ? "fr-FR" : "en-GB", { hour: "2-digit", minute: "2-digit" }); }, 5000);
      if (!TV.keys) {
        TV.keys = (e) => {
          const n = Math.max(1, tvPages().length);
          if (e.key === "Escape" && !document.fullscreenElement) location.hash = "#/overview";
          else if (e.key === "ArrowRight") { TV.page = (TV.page + 1) % n; tvShow(); }
          else if (e.key === "ArrowLeft") { TV.page = (TV.page - 1 + n) % n; tvShow(); }
          else if (e.key === " ") { e.preventDefault(); TV.paused = !TV.paused; tvShow(); }
        };
        document.addEventListener("keydown", TV.keys);
      }
      await tvShow();
    },
    leave() {
      document.body.classList.remove("tv-mode");
      clearInterval(TV.rot); clearInterval(TV.clock); TV.rot = TV.clock = null;
      if (TV.keys) { document.removeEventListener("keydown", TV.keys); TV.keys = null; }
      TV.el = null; TV.paused = false; TV.page = 0;
      Topo.dropMini();
      if (typeof Building !== "undefined") Building.leave();
    },
  });

  // ================================================================ VMWARE
  App.register("vmware", {
    needs: () => ["api/vmware"],
    async render(el) {
      const d = await api("api/vmware");
      if (d.configured && !d.hosts.length && App.state.site) { el.innerHTML = `<div class="panel">${empty("layers", t("vm.noneHere", { s: esc(I18n.name(App.state.site)) }), t("flt.hint", { all: esc(App.allSites()) }))}</div>`; return; }
      if (!d.configured) { el.innerHTML = `<div class="panel">${empty("layers", t("vm.notTitle"), t("vm.notBody"))}</div>`; return; }
      const tot = d.hosts.reduce((a, h) => ({ vms: a.vms + h.vms.length, on: a.on + h.vms_on }), { vms: 0, on: 0 });
      $("#page-sub").textContent = t("vm.sub", { h: t("vm.hostsN", { n: d.hosts.length }), on: tot.on, n: tot.vms }) + (d.up ? "" : t("vm.unreach", { e: d.error }));
      const hosts = d.hosts.map((h) => {
        const vms = h.vms.map((v) => {
          const on = v.power === "poweredOn";
          return `<div class="vm ${on ? "" : "off"}" ${v.id ? `data-node="${esc(v.id)}"` : ""} title="${esc(v.os || "")}">
          <b>${lamp(on ? v.status : "off")}${esc(v.name)}</b>
          <small>${t("vm.line", { ip: esc(v.ip || (on ? t("vm.noIp") : t("vm.off"))), c: esc(v.vcpu), m: esc(v.mem_gb) })}</small>
          ${on ? `<div class="mini"><div title="CPU ${fmt.pct(v.cpu_pct)}">${bar(v.cpu_pct, 75, 90)}</div><div title="RAM ${fmt.pct(v.mem_pct)}">${bar(v.mem_pct, 85, 95)}</div></div>` : ""}
          ${v.alerts ? `<span class="badge b-warning">${esc(v.alerts)}</span>` : ""}</div>`;
        }).join("");
        return `<div class="panel"><div class="host-head"><div class="tile-ic" style="--c:var(--${h.state !== "connected" ? "down" : esc(h.status)})">${icon("layers")}</div>
          <div style="flex:1;min-width:0"><h3 class="click" data-node="${esc(h.id || "")}">${esc(h.name)}</h3><div class="muted">${[h.model, (h.version || "").replace(/ build.*/, ""), h.cluster].filter(Boolean).map(esc).join(", ")}</div></div>
          <div style="text-align:right">${statusBadge(h.state !== "connected" ? "down" : h.status)}${h.maintenance ? `<div class="badge b-info" style="margin-top:4px">${t("d.maint")}</div>` : ""}</div></div>
          <div class="host-meters">${meter("CPU", h.cpu_pct, 75, 90)}${meter("RAM", h.mem_pct, 85, 95)}
            <div class="muted" style="font-size:12px">${t("vm.cores", { n: esc(h.cores), u: Math.round(h.cpu_mhz_used / 1000), t: Math.round(h.cpu_mhz_total / 1000) })}</div>
            <div class="muted" style="font-size:12px">${t("vm.mem", { u: esc(h.mem_used_gb), t: esc(h.mem_gb), d: fmt.dur(h.uptime_s) })}</div></div>
          ${h.alerts.length ? `<div class="alist" style="margin-bottom:10px">${h.alerts.map((a) => `<div class="aitem" style="cursor:default"><span class="sev" style="background:var(--warning)"></span><div><b>${esc(a)}</b></div><span></span></div>`).join("")}</div>` : ""}
          <h4 class="muted" style="margin:8px 0 0;font-weight:400">${t("vm.vmsOn", { on: h.vms_on, n: h.vms.length })}</h4><div class="vmgrid">${vms}</div></div>`;
      }).join("");
      const ds = d.datastores.map((x) => `<div class="ds"><span><b>${esc(x.name)}</b> <span class="muted">${esc(x.type || "")}</span></span><span class="v"><b>${fmt.pct(x.used_pct)}</b></span>
        ${bar(x.used_pct, 80, 90)}<span class="muted" style="font-size:12px">${t("vm.dsFree", { f: fmt.gb(x.free_gb), c: fmt.gb(x.capacity_gb) })}</span></div>`).join("");
      const alarms = d.alarms.length ? `<div class="alist">${d.alarms.map((a) => `<div class="aitem" style="cursor:default"><span class="sev" style="background:var(--${a.status === "red" ? "down" : "warning"})"></span><div><b>${esc(a.alarm)}</b><div class="meta"><span>${esc(a.entity)}</span>${a.acknowledged ? `<span>${t("vm.acked")}</span>` : ""}</div></div><span></span></div>`).join("")}</div>`
        : calm(t("vm.noAlarm"));
      el.innerHTML = `<div class="grid g-main"><div class="stack">${hosts}</div>
        <div class="stack"><div class="panel"><h2>${t("vm.ds")}</h2>${ds || nothing("database", t("vm.noDs"))}</div>
        <div class="panel"><h2>${t("vm.alarms")}</h2>${alarms}</div></div></div>`;
      bindNodes(el);
    },
  });

  // ================================================================ SWITCHS
  const speed = (m) => (m ? (m >= 1000 ? `${m / 1000} Gb/s` : `${m} Mb/s`) : "");
  // ------------------------------------------------------------ VLAN et inter-VLAN
  const vl = { pick: [], open: null };
  const vlanHue = (v) => (v * 83 + 100) % 360;                    // une couleur par numéro, la même partout
  const vlanChip = (v, name) => `<span class="vl-chip" style="--vh:${vlanHue(v)}"><b>${esc(v)}</b>${name ? `<span>${esc(name)}</span>` : ""}</span>`;
  const swTabs = (on) => `<div class="seg vl-tabs"><button data-swv="ports" class="${on ? "" : "on"}">${t("vl.tabPorts")}</button><button data-swv="vlans" class="${on ? "on" : ""}">${t("vl.tabVlans")}</button></div>`;
  function bindTabs(el) {
    $$("[data-swv]", el).forEach((b) => b.addEventListener("click", () => {
      const h = b.dataset.swv === "vlans" ? "#/switches?view=vlans" : "#/switches";
      if (location.hash !== h) { history.replaceState(null, "", h); App.refresh(true); }
    }));
  }
  function vlanPath(d) {
    const [a, b] = vl.pick.map((id) => d.vlans.find((v) => v.id === id)).filter(Boolean);
    if (!a) return `<p class="muted vl-say">${t("vl.pick")}</p>`;
    if (!b) return `<p class="vl-say">${vlanChip(a.id, a.name)} <span class="muted">${t("vl.pick2")}</span></p>`;
    const via = d.routers.filter((r) => [a, b].every((v) => r.nets.some((n) => n.vlan === v.id)));
    const gw = (r, v) => (r.nets.find((n) => n.vlan === v.id) || {}).ip;
    return `<div class="vl-say">${via.length ? via.map((r) => `<div class="vl-path">${vlanChip(a.id, a.name)}<span class="vl-hop mono">${esc(gw(r, a))}</span><button class="vl-router" data-node="${esc(r.id)}">${roleIcon(r.role)}${esc(I18n.name(r.name))}</button><span class="vl-hop mono">${esc(gw(r, b))}</span>${vlanChip(b.id, b.name)}</div>`).join("") + `<div class="muted">${t("vl.rules")}</div>`
      : `<div class="vl-path">${vlanChip(a.id, a.name)}<span class="vl-hop cut">✕</span>${vlanChip(b.id, b.name)}</div><div class="muted">${t("vl.noRoute")}</div>`}</div>`;
  }
  async function vlanView(el) {
    const d = await api("api/vlans");
    $("#page-sub").textContent = t("vl.sub", { n: d.vlans.length });
    if (!d.vlans.length) {
      el.innerHTML = `<div class="stack">${swTabs(true)}<div class="panel">${empty("switch", t(App.state.site && d.snmp ? "vl.noneHere" : "vl.none"), t(d.snmp ? "vl.noneSnmp" : "vl.noneNoSnmp"))}</div></div>`;
      bindTabs(el); return;
    }
    vl.pick = vl.pick.filter((id) => d.vlans.some((v) => v.id === id));
    const byId = new Map(d.vlans.map((v) => [v.id, v]));
    const row = (r, n) => { const v = byId.get(n.vlan); return `<button class="vl-net${vl.pick.includes(n.vlan) ? " on" : ""}" ${n.vlan ? `data-pick="${esc(n.vlan)}"` : "disabled"} style="--vh:${vlanHue(n.vlan || 0)}">
      <span class="vl-id">${n.vlan ? esc(n.vlan) : "–"}</span><span class="vl-name"><b>${esc((v && v.name) || n.name || n.iface || n.net)}</b><span class="mono muted">${esc(n.net)}</span></span>
      <span class="vl-gw"><span class="mono">${esc(n.ip)}</span><span class="muted">${v ? t("vl.devices", { n: v.count }) : ""}</span></span></button>`; };
    const routing = `<div class="panel"><h2>${t("vl.routing")}</h2>${d.routers.map((r) => `<div class="vl-route"><button class="vl-router big" data-node="${esc(r.id)}">${lamp(r.status)}${roleIcon(r.role)}<span><b>${esc(I18n.name(r.name))}</b><span class="mono muted">${esc(r.ip || "")}</span></span></button><div class="vl-nets">${r.nets.map((n) => row(r, n)).join("")}</div></div>`).join("")
      || `<p class="muted">${t("vl.noRouter")}</p>`}${d.routers.length ? `<div id="vl-path">${vlanPath(d)}</div>` : ""}</div>`;
    const end = (x) => `<button class="linkish" data-node="${esc(x.id)}">${esc(x.name)}</button> ${t("d.port")} <b class="mono">${esc(String(x.port).replace(/^Port /, ""))}</b>`;
    const bad = d.mismatches.length ? `<div class="panel vl-bad"><h2>${t("vl.badTitle")}</h2><ul>${d.mismatches.map((x) => `<li>${x.kind === "native" ? t("vl.badNative", { a: end(x.a), b: end(x.b), va: esc(x.va), vb: esc(x.vb) })
      : t("vl.badMissing", { v: vlanChip(x.vlan, (byId.get(x.vlan) || {}).name), a: end(x.a), b: end(x.b) })}</li>`).join("")}</ul><p class="muted">${t("vl.badHint")}</p></div>` : "";
    const table = `<div class="panel"><h2>${t("vl.where")}</h2><div class="vl-scroll"><table class="t vl-table"><thead><tr><th>VLAN</th><th>${t("vl.net")}</th><th>${t("vl.gateway")}</th><th>${t("vl.onSwitches")}</th><th>${t("vl.plugged")}</th></tr></thead><tbody>${d.vlans.map((v) => {
      const sw = v.switches.filter((s) => s.access || s.tagged.length);
      return `<tr class="row" data-vlan="${esc(v.id)}" aria-expanded="${vl.open === v.id}"><td>${vlanChip(v.id, v.name)}</td>
        <td class="mono">${v.nets.map((n) => esc(n.net) + (n.guess ? ` <span class="muted" title="${esc(t("vl.guessTip"))}">${t("vl.guess")}</span>` : "")).join("<br>") || "–"}</td>
        <td class="mono">${v.nets.filter((n) => n.gateway).map((n) => esc(n.gateway)).join("<br>") || "–"}</td>
        <td>${sw.map((s) => `<span class="vl-sw"><b>${esc(s.name)}</b> <span class="muted">${[s.access ? t("vl.access", { n: s.access }) : "", s.tagged.length ? t("vl.tagged", { n: s.tagged.length }) : ""].filter(Boolean).join(", ")}</span></span>`).join("") || `<span class="muted">${t("vl.nowhere")}</span>`}</td>
        <td>${t("vl.devices", { n: v.count })}${v.down ? ` <span style="color:var(--down)">● ${v.down}</span>` : ""}</td></tr>
        ${vl.open === v.id ? `<tr class="vl-devs"><td colspan="5">${v.devices.length ? `<div class="vl-list">${v.devices.map((n) => `<button data-node="${esc(n.id)}">${lamp(n.status)}${roleIcon(n.role)}<b>${esc(n.name)}</b><span class="mono muted">${esc(n.ip || "")}</span></button>`).join("")}</div>${v.count > v.devices.length ? `<p class="muted">+ ${v.count - v.devices.length}</p>` : ""}` : `<span class="muted">${t("vl.nobody")}</span>`}</td></tr>` : ""}`;
    }).join("")}</tbody></table></div></div>`;
    el.innerHTML = `<div class="stack">${swTabs(true)}${bad}${routing}${table}</div>`;
    bindTabs(el); bindNodes(el); App.hydrateIcons(el);
    $$("[data-pick]", el).forEach((b) => b.addEventListener("click", () => {
      const id = Number(b.dataset.pick);
      vl.pick = vl.pick.includes(id) ? vl.pick.filter((x) => x !== id) : [...vl.pick.slice(-1), id];
      $$("[data-pick]", el).forEach((x) => x.classList.toggle("on", vl.pick.includes(Number(x.dataset.pick))));
      const out = $("#vl-path"); out.innerHTML = vlanPath(d); bindNodes(out); App.hydrateIcons(out);
    }));
    $$("[data-vlan]", el).forEach((r) => r.addEventListener("click", () => { const id = Number(r.dataset.vlan); vl.open = vl.open === id ? null : id; App.refresh(false); }));
  }

  App.register("switches", {
    needs: () => [hashView() === "vlans" ? "api/vlans" : "api/switches"],
    async render(el) {
      if (hashView() === "vlans") return vlanView(el);
      const d = await api("api/switches");
      $("#page-sub").textContent = t("sw.sub", { n: d.switches.length }) + (d.snmp.configured ? t("sw.snmp") : "") + (d.unifi && d.unifi.up ? t("sw.unifi") : "");
      const sw = d.switches.map((s) => {
        const withVlan = s.ports.some((p) => p.vlan || p.tagged.length);
        const named = s.ports.length >= 8 && s.ports.every((p) => /\d/.test(p.name));
        const grid = named ? `<div class="ports">${s.ports.map((p) => {
          const dev = p.devices[0]; const bad = p.devices.some((x) => ["down", "critical"].includes(x.status));
          const up = p.uplink || (p.mac_count > 6) || (p.devices.some((x) => ["switch", "network", "firewall", "router"].includes(x.role)));
          const cls = dev || p.vms ? `dev${bad ? " bad" : ""}${up ? " uplink" : ""}` : p.up ? "up" : "";
          const tip = `${p.name}${p.alias ? ` (${p.alias})` : ""} : ${p.devices.map((x) => x.name + (x.ip ? " " + x.ip : "")).join(", ") || (p.others || []).join(", ") || (p.off ? t("sw.off") : p.up ? t("sw.active") : t("sw.free"))}${p.vms ? ` + ${p.vms} VM` : ""}${p.speed_mbps ? `, ${speed(p.speed_mbps)}` : ""}${p.poe_w ? `, PoE ${fmt.watts(p.poe_w)}` : ""}${p.vlan ? `, VLAN ${p.vlan}` : ""}${p.tagged.length ? ` (+ ${p.tagged.join(", ")})` : ""}${p.in_bps != null ? `, ↓ ${fmt.bps(p.in_bps)} ↑ ${fmt.bps(p.out_bps)}` : ""}`;
          return `<div class="port ${cls}${p.vlan ? " vl" : ""}" ${p.vlan ? `style="--vh:${vlanHue(p.vlan)}"` : ""} title="${esc(tip)}" ${dev ? `data-node="${esc(dev.id)}"` : ""}>${esc((p.name.match(/(\d+)\D*$/) || [, p.name])[1])}</div>`;
        }).join("")}</div>` : "";
        const rows = s.ports.filter((p) => p.devices.length || p.vms || (p.others || []).length).map((p) => `<tr class="row" ${p.devices[0] ? `data-node="${esc(p.devices[0].id)}"` : ""}>
          <td class="mono">${esc(p.name)}</td><td>${p.devices.map((x) => `<div class="namecell">${lamp(x.status)}${roleIcon(x.role)}<b>${esc(x.name)}</b><span class="muted mono">${esc(x.ip || "")}</span></div>`).join("")}${p.vms ? `<span class="muted">${t("sw.vms", { n: p.vms })}</span>` : ""}${(p.others || []).length ? `<span class="muted">${esc(p.others.join(", "))}</span>` : ""}</td>
          ${withVlan ? `<td>${p.vlan ? vlanChip(p.vlan) : ""}${p.tagged.length ? `<span class="muted vl-tags" title="${esc(p.tagged.join(", "))}">${p.vlan ? "+ " : ""}${esc(p.tagged.slice(0, 4).join(", "))}${p.tagged.length > 4 ? "…" : ""}</span>` : ""}</td>` : ""}<td class="muted">${esc(p.alias || "")}</td><td class="muted">${[speed(p.speed_mbps), p.poe_w ? `PoE ${fmt.watts(p.poe_w)}` : ""].filter(Boolean).join(" · ")}</td>
          <td class="num muted">${p.in_bps != null ? `↓ ${fmt.bps(p.in_bps)} ↑ ${fmt.bps(p.out_bps)}` : ""}</td><td class="muted">${esc(p.via.join(", "))}</td></tr>`).join("");
        return `<div class="panel"><div class="sw-head"><div class="tile-ic" style="--c:var(--${esc(s.status || "unknown")})">${icon("switch")}</div>
          <div style="flex:1"><h3 style="margin:0" class="click" data-node="${esc(s.id)}">${esc(s.name)}</h3><div class="muted" style="font-size:12.5px"><span class="mono">${esc(s.ip || t("sw.unknownIp"))}</span>${s.model ? ", " + esc(s.model) : ""}${s.site ? ", " + esc(I18n.name(s.site)) : ""}</div></div>
          <div style="text-align:right">${statusBadge(s.status)}<div class="muted" style="font-size:12px;margin-top:4px">${t("sw.connected", { n: s.connected })}, ${s.unifi ? "UniFi" : s.snmp ? "SNMP" : t("sw.seenBy", { s: esc(s.sources.join(", ")) })}</div></div></div>
          ${grid}${named ? `<div class="legend" style="margin-bottom:12px"><span><i class="sq" style="--c:var(--info)"></i>${t("sw.legDev")}</span><span><i class="sq" style="--c:var(--magenta)"></i>${t("sw.legUp")}</span><span><i class="sq" style="--c:var(--up)"></i>${t("sw.legActive")}</span><span><i class="sq" style="--c:var(--line2)"></i>${t("sw.legFree")}</span></div>` : ""}
          <div style="max-height:380px;overflow:auto"><table class="t sw-table"><thead><tr><th>${t("col.port")}</th><th>${t("col.plugged")}</th>${withVlan ? "<th>VLAN</th>" : ""}<th>${t("col.desc")}</th><th>${t("col.speed")}</th><th>${t("col.traffic")}</th><th>${t("col.source")}</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
      }).join("");
      const detected = d.detected.length ? `<div class="panel"><h2>${t("sw.detected")}</h2><table class="t"><tbody>${d.detected.map((n) =>
        `<tr class="row" data-node="${esc(n.id)}"><td><div class="namecell">${lamp(n.status)}${roleIcon(n.role)}<b>${esc(n.name)}</b></div></td><td class="mono">${esc(n.ip || "")}</td><td class="muted">${esc(roleLabel(n))}</td><td class="muted">${esc(I18n.name(n.site || ""))}</td></tr>`).join("")}</tbody></table></div>` : "";
      const errs = Object.entries(d.snmp.errors || {});
      const notice = d.unifi && !d.unifi.up ? `<div class="notice"><h3>${t("sw.unifiErr")}</h3>${esc(d.unifi.error || "")}</div>` : !d.snmp.configured && !d.unifi ? `<div class="notice"><h3>${t("sw.noticeTitle")}</h3>${t("sw.noticeBody")}
        ${errs.length ? `<div style="margin-top:8px;color:var(--warning)">${t("sw.snmpErr")}${errs.map(([k, v]) => esc(`${k} : ${v}`)).join(", ")}</div>` : ""}</div>` : "";
      el.innerHTML = `<div class="stack">${swTabs(false)}${notice}${sw || `<div class="panel">${App.state.site ? empty("switch", t("sw.noneHere", { s: esc(I18n.name(App.state.site)) }), t("flt.hint", { all: esc(App.allSites()) })) : empty("switch", t("sw.none"))}</div>`}${detected}</div>`;
      bindTabs(el); bindNodes(el);
    },
  });

  // ================================================================ INVENTAIRE
  const inv = { q: "", cat: "", status: "", sort: "ip", asc: true, lang: null };
  const ipKey = (ip) => (ip && /^\d+\.\d+\.\d+\.\d+$/.test(ip) ? ip.split(".").map((x) => x.padStart(3, "0")).join(".") : "zzz");
  App.register("inventory", {
    needs: () => ["api/inventory"],
    async render(el, first) {
      const d = await api("api/inventory");
      App.setFeatures(d.features);
      const rows = d.rows.filter((r) => !App.state.site || r.site === App.state.site).map((r) => Object.assign(r, { type: I18n.role(r.role, r.type) }));
      const cats = {}; rows.forEach((r) => { cats[r.type] = (cats[r.type] || 0) + 1; });
      if (first || !$("#inv-q") || inv.lang !== I18n.lang) {
        inv.lang = I18n.lang;
        const cols = [["status", "col.status"], ["name", "col.name"], ["ip", "col.ip"], ["mac", "col.mac"], ["vendor", "col.vendor"], ["type", "col.type"],
          ["os", "col.os"], ["site", "col.site"], ["switch", "col.switch"], ["latency_ms", "col.latency"], ["last_seen", "col.seen"]];
        el.innerHTML = `<div class="toolbar"><input id="inv-q" type="search" placeholder="${esc(t("inv.filter"))}" style="width:320px">
          <select id="inv-cat"></select><select id="inv-status"><option value="">${t("inv.allStates")}</option><option value="up">${t("status.up")}</option><option value="problem">${t("inv.problems")}</option><option value="absent">${t("inv.absent")}</option><option value="new">${t("inv.new")}</option></select>
          <span class="count" id="inv-count"></span><a class="chip" href="api/inventory.csv" download>${icon("download")}${t("inv.csv")}</a></div>
          <div class="panel" style="padding:0;overflow:auto;max-height:calc(100vh - 176px)"><table class="t" id="inv-t"><thead><tr>
          ${cols.map(([k, l]) => `<th data-k="${k}">${t(l)}</th>`).join("")}</tr></thead><tbody></tbody></table></div>`;
        $("#inv-q").value = inv.q; $("#inv-status").value = inv.status;
        $("#inv-q").addEventListener("input", (e) => { inv.q = e.target.value.toLowerCase(); draw(); });
        $("#inv-cat").addEventListener("change", (e) => { inv.cat = e.target.value; draw(); });
        $("#inv-status").addEventListener("change", (e) => { inv.status = e.target.value; draw(); });
        $$("#inv-t th").forEach((th) => th.addEventListener("click", () => { const k = th.dataset.k; inv.asc = inv.sort === k ? !inv.asc : true; inv.sort = k; draw(); }));
      }
      $("#inv-cat").innerHTML = `<option value="">${t("inv.allTypes")}</option>` + Object.entries(cats).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<option value="${esc(k)}">${esc(k)} (${v})</option>`).join("");
      $("#inv-cat").value = inv.cat;
      function draw() {
        const r = rows.filter((x) => (!inv.cat || x.type === inv.cat)
          && (!inv.status || (inv.status === "problem" ? ["down", "critical", "warning"].includes(x.status) : inv.status === "absent" ? ["absent", "off"].includes(x.status) : inv.status === "new" ? x.new : x.status === inv.status))
          && (!inv.q || [x.name, x.ip, x.mac, x.vendor, x.os, x.dns, x.netbios, x.switch].some((v) => v && String(v).toLowerCase().includes(inv.q))));
        const k = inv.sort, dir = inv.asc ? 1 : -1;
        r.sort((a, b) => (k === "ip" ? ipKey(a.ip).localeCompare(ipKey(b.ip)) : String(a[k] ?? "").localeCompare(String(b[k] ?? ""), I18n.lang, { numeric: true })) * dir);
        $("#inv-count").textContent = t("inv.count", { n: r.length });
        $$("#inv-t th").forEach((th) => { th.classList.toggle("sorted", th.dataset.k === k); th.classList.toggle("asc", th.dataset.k === k && inv.asc); });
        $("#inv-t tbody").innerHTML = r.map((x) => `<tr class="row" data-node="${esc(x.id)}"><td>${statusBadge(x.status)}</td>
          <td><div class="namecell"><b>${esc(x.name)}</b>${x.new ? `<span class="badge b-info">${t("inv.newBadge")}</span>` : ""}${x.alerts ? `<span class="badge b-warning">${x.alerts}</span>` : ""}</div>${x.dns && x.dns !== x.name ? `<div class="muted" style="font-size:11.5px">${esc(x.dns)}</div>` : ""}</td>
          <td class="mono">${esc(x.ip || "")}</td><td class="mono muted">${esc(x.mac || "")}</td><td>${esc(x.vendor || "")}</td><td>${esc(x.type)}</td>
          <td class="muted">${esc(x.os || "")}</td><td class="muted">${esc(I18n.name(x.site || ""))}</td><td>${x.switch ? `${esc(x.switch)} <span class="muted mono">${esc(x.port || "")}</span>` : ""}</td>
          <td class="num">${x.latency_ms != null ? fmt.ms(x.latency_ms) : ""}</td><td class="muted">${x.last_seen ? fmt.ago(x.last_seen) : ""}</td></tr>`).join("");
        if (!r.length) $("#inv-t tbody").innerHTML = `<tr><td colspan="11">${rows.length ? empty("search", t("inv.none"), t("inv.noneHint")) : empty("list", t("inv.noneYet"), t("inv.noneYetHint"))}</td></tr>`;
        bindNodes($("#inv-t"));
      }
      draw();
    },
  });

  // ================================================================ ALERTES
  const al = { sev: "", src: "" };
  // ------------------------------------------------------------ « À améliorer » : ce que le cockpit sait déjà et qui mérite un coup de main
  const adv = { open: new Set() };
  const tabsFor = (attr, items) => `<div class="seg vl-tabs">${items.map(([k, on, label]) => `<button data-${attr}="${k}" class="${on ? "on" : ""}">${label}</button>`).join("")}</div>`;
  const alTabs = (on) => tabsFor("alv", [["", !on, t("nav.alerts")], ["advice", on, t("ad.tab")]]);
  function bindAlTabs(el) {
    $$("[data-alv]", el).forEach((b) => b.addEventListener("click", () => {
      const h = b.dataset.alv ? "#/alerts?view=advice" : "#/alerts";
      if (location.hash !== h) { history.replaceState(null, "", h); App.refresh(true); }
    }));
  }
  async function adviceView(el) {
    const d = await api("api/advice");
    const hide = new Set(App.store.get("advice.hidden", []) || []);
    const text = (i) => ({ name: esc(i.name || ""), date: i.date ? new Date(`${i.date}T12:00:00`).toLocaleDateString(I18n.locale, { day: "numeric", month: "long", year: "numeric" }) : "", n: i.count, d: i.days });
    const item = (i) => { const open = adv.open.has(i.id), off = hide.has(i.id), v = text(i); return `<div class="panel ad-item${off ? " ad-off" : ""}"><span class="ad-dot" style="--c:var(--${i.level === "warn" ? "warning" : "info"})"></span>
      <div><h3>${t(`ad.${i.kind}.t`, v)}</h3><p class="muted">${t(`ad.${i.kind}.w`, v)}</p><p>${t(`ad.${i.kind}.h`, v)}</p>
      ${i.devices.length ? `<button class="linkish" data-adv="${esc(i.id)}" aria-expanded="${open}">${open ? t("ad.less") : t("ad.show", { n: i.count })}</button>` : ""}
      ${open ? `<div class="vl-list">${i.devices.map((x) => `<button data-node="${esc(x.id)}">${roleIcon(x.role)}<b>${esc(I18n.name(x.name))}</b><span class="mono muted">${esc(x.what || x.ip || "")}</span></button>`).join("")}</div>` : ""}</div>
      <button class="ack-btn" data-advoff="${esc(i.id)}">${t(off ? "mute.show" : "ad.hide")}</button></div>`; };
    const seen = d.items.filter((i) => !hide.has(i.id)), off = d.items.filter((i) => hide.has(i.id));
    $("#page-sub").textContent = t("ad.sub", { n: seen.length });
    el.innerHTML = `<div class="stack">${alTabs(true)}<p class="muted" style="margin:0">${t("ad.intro")}</p>${seen.map(item).join("") || `<div class="panel">${calm(t("ad.none"))}</div>`}
      ${off.length ? `<details class="muted-panel panel"><summary>${t("ad.hidden", { n: off.length })}</summary><div class="stack" style="margin-top:12px">${off.map(item).join("")}</div></details>` : ""}</div>`;
    bindAlTabs(el); bindNodes(el); App.hydrateIcons(el);
    $$("[data-adv]", el).forEach((b) => b.addEventListener("click", () => { const k = b.dataset.adv; if (!adv.open.delete(k)) adv.open.add(k); App.refresh(false); }));
    $$("[data-advoff]", el).forEach((b) => b.addEventListener("click", () => { const k = b.dataset.advoff; if (!hide.delete(k)) hide.add(k); App.store.set("advice.hidden", [...hide]); App.refresh(false); }));
  }

  // ================================================================ JOURNAL
  const hs = { kind: "", days: 30 };
  const HGROUP = { new: ["new", "back", "many"], out: ["down", "up"], move: ["port", "ip"], vm: ["off", "on"], gone: ["gone"] };
  App.register("history", {
    needs: () => [`api/history?days=${hs.days}`],
    async render(el) {
      const d = await api(`api/history?days=${hs.days}`);
      const keep = HGROUP[hs.kind], list = d.events.filter((e) => !keep || keep.includes(e.kind));
      const count = (k) => d.events.filter((e) => HGROUP[k].includes(e.kind)).length;
      const chip = (k, n) => `<button class="chip ${hs.kind === k ? "on" : ""}" data-hk="${k}">${t(k ? `h.g.${k}` : "h.g.all")} (${n})</button>`;
      const dayOf = (ts) => new Date(ts * 1000).toDateString(), today = new Date().toDateString(), yest = new Date(Date.now() - 864e5).toDateString();
      const head = (ts) => { const k = dayOf(ts); return k === today ? t("h.today") : k === yest ? t("h.yesterday") : new Date(ts * 1000).toLocaleDateString(I18n.locale, { weekday: "long", day: "numeric", month: "long" }); };
      const days = [];
      list.forEach((e) => { const k = dayOf(e.t); if (!days.length || days[days.length - 1].k !== k) days.push({ k, t: e.t, rows: [] }); days[days.length - 1].rows.push(e); });
      $("#page-sub").textContent = t("h.sub", { n: d.total });
      el.innerHTML = `<div class="toolbar">${chip("", d.events.length)}${Object.keys(HGROUP).map((k) => chip(k, count(k))).join("")}
          <a class="btn sm" href="#/topology?view=map&replay=${[1, 7, 30].includes(hs.days) ? hs.days : 30}">${App.svg("rewind")}${t("ex.replayMap")}</a>
          <select id="h-days" class="count" aria-label="${esc(t("h.period"))}">${[1, 7, 30, 180].map((n) => `<option value="${n}" ${n === hs.days ? "selected" : ""}>${t("h.last", { n })}</option>`).join("")}</select></div>
        ${d.learning ? `<div class="notice"><h3>${t("h.learnT")}</h3>${t("h.learn")}</div>` : ""}
        ${days.length ? days.map((g) => `<div class="panel h-day"><h2>${esc(head(g.t))}</h2><div class="h-list">${g.rows.map((e) =>
          `<div class="h-row" ${e.node ? `data-node="${esc(e.node)}"` : ""} style="--c:var(--${App.HCOLOR[e.kind]})"><time>${fmt.time(e.t)}</time><span class="h-ic">${roleIcon(e.role || "group")}</span><span class="h-txt">${App.eventText(e)}</span><span class="muted h-site">${esc(I18n.name(e.site || ""))}</span></div>`).join("")}</div></div>`).join("")
          : `<div class="panel">${empty("clock", t("h.none"), t("h.noneHint"))}</div>`}
        ${d.total > d.events.length ? `<p class="muted">${t("h.more", { n: d.events.length })}</p>` : ""}`;
      $$("[data-hk]", el).forEach((b) => b.addEventListener("click", () => { hs.kind = b.dataset.hk; App.refresh(false); }));
      $("#h-days").addEventListener("change", (e) => { hs.days = Number(e.target.value); App.refresh(true); });
      bindNodes(el);
    },
  });

  App.register("alerts", {
    needs: () => [hashView() === "advice" ? "api/advice" : "api/alerts"],
    async render(el) {
      if (hashView() === "advice") return adviceView(el);
      const d = await api("api/alerts");
      App.setFeatures(d.features);
      const all = d.alerts;
      const c = { critical: 0, warning: 0, info: 0 }; all.forEach((a) => { c[a.severity] = (c[a.severity] || 0) + 1; });
      App.setAlertCount(c);
      const list = all.filter((a) => (!al.sev || a.severity === al.sev) && (!al.src || a.source === al.src));
      const srcs = [...new Set(all.map((a) => a.source))];
      const f = d.features;
      const chip = (sev, key, n) => `<button class="chip ${al.sev === sev ? "on" : ""}" data-sev="${sev}">${t(key, { n })}</button>`;
      el.innerHTML = `${alTabs(false)}<div class="toolbar mt">${chip("", "al.all", all.length)}${chip("critical", "al.critical", c.critical)}${chip("warning", "al.warning", c.warning)}${chip("info", "al.info", c.info)}
          <span style="width:12px"></span>${srcs.map((s) => `<button class="chip ${al.src === s ? "on" : ""}" data-src="${esc(s)}">${esc(s)}</button>`).join("")}
          <span class="count">${f.alertmanager_url ? `<a href="${esc(f.alertmanager_url)}/#/silences/new" target="_blank" rel="noopener">${t("al.silence")} ↗</a>` : ""}</span>
          ${f.ai ? `<button class="ai" id="al-ai">${App.svg("sparkle")}${t("al.ai")}</button>` : ""}</div>
        <div id="al-ai-out"></div>
        <div class="panel">${list.length ? `<div class="alist">${list.map((a) => alertItem(a, true)).join("")}</div>`
          : calm(t(al.sev || al.src ? "al.noneFilter" : "al.none"))}</div>
        ${(d.muted || []).length ? `<details class="panel muted-panel mt"><summary>${icon("bellOff")}${t("mute.list", { n: d.muted.length })}</summary><div class="alist">${d.muted.map((a) =>
          `<div class="aitem" ${a.node ? `data-node="${esc(a.node)}"` : ""}><span class="sev" style="background:${sevVar(a.severity)}"></span><div><b>${App.alertText(a)}</b>
          <div class="meta">${sevBadge(a.severity)}<span>${a.muted.until ? t("mute.until", { by: esc(a.muted.by), t: fmt.dt(a.muted.until) }) : t("mute.forever", { by: esc(a.muted.by) })}</span>${a.muted.quiet ? `<span>${t("mute.isQuiet")}</span>` : ""}</div></div>
          <div class="when"><button type="button" class="ack-btn" data-unmute="${esc(a.id)}">${t("mute.show")}</button></div></div>`).join("")}</div></details>` : ""}`;
      bindAlTabs(el);
      $$("[data-sev]", el).forEach((b) => b.addEventListener("click", () => { al.sev = b.dataset.sev; App.refresh(false); }));
      $$("[data-src]", el).forEach((b) => b.addEventListener("click", () => { al.src = al.src === b.dataset.src ? "" : b.dataset.src; App.refresh(false); }));
      const b = $("#al-ai");
      if (b) b.addEventListener("click", async () => {
        const out = $("#al-ai-out");                     // l'écran peut avoir changé quand la réponse arrive
        b.disabled = true; out.innerHTML = `<div class="ai-box"><span class="spinner"></span>${t("d.aiRunning")}</div>`;
        try { out.innerHTML = App.aiBox(await App.post("api/ai/summary", { lang: I18n.lang })) + '<div style="height:14px"></div>'; }
        catch (e) { out.innerHTML = `<div class="ai-box">${t("ai.err")}</div><div style="height:14px"></div>`; }
        b.disabled = false;
      });
      bindNodes(el); App.hydrateIcons(el);
    },
  });

  // ================================================================ SERVICES
  // sauvegardes de la nuit : Veeam, Proxmox VE, Proxmox Backup Server
  const bk = { all: false };
  const BRES = { ok: "up", warning: "warning", failed: "down", late: "warning", running: "info", none: "unknown", off: "off" };
  function backupPanel(b) {
    if (!b || !b.sources.length) return `<div class="panel">${empty("save", t("bk.empty"), t("bk.emptyHint"))}</div>`;
    const c = b.count, bad = c.failed + c.late, jobs = b.sources.flatMap((s) => s.jobs), many = b.sources.length > 1;
    const rank = ["failed", "late", "warning", "running", "ok", "none", "off"];
    jobs.sort((x, y) => rank.indexOf(x.result) - rank.indexOf(y.result) || (y.last || 0) - (x.last || 0));
    const show = bk.all ? jobs : jobs.slice(0, Math.max(8, jobs.filter((j) => rank.indexOf(j.result) < 3).length));
    const open = b.sources.flatMap((s) => s.unprotected);
    const verdict = !jobs.length ? "" : bad ? `<span class="badge b-down">${lamp("down")}${t("bk.bad", { n: bad })}</span>` : c.warning ? `<span class="badge b-warning">${lamp("warning")}${t("bk.warn", { n: c.warning })}</span>` : `<span class="badge b-up">${lamp("up")}${t("bk.good")}</span>`;
    return `<div class="panel"><div class="bk-head"><h2>${t("bk.title")}</h2>${verdict}<span class="muted">${b.last ? t("bk.last", { t: fmt.dt(b.last) }) : ""}</span></div>
      ${b.sources.filter((s) => !s.up).map((s) => `<div class="notice" style="margin-bottom:10px"><b>${esc(s.source)}</b> : ${esc(s.error || "?")}</div>`).join("")}
      ${jobs.length ? `<div class="vl-scroll"><table class="t bk-table"><thead><tr><th>${t("col.status")}</th><th>${t("bk.job")}</th><th>${t("bk.when")}</th><th>${t("bk.next")}</th><th>${t("bk.target")}</th></tr></thead><tbody>${show.map((j) => `<tr>
        <td><span class="badge b-${BRES[j.result]}">${lamp(BRES[j.result])}${t(`bk.r.${j.result}`)}</span>${j.running && j.result !== "running" ? ` <span class="muted">${t("bk.r.running")}</span>` : ""}</td>
        <td><b>${esc(j.name)}</b><div class="muted" style="font-size:11.5px">${[many ? esc(j.source) : "", esc(j.kind), j.count ? t("bk.objects", { n: j.count }) : "", j.size ? fmt.bytes(j.size) : ""].filter(Boolean).join(" · ")}</div>${j.message ? `<div class="bk-msg">${esc(j.message)}</div>` : ""}</td>
        <td title="${esc(fmt.dt(j.last))}">${fmt.ago(j.last)}</td><td class="muted">${j.next ? fmt.dt(j.next) : "–"}</td><td class="muted">${esc(j.target)}</td></tr>`).join("")}</tbody></table></div>
        ${jobs.length > show.length || bk.all ? `<button class="linkish mt" id="bk-more">${bk.all ? t("ad.less") : t("bk.all", { n: jobs.length })}</button>` : ""}` : `<p class="muted">${t("bk.noJob")}</p>`}
      ${open.length ? `<div class="bk-open"><b>${t("bk.open", { n: open.length })}</b> <span class="muted">${esc(open.slice(0, 12).map((x) => x.name).join(", "))}${open.length > 12 ? "…" : ""}</span></div>` : ""}</div>`;
  }
  function gearPanel(list) {
    if (!list || !list.length) return "";
    return `<h2 class="sec-h">${t("gear.title")}</h2><div class="gear-grid">${list.map((g) => `<div class="panel gear" ${g.node ? `data-node="${esc(g.node)}"` : ""}>
      <div class="gear-h"><div class="tile-ic" style="--c:${App.GLEVEL[g.level]}">${roleIcon(g.kind)}</div><div><h3>${esc(I18n.name(g.name))}</h3><div class="muted">${esc(["UPS", "Printer"].includes(g.brand) ? t(`gear.${g.kind}`) : `${t(`gear.${g.kind}`)} ${g.brand}`)} · <span class="mono">${esc(g.ip)}</span></div></div></div>${App.gearBody(g)}</div>`).join("")}</div>`;
  }

  App.register("services", {
    needs: () => ["api/services"],
    async render(el) {
      const d = await api("api/services");
      const st = (u) => statusBadge(u === 1 ? "up" : u === 0 ? "down" : "unknown");
      el.innerHTML = `${backupPanel(d.backups)}${gearPanel(d.gear)}<div class="grid g-2 mt" style="align-items:start">
        <div class="panel"><h2>${t("svc.web")}</h2>${d.http.length ? `<table class="t"><thead><tr><th>${t("col.name")}</th><th>${t("col.status")}</th><th>${t("col.response")}</th><th>${t("col.code")}</th><th>${t("col.cert")}</th></tr></thead><tbody>${d.http.map((x) =>
          `<tr><td><b>${esc(x.name)}</b><div class="muted mono" style="font-size:11px">${esc(x.url)}</div></td><td>${st(x.up)}</td><td class="num">${x.duration_ms != null ? x.duration_ms + " ms" : "—"}</td><td>${x.code ?? "—"}</td>
           <td>${x.cert_days != null ? `<span class="badge ${x.cert_days < 15 ? "b-warning" : "b-up"}">${t("svc.days", { n: x.cert_days })}</span>` : "—"}</td></tr>`).join("")}</tbody></table>`
          : nothing("globe", t("svc.noHttp"))}</div>
        <div class="stack"><div class="panel"><h2>${t("svc.dns")}</h2><table class="t"><tbody>${d.dns.map((x) => `<tr><td><b>${esc(x.name)}</b> <span class="muted mono">${esc(x.ip)}</span></td><td>${st(x.up)}</td><td class="num">${x.duration_ms != null ? x.duration_ms + " ms" : "—"}</td></tr>`).join("") || `<tr><td>${nothing("server", t("svc.none"))}</td></tr>`}</tbody></table></div>
        <div class="panel"><h2>${t("svc.inet")}</h2><table class="t"><tbody>${d.internet.map((x) => `<tr><td><b>${esc(x.name)}</b> <span class="muted mono">${esc(x.ip)}</span></td><td>${st(x.up)}</td><td class="num">${fmt.ms(x.latency_ms)}</td></tr>`).join("")}</tbody></table></div></div></div>`;
      const more = $("#bk-more");
      if (more) more.addEventListener("click", () => { bk.all = !bk.all; App.refresh(false); });
      bindNodes(el); App.hydrateIcons(el);
    },
  });


  // ================================================================ MISE EN ROUTE
  const ANCHORS = {
    fr: { sites: "5-ajouter-un-bâtiment-ou-changer-dadressage", vmware: "6-connecter-vmware-vcenter-ou-esxi-seul", zabbix: "7-zabbix",
      agents: "8-installer-les-agents-sur-les-serveurs", notif: "9-recevoir-les-alertes-sur-telegram", brief: "le-brief-du-matin", snmp: "10-voir-les-ports-des-switchs-snmp-ubiquiti-unifi", unifi: "contrôleur-unifi", backups: "les-sauvegardes-de-la-nuit", full: "installation-légère", trouble: "12-dépannage" },
    en: { sites: "5-add-a-building-or-change-addressing", vmware: "6-connect-vmware-vcenter-or-standalone-esxi", zabbix: "7-zabbix",
      agents: "8-install-the-server-agents", notif: "9-get-alerts-on-telegram", brief: "the-morning-briefing", snmp: "10-see-switch-ports-snmp-ubiquiti-unifi", unifi: "unifi-controller", backups: "last-nights-backups", full: "light-install", trouble: "12-troubleshooting" },
  };
  // jeton des agents, demandé par la personne connectée (bouton) : gardé en mémoire de cette page seulement
  let shownToken = "";
  // étapes calculées depuis /api/setup ; essential = compte dans la progression
  function setupSteps(d) {
    const host = window.NETCOCKPIT_DEMO ? "<your-monitoring-host>" : location.hostname;
    const dir = d.install_dir || (I18n.lang === "fr" ? "<dossier de NetCockpit>" : "<NetCockpit folder>");
    const cmd = (c) => `<div class="cmdbox"><pre class="cmd">${esc(c)}</pre><button class="copy" type="button">${esc(t("su.copy"))}</button></div>`;
    const conf = cmd(`cd ${dir} && ./setup.sh --configure`);
    const W = App.words();
    const S = [];
    const add = (o) => S.push(o);
    const und = d.undeclared || [];
    add({ key: "sites", essential: true, title: t("su.sites.t", { w: W.many.toLowerCase() }),
      state: d.auto_sites ? "todo" : und.length ? "warn" : "done",
      sum: d.auto_sites ? t("su.sites.auto", { nets: (d.sites[0] || {}).subnets ? d.sites[0].subnets.join(", ") : "?" })
        : und.length ? t("su.sites.und", { list: und.map((u) => `${u.subnet} (${t("ov.devices_n", { n: u.count })})`).join(", ") })
        : d.sites.map((s) => `${I18n.name(s.name)} : ${s.subnets.join(", ")}`).join(" · "),
      how: `<p>${t("su.sites.how")}</p>${conf}` });
    const nm = d.names || {};
    add({ key: "names", essential: true, title: t("su.names.t"),
      state: !nm.total ? "todo" : nm.named / nm.total >= 0.6 ? "done" : "warn",
      sum: t("su.names.s", { n: nm.named || 0, total: nm.total || 0 }) + ((nm.found || []).length && !(nm.dns || []).length ? ` ${t("su.names.found", { l: nm.found.join(", ") })}` : ""), how: `<p>${t("su.names.how")}</p>${conf}` });
    const vm = d.vmware || {};
    add({ key: "vmware", essential: !!vm.configured, optional: !vm.configured, title: t("su.vm.t"),
      state: vm.up ? "done" : vm.configured || ((vm.detected || {}).vmware || []).length || ((vm.detected || {}).proxmox || []).length ? "warn" : "todo",
      sum: vm.up ? t("su.vm.ok", { n: vm.hosts, v: vm.vms }) : vm.configured ? t("su.vm.err", { e: vm.error || "?" })
        : (() => { const dt = vm.detected || {}; const p = [...(dt.vmware || []).map((i) => `VMware ESXi ${i}`), ...(dt.proxmox || []).map((i) => `Proxmox ${i}`)];
          return p.length ? t("su.vm.seen", { l: p.join(", ") }) : t("su.vm.none"); })(),
      how: `<p>${t("su.vm.how")}</p>${conf}` });
    const ag = d.agents || {};
    // installation légère : ni agents, ni notifications, ni Zabbix ; une seule étape dit comment les ajouter plus tard
    if (!d.light) add({ key: "agents", essential: true, title: t("su.ag.t"),
      state: !ag.total ? "todo" : ag.silent && ag.silent.length ? "warn" : "done",
      sum: !ag.total ? t("su.ag.none") : ag.silent && ag.silent.length ? t("su.ag.silent", { n: ag.silent.length, list: ag.silent.join(", "), host }) : t("su.ag.ok", { n: ag.alive }),
      // la commande porte l'empreinte du script : modifié en route, il n'est pas lancé
      how: `${ag.token_view && !shownToken ? `<p><b>1.</b> ${esc(t("su.ag.s1"))}</p><p><button class="ai" type="button" id="show-token">${esc(t("su.ag.show"))}</button></p>`
            : shownToken ? `<p><b>1.</b> ${esc(t("su.ag.shown"))}</p>` : `<p><b>1.</b> ${t("su.ag.token")}</p>${cmd(`grep AGENT_TOKEN= ${dir}/.env`)}`}
        <p><b>2.</b> ${t("su.ag.how")}</p>${cmd((ag.scripts || {}).windows ? `Set-ExecutionPolicy -Scope Process Bypass -Force\n$f = "$env:TEMP\\netcockpit-agent.ps1"\niwr http://${host}:8088/agents/windows/install.ps1 -OutFile $f -UseBasicParsing\nif ((Get-FileHash $f).Hash -eq '${ag.scripts.windows}') { & $f -Server ${host} -Token '<AGENT_TOKEN>' } else { '${t("su.ag.altered")}' }`
          : `Set-ExecutionPolicy -Scope Process Bypass -Force\niwr http://${host}:8088/agents/windows/install.ps1 -OutFile $env:TEMP\\install.ps1 -UseBasicParsing\n& $env:TEMP\\install.ps1 -Server ${host} -Token '<AGENT_TOKEN>'`)}
        <p><b>3.</b> ${t("su.ag.linux")}</p>${cmd((ag.scripts || {}).linux ? `f=$(mktemp) && curl -fsSL http://${host}:8088/agents/linux/install.sh -o "$f" \\\n  && echo "${ag.scripts.linux}  $f" | sha256sum -c --quiet - \\\n  && bash "$f" ${host} --token '<AGENT_TOKEN>'`
          : `curl -fsSL http://${host}:8088/agents/linux/install.sh | bash -s ${host} --token '<AGENT_TOKEN>'`)}
        ${(ag.scripts || {}).linux ? `<p class="muted">${t("su.ag.sum")}${d.https && location.protocol === "http:" && !window.NETCOCKPIT_DEMO ? ` ${t("su.ag.https", { u: `<a href="https://${esc(host)}:${d.https}/#/setup">https://${esc(host)}:${d.https}</a>` })}` : ""}</p>` : ""}
        <p><b>4.</b> ${esc(t("su.ag.s4"))}</p><p class="muted">${t("su.ag.not")}</p>${window.NETCOCKPIT_DEMO ? `<p class="muted">${esc(t("su.demoCmd"))}</p>` : ""}` });
    // mise à jour depuis une version sans jeton : les agents déjà installés sont acceptés sans lui, le temps de les réinstaller
    if (!d.light && ag.token === "optional") add({ key: "token", essential: true, title: t("su.tk.t"), state: "warn", sum: t("su.tk.s"),
      how: `<p>${t("su.tk.how")}</p>${cmd(`cd ${dir}\nsed -i 's/^AGENT_AUTH=.*/AGENT_AUTH=required/' .env\n./setup.sh`)}` });
    const ch = d.notifications || [];
    if (!d.light) add({ key: "notif", essential: true, title: t("su.no.t"), state: ch.length ? "done" : "todo",
      sum: ch.length ? t("su.no.ok", { list: ch.map((c) => c[0].toUpperCase() + c.slice(1)).join(", ") }) : t("su.no.none"),
      how: `<p>${t("su.no.how")}</p>${conf}` });
    // brief du matin : seulement quand un canal existe, il part par les mêmes
    const br = d.briefing || {};
    if (ch.length && d.briefing) {
      const days = br.days || [];
      const dayName = (n) => new Date(2024, 0, n).toLocaleDateString(I18n.locale, { weekday: "long" });   // 1 janvier 2024 : un lundi
      const dtxt = days.length === 7 ? t("su.br.every") : days.join() === "1,2,3,4,5" ? t("su.br.week") : days.map(dayName).join(", ");
      const range = days.length > 1 && days[days.length - 1] - days[0] === days.length - 1 ? `${days[0]}-${days[days.length - 1]}` : days.join(",") || "1-5";
      add({ key: "brief", optional: true, title: t("su.br.t"), state: !br.enabled ? "off" : br.error ? "warn" : "done",
        sum: !br.enabled ? t("su.br.off") : [t("su.br.on", { days: dtxt, time: br.time }), br.sent ? t("su.br.last", { t: fmt.dt(br.sent) }) : "",
          br.error ? t("su.br.err") : ""].filter(Boolean).join(" "),
        how: `<p>${t("su.br.how")}</p>${cmd(`MORNING_BRIEFING=${br.time || "off"}\nMORNING_BRIEFING_DAYS=${range}\nNOTIFY_LANG=${br.lang || "fr"}`)}
          <p class="br-act"><button class="ai" type="button" id="br-preview">${esc(t("su.br.preview"))}</button>
          <button class="ai" type="button" id="br-send">${esc(t("su.br.send"))}</button></p><pre class="cmd br-out hidden" id="br-out"></pre>` });
    }
    const zb = d.zabbix || {};
    if (!d.light) add({ key: "zabbix", essential: !!zb.enabled, optional: !zb.enabled, title: t("su.zb.t"),
      state: !zb.enabled ? "off" : zb.up ? "done" : "warn",
      sum: !zb.enabled ? t("su.zb.off") : zb.up ? t("su.zb.ok") : t("su.zb.err", { e: zb.error || "?" }), how: `<p>${t("su.zb.how")}</p>` });
    const un = d.unifi || {};       // proposé seulement avec du matériel Ubiquiti sur le réseau
    if (un.configured || un.detected) add({ key: "unifi", optional: true, title: t("su.un.t"), state: un.up ? "done" : un.configured ? "warn" : "todo",
      sum: un.up ? t("su.un.ok", { n: un.switches, a: t("su.un.aps", { n: un.aps }) }) : un.configured ? t("su.un.err", { e: un.error || "?" }) : t("su.un.seen", { n: un.detected }),
      how: `<p>${t("su.un.how")}</p>${conf}` });
    const sn = d.snmp || {};
    add({ key: "snmp", optional: true, title: t("su.sn.t"), state: sn.configured ? (sn.errors ? "warn" : "done") : "todo",
      sum: sn.configured ? t("su.sn.ok", { n: sn.devices, e: sn.errors ? t("su.sn.errs", { n: sn.errors }) : "" }) + ((sn.waiting || []).length ? ` ${t("su.sn.waiting", { l: sn.waiting.join(", ") })}` : "") : t("su.sn.none"),
      how: `<p>${t("su.sn.how")}</p>${conf}` });
    const bks = (d.backups || {}).sources || [], bko = bks.filter((x) => !x.up);
    add({ key: "backups", optional: true, title: t("su.bk.t"), state: !bks.length ? "todo" : bko.length ? "warn" : "done",
      sum: !bks.length ? t("su.bk.none") : bko.length ? bko.map((x) => `${x.name} : ${x.error || "?"}`).join(" · ") : t("su.bk.ok", { l: bks.map((x) => x.name).join(", "), n: bks.reduce((a, x) => a + x.jobs, 0) }),
      how: `<p>${t("su.bk.how")}</p>${conf}` });
    if (!d.light) add({ key: "web", optional: true, title: t("su.web.t"), state: d.http_checks ? "done" : "todo",
      sum: d.http_checks ? t("su.web.ok", { n: d.http_checks }) : t("su.web.none"),
      how: `<p>${t("su.web.how")}</p>${cmd('http_checks:\n  - { name: Intranet, url: "https://intranet.example.local" }\n  - { name: Webmail, url: "https://mail.example.com" }')}` });
    add({ key: "ai", optional: true, title: t("su.ai.t"), state: d.ai ? "done" : "todo", sum: d.ai ? t("su.ai.ok") : t("su.ai.none"),
      how: `<p>${t("su.ai.how")}</p>` });
    if (d.light) add({ key: "full", optional: true, title: t("su.full.t"), state: "off", sum: t("su.full.s"),
      how: `<p>${t("su.full.how")}</p>${cmd(`cd ${dir} && ./setup.sh --full`)}` });
    return S;
  }
  function setupRemaining(d) { return setupSteps(d).filter((s) => s.essential && s.state !== "done").length; }
  function setupBadge(d) {
    const n = setupRemaining(d), b = $("#nav-setup");
    if (b) { b.textContent = n; b.classList.toggle("hidden", !n); }
    return n;
  }
  App.setupRemaining = setupRemaining; App.setupBadge = App.state.onSetup = setupBadge;

  const setupView = {
    needs: () => ["api/setup"],
    async render(el) {
      const d = await api("api/setup");
      setupBadge(d);
      const steps = setupSteps(d);
      const ess = steps.filter((s) => s.essential);
      const done = ess.filter((s) => s.state === "done").length;
      const anchors = ANCHORS[I18n.lang] || ANCHORS.en;
      const COL = { done: "var(--up)", todo: "var(--line2)", warn: "var(--warning)", off: "var(--off)" };
      let num = 0;
      const items = steps.map((s) => {
        num++;
        const ic = s.state === "done" ? icon("check") : s.state === "warn" ? "!" : s.state === "off" ? "–" : num;
        const guide = anchors[s.key] ? ` <a href="${App.guideUrl()}#${anchors[s.key]}" target="_blank" rel="noopener">${t("su.guide")} ↗</a>` : "";
        const how = `<div class="st-how">${s.how}${guide ? `<p>${guide}</p>` : ""}</div>`;
        return `<div class="panel step"><span class="st-ic" style="--c:${COL[s.state]}">${ic}</span>
          <div><h3>${esc(s.title)}${s.optional ? `<span class="st-opt">${t("su.optional")}</span>` : ""}</h3><div class="st-sum">${esc(s.sum)}</div>
          ${s.state === "done" || s.state === "off" ? `<details><summary>${t("su.review")}</summary>${how}</details>` : how}</div>
          <span class="badge b-${s.state === "done" ? "up" : s.state === "warn" ? "warning" : s.state === "off" ? "off" : "info"}">${t(`su.state.${s.state}`)}</span></div>`;
      }).join("");
      el.innerHTML = `<div class="setup-head"><h2>${t("su.progress", { n: done, total: ess.length })}</h2>
          ${segBar([{ v: done, c: "var(--up)" }, { v: ess.length - done, c: "var(--line2)" }])}</div>
        <div class="muted">${done === ess.length ? t("su.done") : t("su.intro")}</div>
        <div class="steps">${items}</div>`;
      if (shownToken) el.querySelectorAll("pre.cmd").forEach((p) => { p.textContent = p.textContent.split("<AGENT_TOKEN>").join(shownToken); });
      el.querySelectorAll(".cmdbox .copy").forEach((b) => b.addEventListener("click", () => {
        const pre = b.previousElementSibling, text = pre.textContent;
        const done = () => { b.textContent = t("su.copied"); setTimeout(() => { b.textContent = t("su.copy"); }, 1500); };
        // navigator.clipboard n'existe qu'en HTTPS ou sur localhost : en HTTP sur le réseau, sélection + execCommand
        if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(done, () => {}); return; }
        const r = document.createRange(); r.selectNodeContents(pre); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
        try { if (document.execCommand("copy")) done(); } catch (e) { /* le texte reste sélectionné : Ctrl+C */ }
      }));
      const sb = el.querySelector("#show-token");
      if (sb) sb.addEventListener("click", async () => {
        sb.disabled = true;
        try {
          const r = await api("api/agent-token");
          if (r && /^[A-Za-z0-9_-]{16,128}$/.test(r.token || "")) { shownToken = r.token; await setupView.render(el); }
        } catch (e) { sb.disabled = false; sb.textContent = e.message; }
      });
      const pv = el.querySelector("#br-preview"), out = el.querySelector("#br-out");
      if (pv) pv.addEventListener("click", async () => {
        pv.disabled = true;
        try { const r = await api("api/briefing"); out.textContent = `${r.title}\n\n${r.body}`; out.classList.remove("hidden"); }
        catch (e) { out.textContent = t("su.br.fail", { e: e.message }); out.classList.remove("hidden"); }
        pv.disabled = false;
      });
      const bs = el.querySelector("#br-send");
      if (bs) bs.addEventListener("click", async () => {
        bs.disabled = true;
        try { await App.post("api/briefing/send"); bs.textContent = t("su.br.sent"); }
        catch (e) { bs.textContent = e.status === 429 ? t("su.br.wait") : t("su.br.fail", { e: e.message }); }
        setTimeout(() => { bs.disabled = false; bs.textContent = t("su.br.send"); }, 4000);
      });
      App.hydrateIcons(el);
    },
  };
  App.register("setup", setupView);

  App.init();
})();
