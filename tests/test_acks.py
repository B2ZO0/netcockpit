"""« Je m'en occupe » : qui a pris quelle alerte, gardé sur disque, oublié une heure après la fin de l'alerte."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
import acks as A  # noqa: E402


class Acks(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "acks.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_take_shows_on_the_alert_and_survives_a_restart(self):
        a = A.Acks(self.path)
        self.assertTrue(a.take("fp1", "Léa", now=1000))
        out = a.annotate([{"id": "fp1"}, {"id": "fp2"}], now=1010)
        self.assertEqual(out[0]["ack"], {"by": "Léa", "at": 1000})
        self.assertNotIn("ack", out[1])
        self.assertEqual(A.Acks(self.path).annotate([{"id": "fp1"}], now=1020)[0]["ack"]["by"], "Léa")

    def test_name_is_cleaned_and_required(self):
        a = A.Acks(self.path)
        self.assertFalse(a.take("fp1", "   "))
        self.assertFalse(a.take("", "Léa"))
        a.take("fp1", "Léa\n\x1b[31m" + "x" * 80)
        by = a.annotate([{"id": "fp1"}])[0]["ack"]["by"]
        self.assertEqual(len(by), 30)
        self.assertNotIn("\n", by)
        self.assertNotIn("\x1b", by)

    def test_forgotten_an_hour_after_the_alert_ends_not_before(self):
        a = A.Acks(self.path)
        a.take("fp1", "Léa", now=1000)
        a.annotate([], now=1000 + 1800)          # source muette une demi-heure : on garde
        self.assertIn("ack", a.annotate([{"id": "fp1"}], now=1000 + 1900)[0])
        a.annotate([], now=2900 + 3700)          # finie depuis plus d'une heure : oubliée
        self.assertNotIn("ack", a.annotate([{"id": "fp1"}], now=2900 + 3710)[0])

    def test_release_and_bounded_size(self):
        a = A.Acks(self.path)
        a.take("fp1", "Léa")
        self.assertTrue(a.release("fp1"))
        self.assertFalse(a.release("fp1"))
        for i in range(A.MAX + 20):
            a.take(f"id{i}", "Léa", now=1000 + i)
        self.assertEqual(len(json.loads(self.path.read_text(encoding="utf-8"))), A.MAX)

    def test_a_damaged_file_is_ignored(self):
        self.path.write_text('{"fp1": {"by": 3}, "fp2": "x", "fp3": {"by": "Léa", "at": 5}}', encoding="utf-8")
        a = A.Acks(self.path)
        self.assertEqual(list(a.data), ["fp3"])
        self.path.write_text("not json", encoding="utf-8")
        self.assertEqual(A.Acks(self.path).data, {})


if __name__ == "__main__":
    unittest.main()


class Mutes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "mutes.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_hidden_for_a_while_then_back(self):
        m = A.Mutes(self.path)
        self.assertTrue(m.mute("fp1", "Léa", 3600, "warning", now=1000))
        shown, hidden = m.split([{"id": "fp1", "severity": "warning"}, {"id": "fp2", "severity": "info"}], now=1100)
        self.assertEqual([a["id"] for a in shown], ["fp2"])
        self.assertEqual(hidden[0]["muted"], {"by": "Léa", "at": 1000, "until": 4600})
        self.assertEqual(len(A.Mutes(self.path).split([{"id": "fp1", "severity": "warning"}], now=1200)[1]), 1)   # gardé sur disque
        shown, hidden = m.split([{"id": "fp1", "severity": "warning"}], now=4601)
        self.assertEqual((len(shown), len(hidden)), (1, 0))

    def test_forever_but_back_when_it_gets_worse(self):
        m = A.Mutes(self.path)
        m.mute("fp1", "Léa", None, "warning", now=1000)
        self.assertEqual(len(m.split([{"id": "fp1", "severity": "warning"}], now=10 ** 9)[1]), 1)
        shown, hidden = m.split([{"id": "fp1", "severity": "critical"}], now=2000)
        self.assertEqual((len(shown), len(hidden)), (1, 0))

    def test_bad_requests_and_unmute(self):
        m = A.Mutes(self.path)
        self.assertFalse(m.mute("fp1", "", 3600, "warning"))
        self.assertFalse(m.mute("fp1", "Léa", 10, "warning"))              # moins d'une minute
        self.assertFalse(m.mute("fp1", "Léa", 400 * 86400, "warning"))     # plus de 90 jours
        self.assertFalse(m.mute("fp1", "Léa", True, "warning"))
        self.assertTrue(m.mute("fp1", "Léa", 3600, "warning"))
        self.assertTrue(m.unmute("fp1"))
        self.assertFalse(m.unmute("fp1"))
