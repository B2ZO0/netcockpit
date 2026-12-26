/* NetCockpit : « Nouveautés de la 1.3 », une courte visite montrée une fois après la mise à jour.
   Neuf étapes, passables à tout moment, à revoir depuis Personnaliser. Jamais en mode télé. */
const Tour = (() => {
  const VERSION = "1.3";
  const { $, esc, store } = App;
  const t = (k, p) => I18n.t(k, p);
  // ce que chaque étape montre : un élément de la page (le premier trouvé), ou rien pour l'écran entier
  const STEPS = [
    { k: "design", at: [] },
    { k: "look", at: ["#btn-look", "#btn-look-top"] },
    { k: "team", at: ['[data-card="problems"]'] },
    { k: "soon", at: ['[data-card="upcoming"]'] },
    { k: "map", at: ['#nav a[data-view="topology"]'] },
    { k: "explore", at: ['#nav a[data-view="topology"]'] },
    { k: "vlan", at: ['#nav a[data-view="switches"]'] },
    { k: "journal", at: ['#nav a[data-view="history"]'] },
    { k: "backup", at: ['#nav a[data-view="services"]'] },
  ];
  let step = 0, box, hl;

  const visible = (el) => el && el.offsetParent !== null && el.getBoundingClientRect().width > 0;
  const target = (s) => s.at.map((q) => document.querySelector(q)).find(visible);

  function place() {
    const s = STEPS[step], el = target(s);
    const pad = 8, vw = innerWidth, vh = innerHeight;
    if (el) {
      if (el.closest("#view")) el.scrollIntoView({ block: "center", behavior: "instant" });
      const r = el.getBoundingClientRect();
      hl.classList.remove("blank");
      Object.assign(hl.style, { left: `${r.left - pad}px`, top: `${r.top - pad}px`, width: `${r.width + 2 * pad}px`, height: `${r.height + 2 * pad}px` });
      const w = Math.min(380, vw - 24), bh = box.offsetHeight || 220;
      let x = r.right + 18, y = r.top;                            // à droite de ce qu'on montre, sinon dessous, sinon dessus
      if (x + w > vw - 12) { x = Math.min(Math.max(12, r.left), vw - w - 12); y = r.bottom + 18; }
      if (y + bh > vh - 12) y = Math.max(12, r.top - bh - 18);
      if (y < 12) y = 12;
      Object.assign(box.style, { left: `${x}px`, top: `${y}px`, transform: "none" });
    } else {
      hl.classList.add("blank");                                  // rien à montrer : tout l'écran s'assombrit
      Object.assign(hl.style, { left: "50%", top: "50%", width: "0px", height: "0px" });
      Object.assign(box.style, { left: "50%", top: "50%", transform: "translate(-50%, -50%)" });
    }
  }

  function draw() {
    const s = STEPS[step], last = step === STEPS.length - 1;
    box.innerHTML = `<div class="tour-kicker">${esc(t("tour.kicker", { v: VERSION }))} · ${step + 1}/${STEPS.length}</div>
      <h3>${esc(t(`tour.${s.k}.t`))}</h3><p>${esc(t(`tour.${s.k}.d`))}</p>
      <div class="tour-foot"><span class="tour-dots">${STEPS.map((_, i) => `<i class="${i === step ? "on" : ""}"></i>`).join("")}</span>
        <button type="button" class="tour-skip">${esc(t(last ? "tour.close" : "tour.skip"))}</button>
        <button type="button" class="tour-next ai">${esc(t(last ? "tour.done" : "tour.next"))}</button></div>`;
    box.querySelector(".tour-next").addEventListener("click", () => (last ? close() : go(step + 1)));
    box.querySelector(".tour-skip").addEventListener("click", close);
    box.classList.remove("in"); void box.offsetWidth; box.classList.add("in");
    place();
    box.querySelector(".tour-next").focus({ preventScroll: true });
  }
  function go(i) { step = i; draw(); }

  function key(e) {
    if (!box) return;
    if (e.key === "Escape") close();
    if (e.key === "ArrowRight" && step < STEPS.length - 1) go(step + 1);
    if (e.key === "ArrowLeft" && step > 0) go(step - 1);
  }

  function open() {
    if (box || document.body.classList.contains("tv-mode")) return;
    if ((location.hash.replace(/^#\//, "") || "overview") !== "overview") location.hash = "#/overview";
    $("#modal").classList.add("hidden");
    hl = document.createElement("div"); hl.className = "tour-hl"; hl.setAttribute("aria-hidden", "true");
    box = document.createElement("div"); box.className = "tour"; box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true");
    document.body.append(hl, box);
    step = 0; draw();
    addEventListener("resize", place); addEventListener("keydown", key);
  }
  function close() {
    store.set("tour", VERSION);
    removeEventListener("resize", place); removeEventListener("keydown", key);
    if (box) { box.remove(); hl.remove(); box = hl = null; }
  }

  // une fois par navigateur et par version, sur la vue d'ensemble, après l'ouverture
  function maybe() {
    if (store.get("tour") === VERSION || box) return;
    if ((location.hash.replace(/^#\//, "") || "overview") !== "overview" || document.body.classList.contains("tv-mode")) return;
    setTimeout(() => { if (!document.getElementById("lq-open") && store.get("tour") !== VERSION) open(); }, document.getElementById("lq-open") ? 2300 : 900);
  }

  return { open, close, maybe, VERSION };
})();
