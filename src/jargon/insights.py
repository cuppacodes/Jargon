"""Insights: how much you dictate. Off until turned on; only numbers are kept (words, dictations
and seconds per day), never the text. The page is plain HTML, opened in the browser."""

from __future__ import annotations

import html
import json
import logging
import threading
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from jargon import config as cfg
from jargon import editing

log = logging.getLogger(__name__)

TYPING_WPM = 40  # what "time saved" is measured against
CHART_DAYS = 30


def file() -> Path:
    return cfg.data_dir() / "insights.json"


def page_file() -> Path:
    return cfg.data_dir() / "insights.html"


@dataclass(frozen=True)
class Totals:
    words: int = 0
    dictations: int = 0
    seconds: float = 0.0

    def __add__(self, other: Totals) -> Totals:
        return Totals(
            self.words + other.words,
            self.dictations + other.dictations,
            self.seconds + other.seconds,
        )

    @property
    def per_minute(self) -> int:
        """Words per minute while recording (pauses included)."""
        return round(self.words / self.seconds * 60) if self.seconds else 0

    @property
    def saved_seconds(self) -> float:
        """Against typing at TYPING_WPM; never below nothing."""
        return max(0.0, self.words / TYPING_WPM * 60 - self.seconds)


class Insights:
    """Days and their totals, saved after each dictation."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or file()
        self._lock = threading.Lock()

    def days(self) -> dict[date, Totals]:
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
            return {date.fromisoformat(day): Totals(*row) for day, row in saved.items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError) as e:
            log.warning("Could not read %s: %s", self._path, e)
            return {}

    def add(self, words: int, seconds: float, day: date | None = None) -> None:
        with self._lock:
            days = self.days()
            day = day or date.today()
            days[day] = days.get(day, Totals()) + Totals(words, 1, seconds)
            rows = {
                d.isoformat(): [t.words, t.dictations, round(t.seconds, 1)] for d, t in days.items()
            }
            self._path.parent.mkdir(parents=True, exist_ok=True)
            part = self._path.with_suffix(".part")
            part.write_text(json.dumps(rows, sort_keys=True), encoding="utf-8")
            part.replace(self._path)

    def reset(self) -> None:
        with self._lock:
            for path in (self._path, page_file()):
                path.unlink(missing_ok=True)

    def show(self) -> None:
        """Write the page and open it in the browser."""
        path = page_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page(self.days()), encoding="utf-8")
        editing.show(path)


def summed(days: dict[date, Totals], since: date | None = None) -> Totals:
    return sum((t for d, t in days.items() if since is None or d >= since), Totals())


def duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min"


def page(days: dict[date, Totals], today: date | None = None) -> str:
    today = today or date.today()
    periods = (
        ("Today", summed(days, today)),
        ("Last 7 days", summed(days, today - timedelta(days=6))),
        ("All time", summed(days)),
    )
    columns = [today - timedelta(days=n) for n in range(CHART_DAYS - 1, -1, -1)]
    chart = [(day, days.get(day, Totals())) for day in columns]
    most = max((t.words for _, t in chart), default=0) or 1
    bars, rows = [], []
    for i, (day, t) in enumerate(chart):
        side = "start" if i < CHART_DAYS / 3 else "end" if i >= CHART_DAYS * 2 / 3 else ""
        name = f"{day:%a} {day.day} {day:%b}"
        tip = f"{name}: {t.words:,} words, {t.dictations} dictations"
        height = t.words / most * 100
        bars.append(
            f'<div class="col {side}" tabindex="0" aria-label="{tip}" data-tip="{tip}">'
            f'<div class="bar" style="height:{height:.1f}%"></div></div>'
        )
        if t.dictations:
            rows.append(
                f"<tr><td>{name}</td><td>{t.words:,}</td><td>{t.dictations}</td>"
                f"<td>{t.per_minute}</td></tr>"
            )
    tiles = "".join(
        f"""<section><h2>{name}</h2>
