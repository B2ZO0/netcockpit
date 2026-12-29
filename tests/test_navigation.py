"""Changing screen quickly: the screen shown is always the one chosen last, even when the previous one answers later."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "cockpit" / "static"

# i18n.js and core.js as in the browser, with a page reduced to what they touch. Two screens: "slow" waits 120 ms for
# its data, "fast" 10 ms. The user opens "slow", then "fast" right away.
RUN = r"""
const vm = require("vm"), fs = require("fs");
const dir = process.argv[1];
const els = {}, listeners = {};
const fake = (name) => new Proxy({ name, style: {}, dataset: {}, innerHTML: "", textContent: "", className: "",
  classList: { add() {}, remove() {}, toggle() {}, contains: () => false } }, {
  get: (o, k) => (k in o ? o[k] : () => undefined),
});
const $ = (s) => els[s] || (els[s] = fake(s));
const delays = { "api/slow": 120, "api/fast": 10, "api/late": 700 };
const errors = [];
const shown = [], seen = () => { const v = $("#view").innerHTML; if (shown[shown.length - 1] !== v) shown.push(v); };
const sandbox = {
  setTimeout, clearTimeout, AbortController, setInterval: () => 0, console: { error: (e) => errors.push(String(e)), log() {} },
  localStorage: { getItem: () => null, setItem() {} }, navigator: { language: "en" },
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  location: { hash: "#/slow", href: "" },
  fetch: (path) => new Promise((res) => setTimeout(() => res({ ok: true, status: 200,
    json: async () => ({ screen: path.split("?")[0], required: false, sites: [] }) }), delays[path.split("?")[0]] || 1)),
  document: { documentElement: fake("html"), body: fake("body"), title: "", hidden: false,
    querySelector: $, querySelectorAll: () => [], addEventListener() {} },
};
sandbox.window = sandbox;
sandbox.window.addEventListener = (ev, fn) => { listeners[ev] = fn; };
const ctx = vm.createContext(sandbox);
for (const f of ["i18n.js", "core.js"]) vm.runInContext(fs.readFileSync(`${dir}/${f}`, "utf8"), ctx, { filename: f });
vm.runInContext(`
  for (const name of ["slow", "fast", "late"]) App.register(name, {
    needs: () => ["api/" + name],
    async render(el) { const d = await App.api("api/" + name); el.innerHTML = "screen " + d.screen; } });
  App.init();`, ctx);
const steps = JSON.parse(process.argv[2]);
for (const [at, name] of steps) setTimeout(() => { sandbox.location.hash = "#/" + name; listeners.hashchange(); }, at);
const watch = setInterval(seen, 4), end = steps[steps.length - 1][0] + 1000;
setTimeout(() => {
  clearInterval(watch);
  console.log(JSON.stringify({ view: $("#view").innerHTML, title: $("#page-title").textContent, lost: errors, shown: shown.map((v) => (/loading/.test(v) ? "loading" : v)) }));
}, end);
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class QuickScreenChange(unittest.TestCase):
    def play(self, *steps):
        p = subprocess.run(["node", "-e", RUN, str(STATIC), json.dumps(steps)], capture_output=True, text=True, check=True, timeout=30)
        out = json.loads(p.stdout)
        self.assertEqual(out["lost"], [], "a screen left while loading is not an error")
        return out

    def test_the_last_screen_chosen_stays_on_screen(self):
        out = self.play([20, "fast"])
        self.assertEqual(out["view"], "screen api/fast", "the previous screen, slower, replaced the one chosen last")

    def test_no_empty_screen_between_two_screens(self):
        out = self.play([300, "fast"], [500, "slow"], [800, "fast"])
        self.assertEqual(out["shown"], ["loading", "screen api/slow", "screen api/fast", "screen api/slow", "screen api/fast"],
                         "the old screen stays until the new one is complete: emptied first, every click is a flash")

    def test_a_screen_passed_over_quickly_is_never_shown(self):
        out = self.play([300, "slow"], [330, "late"], [360, "fast"])
        self.assertEqual(out["shown"], ["loading", "screen api/slow", "screen api/fast"])

    def test_a_long_wait_says_so(self):
        out = self.play([300, "late"])
        self.assertEqual(out["shown"], ["loading", "screen api/slow", "loading", "screen api/late"])


class NoFlash(unittest.TestCase):
    """What an animation or a forgotten declaration would bring back without any test on the content noticing."""

    def test_every_screen_says_what_it_needs(self):
        for f in ("views.js", "topo.js"):
            src = (STATIC / f).read_text()
            for m in re.finditer(r'App\.register\("(\w+)", (\{|setupView)', src):
                at = m.end() if m[2] == "{" else src.index("const setupView = {")
                self.assertIn("needs: () =>", src[at:at + 120], f"{m[1]}: without needs, the screen is emptied while its data loads")

    def test_the_highlight_of_the_menu_is_the_icon_itself(self):
        """A bubble placed by calculation jumped past its icon, and stayed one icon off when an entry of the menu appeared."""
        self.assertNotIn("getElementById(\"nav\")", (STATIC / "liquid.js").read_text())
        self.assertRegex((STATIC / "style.css").read_text(), r'\[data-style="new"\] #nav a\.active[^{}]*\{[^{}]*transition: none[^{}]*background: linear-gradient')

    def test_the_arrival_of_a_screen_only_moves_it(self):
        src = (STATIC / "liquid.js").read_text()
        body = src[src.index("function arrive("):]
        body = body[:body.index("\n  }\n")]
        self.assertNotRegex(body, "opacity|filter|scale", "a screen is whole and sharp from its first image")
        self.assertIn("quick", body, "clicking quickly, nothing moves")

    def test_no_fade_or_blur_when_a_screen_opens(self):
        css = (STATIC / "style.css").read_text()
        for rule in re.findall(r"#view[^{},]*>[^{}]*\{[^{}]*animation:[^{}]*\}", css):
            self.assertIn("#view.enter ", rule, "only the first overview after opening NetCockpit rises")
        self.assertIn("if (enter.done) return;", (STATIC / "look.js").read_text())


if __name__ == "__main__":
    unittest.main()
