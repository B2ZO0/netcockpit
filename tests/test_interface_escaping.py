"""The interface shows the values it does not know (a status or a severity outside its list) as plain text."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "cockpit" / "static"

# i18n.js and core.js loaded as in the browser (classic scripts sharing one global scope), with just enough of a page
RUN = r"""
const vm = require("vm"), fs = require("fs");
const [dir, lang, calls] = process.argv.slice(1);
const el = { style: {}, lang: "" };
const sandbox = {
  localStorage: { getItem: (k) => (k === "cockpit.lang" ? JSON.stringify(lang) : null), setItem() {} },
  navigator: { language: lang },
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  document: { documentElement: el, querySelector: () => null, querySelectorAll: () => [] },
};
sandbox.window = sandbox;
const ctx = vm.createContext(sandbox);
for (const f of ["i18n.js", "core.js"]) vm.runInContext(fs.readFileSync(`${dir}/${f}`, "utf8"), ctx, { filename: f });
const out = JSON.parse(calls).map(([fn, arg]) => vm.runInContext(`App.${fn}(${JSON.stringify(arg)})`, ctx));
console.log(JSON.stringify(out));
"""


def run(lang, calls):
    p = subprocess.run(["node", "-e", RUN, str(STATIC), lang, json.dumps(calls)], capture_output=True, text=True,
                       check=True, timeout=30)
    return json.loads(p.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BadgesShowPlainText(unittest.TestCase):
    MARK = '<u data-x="1">x</u>'

    def test_unknown_severity_is_text(self):
        for lang in ("fr", "en"):
            (html,) = run(lang, [["sevBadge", self.MARK]])
            self.assertNotIn("<u", html, lang)
            self.assertIn("&lt;u", html, lang)

    def test_unknown_status_is_text(self):
        for lang in ("fr", "en"):
            (html,) = run(lang, [["statusBadge", self.MARK]])
            self.assertNotIn("<u", html, lang)
            self.assertIn("&lt;u", html, lang)

    def test_known_values_keep_their_words(self):
        crit, down = run("fr", [["sevBadge", "critical"], ["statusBadge", "down"]])
        self.assertIn(">Critique</span>", crit)
        self.assertIn("En panne</span>", down)
        crit, down = run("en", [["sevBadge", "critical"], ["statusBadge", "down"]])
        self.assertIn(">Critical</span>", crit)
        self.assertIn("Down</span>", down)


if __name__ == "__main__":
    unittest.main()
