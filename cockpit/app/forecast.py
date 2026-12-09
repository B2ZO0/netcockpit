"""When will a disk be full? A date you can trust, or no date at all.

How disks really fill up, as an admin sees them day to day:
  - steady growth (a database, a file share, logs kept forever): a little fuller every day;
  - a daily cycle (a nightly backup written then the old one deleted, temp files, an export):
    big moves within the day, but the fullest moment of each day stays where it was;
  - a one-off jump (an ISO copied, a VM restored): one step up, then flat;
  - a weekly or monthly cleanup (log rotation, a purge job): fuller for days, then back down;
  - a runaway (a log stuck in a loop, a dump that never ends): fast, and still going.

A straight line through the raw curve gets most of these wrong: it cries wolf every night
during the backup, and the day after someone copies a big file. So NetCockpit looks at the
fullest moment of each day over the last 14 days and only gives a date when:
  1. it has at least 3 days of history;
  2. at least 2 days out of 3 end fuller than the day before (steady, not a one-off jump);
  3. the growth adds up over the whole window and stands well above how much the disk
     usually moves from one day to the next;
  4. the last 3 days still grow, not 3 times slower than the long trend;
  5. the date is within 30 days.
It gives a range, between the pace of the long trend and the pace of the last 3 days,
so the admin sees how sure it is. When the disk only started growing lately, the last
3 days alone count if each of them ended fuller, far beyond how it moved before.

A disk emptied now and then (log rotation, a purge, backups kept N days) is a cycle:
with a whole cycle in sight, this one is compared day for day with the previous one, and
it gets a date (one cycle wide) only if it is clearly fuller; with only the end of the
previous cycle in sight, only if it is past its peak and full before the next cleanup
could come.

Runaway: fuller than at any moment of the previous days, still climbing over the last
hours by far more than it usually moves, not at the same hours as the days before (a
nightly job), and full within 48 h at that pace. It is shown at once, in hours.

Checked on simulated disks (tests/test_forecast.py, and 600 of each kind by hand): no date
for flat disks, nightly backups, weekly rotations or one-off copies; the right range for
steady growth.
"""
import logging
import math
import threading
import time
from statistics import median

DAY = 86400
HOUR = 3600
HORIZON_DAYS = 30
MIN_HISTORY_DAYS = 3
WINDOW_DAYS = 14
RUNAWAY_HOURS = 48

log = logging.getLogger("forecast")


def theil_sen(pts):
    """Slope that one odd point cannot pull: the median of the slopes between every pair of points."""
    s = [(y2 - y1) / (x2 - x1) for i, (x1, y1) in enumerate(pts) for (x2, y2) in pts[i + 1:] if x2 != x1]
    return median(s) if s else None


