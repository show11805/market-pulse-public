"""Trading sessions for weekly and biweekly TWSE reports."""
from datetime import date, timedelta
import json
from urllib.request import urlopen
from scripts.identified_http import identified_request

URL = "https://warrant-screener.show11805.workers.dev/api/market-days"


def calendar():
    with urlopen(identified_request(URL), timeout=12) as response:
        return json.load(response)


def expected(start, end, cal):
    closed = set(cal.get("extra", []))
    years = cal["years"]
    for year in range(start.year, end.year + 1):
        entries = years.get(str(year))
        if not isinstance(entries, list) or not entries:
            raise ValueError(f"Calendar unavailable for {year}")
        closed.update(entries)
    if any(date.fromisoformat(day).isoformat() != day for day in closed):
        raise ValueError("Invalid closure date")
    return [day for i in range((end-start).days+1)
            if (day := start+timedelta(days=i)).weekday() < 5 and str(day) not in closed]


def plan(start, end, cal):
    days = expected(start, end, cal)
    if not days:
        return None, []
    for offset in range(1, 46):
        prev = start - timedelta(days=offset)
        if expected(prev, prev, cal):
            return prev, days
    raise ValueError("No prior session in calendar")


def verify(actual, prior, days):
    want = [prior, *days]
    if sorted(actual) != want:
        raise ValueError(f"Trading session mismatch: missing={sorted(set(want)-set(actual))}, unexpected={sorted(set(actual)-set(want))}")


def closure_type(cal, day):
    key = day.isoformat()
    if key in cal["years"][str(day.year)]:
        return "例行休市"
    return (cal.get("causes") or {}).get(key) or "臨時休市"


def closed_day(day, cal):
    key = day.isoformat()
    return (day.weekday() >= 5 or key in (cal.get("extra") or [])
            or key in (cal.get("years") or {}).get(str(day.year), []))


def latest_session(day, cal):
    for _ in range(46):
        if expected(day,day,cal):
            return day
        day -= timedelta(days=1)
    raise ValueError("No confirmed session")
