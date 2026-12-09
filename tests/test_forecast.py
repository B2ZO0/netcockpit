"""« Ça va arriver » : a date for a full disk only when it can be trusted.

Each test draws a disk the way it really behaves (hourly free space over 14 days) and checks
what NetCockpit says about it. The rule: better no date than a wrong one."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
import forecast as F  # noqa: E402

GB = 1e9
SIZE = 1000 * GB
H, D = 3600, 86400
END = 1_800_000_000 - (1_800_000_000 % D) + 15 * H     # a fixed "now": 15:00 UTC


def curve(used, days=14, end=END, size=SIZE):
    """used(h) -> % used at hour h (0 = start); returns hourly (t, free bytes)."""
    n = days * 24
    return [(end - (n - h) * H, size * (1 - used(h) / 100)) for h in range(n + 1)]


def steady(start, per_day, noise=0.0, seed=0):
    rnd = random.Random(seed)
    return lambda h: start + per_day * h / 24 + rnd.uniform(-noise, noise)


def nightly_backup(base, size_pct, grow_per_day=0.0, hour0=1, hours=3):
    """A backup written every night from hour0 for `hours`, then the old one deleted."""
    def used(h):
        day, hod = divmod(h + 15, 24)         # hour of day (the curve starts at 15:00)
        b = base + grow_per_day * h / 24
        if hour0 <= hod < hour0 + hours:
            return b + size_pct * (hod - hour0 + 1) / hours
        return b
    return used


class Steady(unittest.TestCase):
    def test_a_disk_that_fills_every_day_gets_a_range_that_holds(self):
        f = F.disk(curve(steady(60, 1.5, noise=0.3)), SIZE)
        true_days = (100 - (60 + 1.5 * 14)) / 1.5
        self.assertIsNotNone(f)
        self.assertEqual(f["basis"], "trend")
        self.assertLessEqual(f["lo"], true_days * 1.1)
        self.assertGreaterEqual(f["hi"], true_days * 0.9)
        self.assertLess(f["hi"] / f["lo"], 1.5)       # steady: a tight range
        self.assertGreaterEqual(f["days"], 14)
        self.assertAlmostEqual(f["per_day"] / GB, 15, delta=2)

    def test_the_date_holds_on_many_noisy_disks(self):
        """200 disks, each with its own noise: the true date falls in the range (±10 %) for at least 95 % of them."""
        ok = n = 0
        for seed in range(200):
            rnd = random.Random(seed)
            start, rate = rnd.uniform(40, 75), rnd.uniform(0.8, 3)
            used = steady(start, rate, noise=rate * 0.4, seed=seed)
            f = F.disk(curve(used), SIZE)
            true_days = (100 - (start + rate * 14)) / rate
            if true_days <= 0 or true_days > F.HORIZON_DAYS * 0.9:
                continue
            n += 1
            # the fullest moment of the day comes a little before the average line: half a day of slack
            ok += bool(f) and f["lo"] * 0.9 - 0.5 <= true_days <= f["hi"] * 1.1 + 0.5
        self.assertGreater(n, 50)
        self.assertGreaterEqual(ok / n, 0.95)

    def test_too_slow_to_matter_gives_no_date(self):
        self.assertIsNone(F.disk(curve(steady(50, 0.2)), SIZE))   # full in ~200 days

    def test_three_days_of_history_at_least(self):
        self.assertIsNone(F.disk(curve(steady(80, 3), days=2), SIZE))
        self.assertIsNotNone(F.disk(curve(steady(80, 3), days=3), SIZE))

    def test_a_disk_that_empties_gives_no_date(self):
        self.assertIsNone(F.disk(curve(steady(90, -1)), SIZE))

    def test_a_flat_noisy_disk_never_gets_a_date(self):
        """Up and down every day around 80 %: 300 of them, not one date."""
        wrong = 0
        for seed in range(300):
            rnd = random.Random(seed)
            daily = [rnd.uniform(-1.5, 1.5) for _ in range(16)]
            wrong += F.disk(curve(lambda h: 80 + daily[h // 24] + rnd.uniform(-0.3, 0.3)), SIZE) is not None
        self.assertEqual(wrong, 0)


class Cycles(unittest.TestCase):
    def test_a_nightly_backup_is_not_a_trend_at_any_hour(self):
        for hour in range(24):                        # including in the middle of the backup
            end = END - 15 * H + hour * H
            f = F.disk(curve(nightly_backup(80, 9), end=end), SIZE)
            self.assertIsNone(f, f"at {hour}:00: {f}")

    def test_a_nightly_backup_on_a_growing_disk_gives_days_not_hours(self):
        for hour in (1, 2, 3, 4, 12):
            end = END - 15 * H + hour * H
            f = F.disk(curve(nightly_backup(66, 8, grow_per_day=0.8), end=end), SIZE)
            self.assertIsNotNone(f, f"at {hour}:00")
            self.assertNotEqual(f["basis"], "runaway", f"at {hour}:00: {f}")
            self.assertGreater(f["lo"], 5)

    def test_weekly_rotation_is_a_cycle_not_a_trend(self):
        """Logs grow 2 % a day, rotated every 7 days back to 70 %: never full, whatever the day of the week."""
        for shift in range(7):
            used = lambda h, s=shift: 70 + 2 * (((h + s * 24) / 24) % 7)
            self.assertIsNone(F.disk(curve(used), SIZE), f"day {shift}")

    def test_a_cycle_that_goes_further_each_time_gets_a_date_one_cycle_wide(self):
        """Cleaned every week, but each week ends 4 % fuller: compared day for day with the previous week."""
        used = lambda h: 72 + 4 * ((h + 72) // 168) + 2 * (((h + 72) / 24) % 7)
        f = F.disk(curve(used), SIZE)
        self.assertIsNotNone(f)
        self.assertEqual(f["basis"], "cycle")
        truth = next(h for h in range(336, 336 + 90 * 24) if used(h) >= 100) / 24 - 14
        self.assertLessEqual(f["lo"], truth)
        self.assertGreaterEqual(f["hi"], truth)
        self.assertLessEqual(f["hi"] - f["lo"], 7.5)  # one cycle wide

    def test_one_cleanup_in_sight_is_not_enough_to_call_it(self):
        """Only the end of last week in sight: past its peak, but the next cleanup may come first."""
        used = lambda h: 62 + 4 * (h // 168) + 2 * ((h / 24) % 7)
        self.assertIsNone(F.disk(curve(used, days=11), SIZE))
        self.assertIsNone(F.disk(curve(used, days=14), SIZE))


class Jumps(unittest.TestCase):
    def test_a_big_copy_is_not_a_trend(self):
        """Flat at 60 %, someone copies 150 GB on day 10: no date, the day after or 3 days after."""
        for days in (11, 12, 14):
            used = lambda h: 60 + (15 if h >= 240 else 0) + 0.1 * ((h * 7) % 3)
            self.assertIsNone(F.disk(curve(used, days=days), SIZE), days)

    def test_a_copy_that_just_ended_is_not_a_runaway(self):
        used = lambda h: 70 + (min(h - 330, 4) * 4 if h >= 330 else 0)     # 4 h at 4 %/h, ended 2 h ago
        self.assertIsNone(F.disk(curve(used), SIZE))

    def test_a_runaway_log_shows_in_hours(self):
        """Flat for days, then a log that grows 1.5 % an hour for the last 5 hours, still going."""
        used = lambda h: 70 + max(0, h - 331) * 1.5
        f = F.disk(curve(used), SIZE)
        self.assertIsNotNone(f)
        self.assertEqual(f["basis"], "runaway")
        self.assertAlmostEqual(f["lo"] * 24, (100 - 77.5) / 1.5, delta=2)
        self.assertAlmostEqual(f["per_hour"] / GB, 15, delta=1)

    def test_a_disk_that_started_filling_lately(self):
        """Flat 10 days, then 3 % a day for 4 days: the last days count."""
        used = lambda h: 70 + max(0, h - 240) / 24 * 3
        f = F.disk(curve(used), SIZE)
        self.assertIsNotNone(f)
        self.assertEqual(f["basis"], "recent")
        self.assertAlmostEqual(f["lo"], (100 - 82) / 3, delta=1)

    def test_a_disk_that_stopped_filling_gets_no_date(self):
        """Filled for 10 days, flat for the last 4: the job that filled it is over."""
        used = lambda h: 60 + min(h, 240) / 24 * 2
        self.assertIsNone(F.disk(curve(used), SIZE))


class Data(unittest.TestCase):
    def test_gaps_and_nan_are_ignored(self):
        pts = [(t, v if i % 7 else float("nan")) for i, (t, v) in enumerate(curve(steady(60, 1.5)))]
        pts = [p for i, p in enumerate(pts) if not 100 < i < 130]   # agent off for a day
        self.assertIsNotNone(F.disk(pts, SIZE))

    def test_no_size_no_date(self):
        self.assertIsNone(F.disk(curve(steady(60, 1.5)), None))
        self.assertIsNone(F.disk([], SIZE))

    def test_sparkline_is_the_fullest_moment_of_each_day(self):
        f = F.disk(curve(steady(60, 1.5)), SIZE)
        self.assertEqual(len(f["spark"]), 14)
        self.assertTrue(all(b > a for a, b in zip(f["spark"], f["spark"][1:])))
        self.assertAlmostEqual(f["spark"][-1], 81, delta=0.5)


class Fetch(unittest.TestCase):
    def test_one_range_query_then_cached(self):
        calls = []

        class Src:
            def prom_range(self, q, start, end, step):
                calls.append(q)
                return [{"labels": {"instance": "SRV-FILES", "volume": "D:"},
                         "points": [[int(end - (336 - h) * H), str(SIZE * (1 - (60 + 1.5 * h / 24) / 100))] for h in range(337)]},
                        {"labels": {"instance": "SRV-APP", "volume": "C:"},
                         "points": [[int(end - (336 - h) * H), str(SIZE * 0.5)] for h in range(337)]}]

            def prom(self, q):
                return [{"metric": {"instance": i, "volume": v}, "value": [0, str(SIZE)]} for i, v in (("SRV-FILES", "D:"), ("SRV-APP", "C:"))]

        fc = F.Forecasts(Src(), "a", "b")
        out = fc.get(wait=True)
        self.assertEqual([(x["instance"], x["volume"]) for x in out], [("SRV-FILES", "D:")])
        fc.get(wait=True)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