def daily_worst(points, end=None):
    """Fullest moment of each day (lowest free space), oldest first: [(t, free), ...].
    Day 0 is the last 24 h before `end`; a day needs at least 6 samples."""
    if not points:
        return []
    end = end or points[-1][0]
    days = {}
    for t, v in points:
        k = int((end - t) // DAY) if t <= end else 0
        days.setdefault(k, []).append((t, v))
    out = []
    for k in sorted(days, reverse=True):
        d = days[k]
        if len(d) >= 6:
            out.append(min(d, key=lambda p: (p[1], -p[0])))
    return out


def spread(xs):
    """How much a series jumps around, robust to a few odd values (1.48 x median absolute deviation: one standard deviation)."""
    xs = list(xs)
    if len(xs) < 2:
        return 0.0
    m = median(xs)
    return 1.4826 * median(abs(x - m) for x in xs)


def _runaway(points, size):
    """Still climbing fast, past anything seen before: (hours left, bytes per hour) at the pace of the last 6 hours, or None."""
    end = points[-1][0]
    recent = [p for p in points if p[0] > end - 6 * HOUR - 1]
    older = [p for p in points if p[0] <= end - DAY]
    if len(recent) < 5 or len(older) < 25:
        return None
    free = recent[-1][1]
    jitter = spread(b[1] - a[1] for a, b in zip(older, older[1:]))      # how much it moves in an hour, normally
    climb = recent[0][1] - free
    if climb < max(0.03 * size, 10 * jitter):          # not much more than its usual ups and downs
        return None
    if free >= min(v for _, v in older) - 0.01 * size:  # not fuller than the previous days' fullest moment
        return None
    last = recent[-5:]
    if sum(1 for a, b in zip(last, last[1:]) if b[1] < a[1]) < 4 or not last[-1][1] < last[-2][1]:
        return None                                    # stopped: a copy that ended, not a runaway
    s = theil_sen(recent)
    if s is None or s >= 0:
        return None
    # a job that runs every night climbs at the same hours the days before: not a runaway
    for back in (DAY, 2 * DAY):
        then = [v for t, v in points if end - back - 6 * HOUR - 1 < t <= end - back]
        if len(then) >= 4 and then[0] - min(then) >= 0.5 * climb:
            return None
    hours = free / -s / HOUR
    return (hours, -s * HOUR) if hours <= RUNAWAY_HOURS else None


def _days(worst, size):
    """The daily analysis (fullest moment of each day): (fast, slow, basis, days of growth) in bytes per second, or None."""
    eps = size * 0.0002                                # below this, a day is "flat"
    steps = [b[1] - a[1] for a, b in zip(worst, worst[1:])]
    noise = spread(steps)                              # how much a day differs from the day before, normally
    basis = "trend"
    cleanups = [i for i, d in enumerate(steps) if d > max(0.01 * size, 4 * noise)]   # freed far more than it ever moves
    if cleanups:                                       # emptied now and then: a cycle
        return _cycle(worst, steps, cleanups, size, noise, eps)
    filling = sum(1 for d in steps if d < -eps)
    s = theil_sen(worst)
    speed = -s if s is not None else 0                 # bytes per second, > 0 when filling
    span = worst[-1][0] - worst[0][0]
    tail = worst[-4:]
    r = theil_sen(tail[-3:])
    rspeed = -r if r is not None else 0

    steady = (speed > 0 and filling >= math.ceil(len(steps) * 2 / 3)
              and worst[0][1] - worst[-1][1] >= 0.7 * speed * span       # adds up: no cleanup undid it
              and speed * span >= 4 * noise)                            # well above the day-to-day ups and downs
    if steady and rspeed > speed / 3:
        if rspeed >= 3 * speed and (rspeed - speed) * DAY >= 2 * noise:  # clearly speeding up
            return _recent(tail)
        net = (worst[0][1] - worst[-1][1]) / span     # what really added up, small cleanups included
        return max(speed, rspeed), min(speed, rspeed, net), basis, round(span / DAY) + 1
    # only started growing lately: each of the last 3 days ended fuller, well beyond how it moved before
    before = worst[:-4]
    calm = spread(b[1] - a[1] for a, b in zip(before, before[1:])) if len(before) >= 4 else None
    tsteps = [b[1] - a[1] for a, b in zip(tail, tail[1:])]
    if (calm is not None and len(tsteps) == 3 and rspeed > 0
            and all(d < -max(eps, calm) for d in tsteps)
            and tail[0][1] - tail[-1][1] >= 4 * calm
            and tail[-1][1] < min(v for _, v in before) - max(eps, calm)):
        return _recent(tail)
    return None


def _cycle(worst, steps, cleanups, size, noise, eps):
    """A disk emptied now and then (log rotation, a purge, backups kept N days).
    It is full only if this cycle goes further than the previous one: compared day for day
    since each cleanup when a whole cycle is in sight, else only once beyond the previous peak.
    -> (fast, slow, "cycle", days) like _days, or None."""
    i = cleanups[-1]
    seg, ssteps = worst[i + 1:], steps[i + 1:]          # this cycle, since its cleanup
    if len(seg) < 3:
        return None
    pace = theil_sen(seg)
    pace = -pace if pace is not None else 0
    if pace <= 0 or sum(1 for d in ssteps if d < -eps) < math.ceil(len(ssteps) * 2 / 3):
        return None
    free, now, start = seg[-1][1], seg[-1][0], seg[0][0]
    days = round((now - worst[0][0]) / DAY) + 1
    if len(cleanups) < 2:                               # one cleanup in sight: the cycle lasts at least as long as the last one
        peak = min(v for _, v in worst[:i + 1])
        if free >= peak - max(eps, 2 * noise, 0.005 * size, median(-d for d in ssteps)):
            return None                                 # not clearly beyond it: a cycle like the last one
        if free / pace > (start - worst[0][0]) - (now - start) - DAY:
            return None                                 # the next cleanup may well come first
        return pace, pace, "cycle", days
    prev = worst[cleanups[-2] + 1:i + 1]                # the whole previous cycle
    period = start - prev[0][0]
    ahead = [p[1] - c[1] for p, c in zip(prev, seg)]    # how much fuller, day for day since the cleanup
    grows = median(ahead)
    if grows <= max(0.005 * size, 3 * spread(ahead), 2 * noise):
        return None                                     # same as last time: a cycle, not a trend
    end_free = min(v for _, v in prev) - grows          # how full this cycle will end
    left = max(period - (now - start), 0)               # until the next cleanup, roughly
    if end_free <= 0:                                   # full before the next cleanup
        return pace, min(pace, free / max(left, HOUR)), "cycle", days
    j = math.ceil(end_free / grows)                     # cycles to go before one ends full
    lo, hi = left + (j - 1) * period, left + j * period
    return free / max(lo, HOUR), free / hi, "cycle", days


def _recent(tail):
    """Pace of the last days only: a range from the last day alone to the last 3 days."""
    paces = [-x for x in (theil_sen(tail[-2:]), theil_sen(tail[-3:]), theil_sen(tail)) if x is not None and x < 0]
    return (max(paces), min(paces), "recent", len(tail) - 1) if paces else None


def disk(points, size, now=None):
    """points: [(t, free_bytes)] hourly, oldest first; size: bytes.
    -> None (no date worth giving) or a dict:
       lo, hi: days left (fastest pace, slowest pace); per_day: bytes per day;
       basis: "trend" (steady growth), "recent" (the last 3 days), "cycle" (beyond the previous cycle)
              or "runaway" (the last hours, per_hour set);
       days: days of growth behind the date; free, pct: now; spark: fullest % of each day (oldest first)."""
    pts = [p for p in sorted((float(t), float(v)) for t, v in points if v is not None) if not math.isnan(p[1])]
    if not pts or not size or size <= 0:
        return None
    if pts[-1][0] - pts[0][0] < MIN_HISTORY_DAYS * DAY - HOUR:
        return None
    worst = daily_worst(pts)
    free_now = pts[-1][1]
    base = {"free": free_now, "pct": round((1 - free_now / size) * 100, 1),
            "spark": [round((1 - v / size) * 100, 1) for _, v in worst]}

    out = None
    d = _days(worst, size) if len(worst) >= MIN_HISTORY_DAYS else None
    if d:
        fast, slow, basis, days = d
        free = worst[-1][1]                            # today's fullest moment: full when that reaches 0
        lo, hi = free / fast / DAY, free / slow / DAY
        if lo <= HORIZON_DAYS:
            out = dict(base, lo=lo, hi=min(hi, HORIZON_DAYS * 2), basis=basis, per_day=(slow + fast) / 2 * DAY, days=days)
    run = _runaway(pts, size)
    if run and (not out or run[0] / 24 < out["lo"] / 2):
        hours, per_hour = run
        out = dict(base, lo=hours / 24, hi=hours / 24, basis="runaway", per_day=per_hour * 24, per_hour=per_hour, days=0)
    return out


class Forecasts:
    """Disk forecasts for every agent, refreshed in the background (every 10 minutes): one 14-day query, hourly points."""
    TTL = 600

    def __init__(self, src, lin, win):
        self.src, self.lin, self.win = src, lin, win
        self.data, self.t, self.busy = [], 0, False
        self.lock = threading.Lock()

    def query(self):
        now = time.time()
        free = self.src.prom_range(f"node_filesystem_avail_bytes{{{self.lin}}} or windows_logical_disk_free_bytes{{{self.win}}}",
                                   start=now - WINDOW_DAYS * DAY, end=now, step=HOUR)
        sizes = {}
        for r in self.src.prom(f"node_filesystem_size_bytes{{{self.lin}}} or windows_logical_disk_size_bytes{{{self.win}}}") or []:
            try:
                sizes[_key(r["metric"])] = float(r["value"][1])
            except (TypeError, ValueError, KeyError, IndexError):
                pass
        out = []
        for s in free:
            k = _key(s["labels"])
            f = disk(s["points"], sizes.get(k), now)
            if f:
                out.append(dict(f, instance=k[0], volume=k[1]))
        out.sort(key=lambda x: x["lo"])
        return out

    def refresh(self):
        try:
            data = self.query()
            with self.lock:
                self.data, self.t = data, time.time()
        except Exception as e:                          # never break the overview for a forecast
            log.debug("forecast: %s", e)
        finally:
            self.busy = False

    def get(self, wait=False):
        with self.lock:
            stale = time.time() - self.t > self.TTL
            start = stale and not self.busy
            if start:
                self.busy = True
        if start:
            if wait:
                self.refresh()
            else:
                threading.Thread(target=self.refresh, daemon=True, name="forecast").start()
        return self.data


def _key(m):
    return m.get("instance"), m.get("volume") or m.get("mountpoint") or ""