<p class="big">{t.words:,}<span> words</span></p>
<dl><dt>Dictations</dt><dd>{t.dictations:,}</dd>
<dt>Speaking</dt><dd>{duration(t.seconds)}</dd>
<dt>Words per minute</dt><dd>{t.per_minute or "–"}</dd>
<dt>Time saved</dt><dd>{duration(t.saved_seconds)}</dd></dl></section>"""
        for name, t in periods
    )
    first, last = columns[0], columns[-1]
    return PAGE.format(
        tiles=tiles,
        bars="".join(bars),
        most=f"{most:,}" if any(t.words for _, t in chart) else "0",
        first=html.escape(f"{first.day} {first:%b}"),
        last=html.escape(f"{last.day} {last:%b}"),
        rows="".join(rows) or '<tr><td colspan="4">No dictations yet.</td></tr>',
        typing=TYPING_WPM,
        days=CHART_DAYS,
    )


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Jargon insights</title>
<style>
:root {{ color-scheme: light; --surface: #ffffff; --text: #191919; --text-2: #666666;
  --grid: #e6e6e6; --series: #257de0; --card: #f6f6f6; }}
@media (prefers-color-scheme: dark) {{ :root {{ color-scheme: dark; --surface: #191919;
  --text: #efefef; --text-2: #9c9c9c; --grid: #333333; --series: #338ced; --card: #222222; }} }}
body {{ margin: 0; background: var(--surface); color: var(--text);
  font: 15px/1.45 system-ui, sans-serif; }}
main {{ max-width: 880px; margin: 0 auto; padding: 32px 20px 48px; }}
h1 {{ font-size: 22px; margin: 0 0 4px; }}
.note {{ color: var(--text-2); margin: 0 0 24px; }}
.tiles {{ display: grid; grid-template-columns: 1fr; gap: 12px; }}
@media (min-width: 840px) {{ .tiles {{ grid-template-columns: repeat(3, 1fr); }} }}
section {{ background: var(--card); border-radius: 10px; padding: 16px 18px; }}
h2 {{ font-size: 13px; font-weight: 600; color: var(--text-2); margin: 0; text-transform: uppercase;
  letter-spacing: .04em; }}
.big {{ font-size: 34px; font-weight: 650; margin: 4px 0 10px;
  font-variant-numeric: tabular-nums; }}
.big span {{ font-size: 15px; font-weight: 400; color: var(--text-2); }}
dl {{ display: grid; grid-template-columns: 1fr auto; gap: 3px 12px; margin: 0; }}
dt {{ color: var(--text-2); }} dt, dd {{ white-space: nowrap; }}
dd {{ margin: 0; text-align: right; font-variant-numeric: tabular-nums; }}
h3 {{ font-size: 16px; margin: 32px 0 10px; }}
.chart {{ position: relative; height: 180px; display: flex; align-items: flex-end; gap: 2px;
  border-bottom: 1px solid var(--grid); padding-left: 44px; }}
.chart::before {{ content: attr(data-most); position: absolute; left: 0; top: -8px;
  color: var(--text-2); font-size: 12px; }}
.chart::after {{ content: ""; position: absolute; left: 44px; right: 0; top: 0;
  border-top: 1px dashed var(--grid); }}
.col {{ flex: 1; height: 100%; display: flex; align-items: flex-end; justify-content: center;
  outline: none; position: relative; }}
.bar {{ width: 100%; max-width: 24px; background: var(--series); border-radius: 4px 4px 0 0; }}
.col:hover .bar, .col:focus .bar {{ filter: brightness(1.15); }}
.col:hover::after, .col:focus::after {{ content: attr(data-tip); position: absolute; bottom: 100%;
  left: 50%; transform: translateX(-50%); white-space: nowrap; background: var(--text);
  color: var(--surface); font-size: 12px; padding: 4px 8px; border-radius: 6px; margin-bottom: 6px;
  z-index: 1; }}
.start:hover::after, .start:focus::after {{ left: 0; transform: none; }}
.end:hover::after, .end:focus::after {{ left: auto; right: 0; transform: none; }}
.axis {{ display: flex; justify-content: space-between; color: var(--text-2); font-size: 12px;
  padding: 4px 0 0 44px; }}
details {{ margin-top: 20px; }} summary {{ cursor: pointer; color: var(--text-2); }}
table {{ border-collapse: collapse; margin-top: 8px; font-variant-numeric: tabular-nums; }}
th, td {{ text-align: right; padding: 3px 12px; }}
th:first-child, td:first-child {{ text-align: left; }}
th {{ color: var(--text-2); font-weight: 500; }}
</style>
<main>
<h1>Jargon insights</h1>
<p class="note">Counted on this computer from your dictations; no text is kept. Words per minute
counts the whole recording, pauses included. Time saved is against typing at {typing} words per
minute.</p>
<div class="tiles">{tiles}</div>
<h3>Words per day, last {days} days</h3>
<div class="chart" data-most="{most}" role="img" aria-label="Words per day">{bars}</div>
<div class="axis"><span>{first}</span><span>{last}</span></div>
<details><summary>Show as a table</summary>
<table><tr><th>Day</th><th>Words</th><th>Dictations</th><th>Words per minute</th></tr>{rows}</table>
</details>
</main>
</html>
"""
