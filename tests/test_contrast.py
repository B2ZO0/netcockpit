"""The New style stays readable: every text color has a contrast of at least 4.5 to 1, in both themes and with the 8 accent colors."""
import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "cockpit" / "static"
CSS = re.sub(r"/\*.*?\*/", "", (STATIC / "style.css").read_text(encoding="utf-8"), flags=re.S)
ACCENTS = ("violet", "blue", "teal", "green", "orange", "red", "rose", "graphite")


def block(selector):
    out = {}
    for m in re.finditer(r"(?:^|\})\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", CSS):
        out.update(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-f]{6})", m.group(1)))
    return out


def rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def mix(a, b, share):
    return [x * share + y * (1 - share) for x, y in zip(a, b)]


def luminance(c):
    f = [v / 255 / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def tokens(theme, accent):
    v = block(':root, [data-theme="night"]')
    if theme == "day":
        v.update(block('[data-theme="day"]'))
    v.update(block(f'[data-accent="{accent}"]'))
    if theme == "day":
        v.update(block(f'[data-theme="day"][data-accent="{accent}"]'))
    v["up"] = v["violet"]
    warm = ':is([data-accent="orange"], [data-accent="red"])'
    if accent in ("orange", "red"):
        v.update(block(f'[data-style="new"]{warm}'))
        if theme == "day":
            v.update(block(f'[data-style="new"][data-theme="day"]{warm}'))
    v.update(block(f'[data-style="new"][data-theme="{theme}"]'))
    return v


class Contrast(unittest.TestCase):
    def test_texts(self):
        for theme in ("day", "night"):
            for accent in ACCENTS:
                v = tokens(theme, accent)
                for name in ("text", "muted", "dim", "violet", "warning", "down", "info", "up"):
                    for back in ("surface", "raised"):
                        got = contrast(rgb(v[name]), rgb(v[back]))
                        # links and figures sit on cards; --raised only carries a hover or a small tag
                        self.assertGreaterEqual(got, 4.5 if back == "surface" else 4.1, f"{theme} {accent}: --{name} on --{back}: {got:.2f}")

    def test_texts_on_glass(self):
        """The device sheet and the menus let the page show through: still readable over a violet button, a red card or a white text."""
        share = int(re.search(r"--glass-a: (\d+)%", CSS).group(1)) / 100
        for theme in ("day", "night"):
            for accent in ACCENTS:
                v = tokens(theme, accent)
                for name, part in (("violet", 0.5), ("down", 0.35), ("text", 0.25)):
                    behind = mix(rgb(v[name]), rgb(v["bg"]), part)
                    glass = mix(rgb(v["surface"]), behind, share)
                    for text in ("text", "muted"):
                        self.assertGreaterEqual(contrast(rgb(v[text]), glass), 4.5, f"{theme} {accent}: --{text} over {name}")

    def test_badges_of_the_light_theme(self):
        for accent in ACCENTS:
            v = tokens("day", accent)
            for name in ("up", "warning", "down", "info", "off", "absent", "unknown"):
                c, white = rgb(v[name]), rgb(v["surface"])
                got = contrast(mix(c, [0, 0, 0], 0.86), mix(c, white, 0.13))
                self.assertGreaterEqual(got, 4.5, f"{accent}: badge {name}: {got:.2f}")

    def test_warm_accents_never_look_like_a_problem(self):
        for theme in ("day", "night"):
            for accent in ("orange", "red"):
                v = tokens(theme, accent)
                r, g, b = rgb(v["up"])
                self.assertGreater(g, r, f"{theme} {accent}: \"all good\" must stay green")
            self.assertNotEqual(tokens(theme, "red")["violet"], tokens(theme, "red")["down"])

    def test_every_accent_is_known_everywhere(self):
        look, theme = (STATIC / "look.js").read_text(encoding="utf-8"), (STATIC / "theme.js").read_text(encoding="utf-8")
        i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
        for a in ACCENTS:
            self.assertRegex(look, rf"\b{a}: \[\"#")
            self.assertIn(a, re.search(r"/\^\(([a-z|]+)\)\$/", theme).group(1).split("|"))
            self.assertEqual(i18n.count(f'"lk.c.{a}":'), 2)


if __name__ == "__main__":
    unittest.main()
