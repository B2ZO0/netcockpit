"""Counts on the overview and TV screens agree with their number: "1 absent, 1 éteint", "5 absents, 2 éteints"."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "cockpit" / "static"
VIEWS = (STATIC / "views.js").read_text(encoding="utf-8")

# i18n.js loaded as in the browser, then the helper of views.js that writes "absent, off"
RUN = r"""
const vm = require("vm"), fs = require("fs");
const [dir, lang, helper, cases] = process.argv.slice(1);
const sandbox = {
  localStorage: { getItem: (k) => (k === "cockpit.lang" ? JSON.stringify(lang) : null), setItem() {} },
  navigator: { language: lang }, document: { documentElement: {} },
};
const ctx = vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(`${dir}/i18n.js`, "utf8"), ctx);
vm.runInContext(helper, ctx);
console.log(JSON.stringify(JSON.parse(cases).map(([a, o]) => vm.runInContext(`absentOff({ absent: ${a}, off: ${o} })`, ctx))));
"""


def helper():
    m = re.search(r"^\s*const absentOff = .*;$", VIEWS, re.M)
    return m.group(0) if m else ""


def phrases(lang, cases):
    p = subprocess.run(["node", "-e", RUN, str(STATIC), lang, helper(), json.dumps(cases)], capture_output=True,
                       text=True, check=True, timeout=30)
    return json.loads(p.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AbsentAndOff(unittest.TestCase):
    def test_every_screen_uses_the_helper(self):
        self.assertTrue(helper(), "views.js has no absentOff helper")
        self.assertEqual(VIEWS.count('t("g.absentOff"'), 1, "absent/off written without the helper")

    def test_french_agrees_with_each_number(self):
        self.assertEqual(phrases("fr", [[1, 1], [5, 2], [0, 0]]),
                         ["1 absent, 1 éteint", "5 absents, 2 éteints", "0 absent, 0 éteint"])

    def test_english(self):
        self.assertEqual(phrases("en", [[1, 1], [5, 2]]), ["1 absent, 1 off", "5 absent, 2 off"])


if __name__ == "__main__":
    unittest.main()
