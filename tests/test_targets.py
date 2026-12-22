"""The scan and the hypervisor loop write the Prometheus targets at the same time: neither may fail."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
os.environ.setdefault("COCKPIT_SCAN", "0")
import main  # noqa: E402


class Targets(unittest.TestCase):
    def test_written_from_several_threads(self):
        errors = []

        def work():
            for _ in range(25):
                try:
                    main.write_targets()
                except Exception as e:  # noqa: BLE001
                    errors.append(repr(e))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(main.C, "TARGETS_DIR", Path(tmp)), mock.patch.object(main.log, "info"), \
                mock.patch.object(main, "current", return_value=(main.M.Model(main.CFG), {})):
            threads = [threading.Thread(target=work) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])
            self.assertTrue((Path(tmp) / "icmp.json").exists())


if __name__ == "__main__":
    unittest.main()
