/* NetCockpit : effets « liquide et verre » du style Nouveau.
   Tout est coupé avec Effets désactivés, sur un ordinateur qui demande moins d'animations,
   en style Classique et en mode télé. Rien ne bloque l'écran : les calques ignorent la souris
   et disparaissent d'eux-mêmes. */
const Liquid = (() => {
  const root = document.documentElement;
  const on = () => typeof Look !== "undefined" && Look.fx() && root.dataset.style === "new" && !document.body.classList.contains("tv-mode");
  const ss = { get: (k) => { try { return sessionStorage.getItem(k); } catch (e) { return "1"; } }, set: (k, v) => { try { sessionStorage.setItem(k, v); } catch (e) { /* ignoré */ } } };
  const NS = "http://www.w3.org/2000/svg";

  // ------------------------------------------------------------ ouverture : des gouttes se rejoignent et forment le logo, une fois par session
  const GOO = `<filter id="lq-goo" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur in="SourceGraphic" stdDeviation="9" result="b"/>
    <feColorMatrix in="b" mode="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 22 -9"/></filter>`;
  function opening() {
    if (!on() || ss.get("cockpit.opened") || location.hash.startsWith("#/tv")) return;
    ss.set("cockpit.opened", "1");
    const el = document.createElement("div");
    el.id = "lq-open"; el.setAttribute("aria-hidden", "true");
    const drops = [[-150, -70, 26], [140, -110, 20], [170, 90, 24], [-120, 120, 18], [10, -170, 16], [-30, 160, 14]]
      .map(([x, y, r], i) => `<circle class="lq-drop" cx="200" cy="200" r="${r}" style="--dx:${x}px;--dy:${y}px;animation-delay:${i * 45}ms"/>`).join("");
    el.innerHTML = `<svg viewBox="0 0 400 400"><defs>${GOO}</defs>
      <g filter="url(#lq-goo)" class="lq-blob">${drops}<circle class="lq-core" cx="200" cy="200" r="46"/></g>
      <g class="lq-mark" fill="none" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="200" cy="200" r="52" stroke-width="9" pathLength="1"/>
        <path d="M157 208 243 189" stroke-width="9" pathLength="1"/>
        <path class="lq-chev" d="m177 224 23-19 23 19" stroke-width="10" pathLength="1"/></g></svg>`;
    document.body.appendChild(el);
    setTimeout(() => el.classList.add("out"), 1150);
    setTimeout(() => el.remove(), 1900);
  }

  // ------------------------------------------------------------ une goutte part du doigt ou de la souris à chaque clic sur un bouton
  function ripple(e) {
    if (!on()) return;
    const b = e.target.closest("button, .seg a, .gauge.click, .cat");
    if (!b || b.closest("#lq-open, #rail")) return;           // pas dans le menu : l'onde déborderait sur les icônes voisines
    const r = b.getBoundingClientRect(), d = Math.max(r.width, r.height) * 2.2;
    const s = document.createElement("span");
    s.className = "lq-ripple";
    s.style.cssText = `left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px;width:${d}px;height:${d}px`;
    if (getComputedStyle(b).position === "static") b.style.position = "relative";
    const box = document.createElement("span"); box.className = "lq-ripple-box"; box.appendChild(s);      // l'onde s'arrête au bord du bouton
    b.appendChild(box);
    setTimeout(() => box.remove(), 650);
  }

  // ------------------------------------------------------------ un écran arrive : il est déjà complet et net, il finit juste sa course
  /* Jamais de fondu depuis le vide ni de flou : c'était l'éclair à chaque clic. En cliquant vite, rien ne bouge. */
  let arrived = 0;
  function arrive(view) {
    const now = performance.now(), quick = now - arrived < 420;
    arrived = now;
    if (quick || !on() || view.classList.contains("enter") || view.classList.contains("full") || !view.animate) return;
    [...view.children].slice(0, 8).forEach((c, i) =>
      c.animate([{ transform: `translateY(${10 + i * 5}px)` }, { transform: "none" }], { duration: 300 + i * 25, easing: "cubic-bezier(.2, .8, .2, 1)" }));
  }

  // ------------------------------------------------------------ une nouvelle alerte tombe comme une goutte (pas au premier affichage)
  const seen = new Set();
  let primed = false;
  function drops(rootEl) {
    const items = [...(rootEl || document).querySelectorAll(".aitem[data-aid]")];
    const fresh = items.filter((x) => !seen.has(x.dataset.aid));
    fresh.forEach((x) => seen.add(x.dataset.aid));
    if (!primed) { primed = true; return; }
    if (!on()) return;
    fresh.forEach((x, i) => { x.style.animationDelay = `${i * 70}ms`; x.classList.add("lq-fall"); });
  }

  function init() {
    opening();
    document.addEventListener("pointerdown", ripple, { passive: true });
  }

  return { init, opening, ripple, arrive, drops, on };
})();
