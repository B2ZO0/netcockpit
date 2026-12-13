"""Changing screen quickly: the screen shown is always the one chosen last, even when the previous one answers later."""
import json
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
const delays = { "api/slow": 120, "api/fast": 10 };
const errors = [];
const sandbox = {
  setTimeout, clearTimeout, setInterval: () => 0, console: { error: (e) => errors.push(String(e)), log() {} },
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
  for (const name of ["slow", "fast"]) App.register(name, {
    async render(el) { const d = await App.api("api/" + name); el.innerHTML = "screen " + d.screen; } });
  App.init();`, ctx);
setTimeout(() => { sandbox.location.hash = "#/fast"; listeners.hashchange(); }, 20);
setTimeout(() => {
  console.log(JSON.stringify({ view: $("#view").innerHTML, title: $("#page-title").textContent, lost: errors }));
}, 400);
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class QuickScreenChange(unittest.TestCase):
    def test_the_last_screen_chosen_stays_on_screen(self):
        p = subprocess.run(["node", "-e", RUN, str(STATIC)], capture_output=True, text=True, check=True, timeout=30)
        out = json.loads(p.stdout)
        self.assertEqual(out["view"], "screen api/fast", "the previous screen, slower, replaced the one chosen last")
        self.assertEqual(out["lost"], [], "a screen left while loading is not an error")


if __name__ == "__main__":
    unittest.main()
