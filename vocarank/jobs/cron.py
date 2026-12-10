"""Minimal 5-field cron expressions ("minute hour day-of-month month day-of-week").

Supports what the schedule needs: *, numbers, lists (1,2), ranges (0-7) and steps (*/15, 0-30/5).
Day of week: 0 or 7 = Sunday. Times are local time (the worker runs with TZ=Asia/Taipei).
"""
from datetime import datetime

_FIELDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _parse_field(text: str, lo: int, hi: int) -> frozenset:
    values = set()
    for part in text.split(','):
        step = 1
        if '/' in part:
            part, step_text = part.split('/', 1)
            step = int(step_text)
        if part == '*':
            start, end = lo, hi
        elif '-' in part:
            start, end = (int(x) for x in part.split('-', 1))
        else:
            start = end = int(part)
        if not (lo <= start <= hi and lo <= end <= hi and start <= end and step > 0):
            raise ValueError(f"cron field {text!r} out of range {lo}-{hi}")
        values.update(range(start, end + 1, step))
    return frozenset(values)


class CronSchedule:
    def __init__(self, expr: str):
        parts = expr.split()
        if len(parts) != 5:
            raise ValueError(f"cron expression needs 5 fields: {expr!r}")
        self.expr = expr
        self.minute, self.hour, self.dom, self.month, dow = (
            _parse_field(p, lo, hi) for p, (lo, hi) in zip(parts, _FIELDS))
        self.dow = frozenset(0 if d == 7 else d for d in dow)
        self._dom_any, self._dow_any = parts[2] == '*', parts[4] == '*'

    def matches(self, t: datetime) -> bool:
        if t.minute not in self.minute or t.hour not in self.hour or t.month not in self.month:
            return False
        dom_ok = t.day in self.dom
        dow_ok = (t.isoweekday() % 7) in self.dow
        if self._dom_any or self._dow_any:      # standard cron: if one is restricted, use that one
            return dom_ok and dow_ok
        return dom_ok or dow_ok                  # both restricted: either matches

    def __repr__(self):
        return f"CronSchedule({self.expr!r})"
