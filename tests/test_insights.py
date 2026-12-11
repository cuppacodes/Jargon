"""Insights: numbers per day, never the text, and a page that shows them."""

from datetime import date

from jargon import editing
from jargon.insights import Insights, Totals, page

DAY = date(2026, 12, 11)


def test_counts_add_up_per_day_and_survive_a_restart(tmp_path):
    path = tmp_path / "insights.json"
    Insights(path).add(30, 12.0, DAY)
    Insights(path).add(10, 6.0, DAY)
    Insights(path).add(5, 3.0, date(2026, 12, 10))
    assert Insights(path).days()[DAY] == Totals(40, 2, 18.0)


def test_reset_deletes_everything(tmp_path):
    insights = Insights(tmp_path / "insights.json")
    insights.add(3, 1.0, DAY)
    insights.reset()
    assert insights.days() == {}


def test_a_damaged_file_counts_as_empty(tmp_path):
    path = tmp_path / "insights.json"
    path.write_text("not json")
    assert Insights(path).days() == {}


def test_words_per_minute_and_time_saved():
    t = Totals(words=120, dictations=3, seconds=60)
    assert t.per_minute == 120
    assert t.saved_seconds == 120  # three minutes to type at 40 wpm, one spent speaking
    assert Totals().per_minute == 0 and Totals(1, 1, 60).saved_seconds == 0


def test_the_page_shows_totals_a_bar_per_day_and_a_table():
    html = page({DAY: Totals(240, 4, 120), date(2026, 12, 5): Totals(60, 1, 30)}, today=DAY)
    assert "300<span> words" in html  # last 7 days and all time
    assert html.count("data-tip=") == 30
    assert "Fri 11 Dec: 240 words, 4 dictations" in html
    assert "<td>Sat 5 Dec</td><td>60</td><td>1</td><td>120</td>" in html


def test_show_writes_the_page_and_opens_it(monkeypatch):
    opened = []
    monkeypatch.setattr(editing, "show", opened.append)
    Insights().show()
    assert opened[0].name == "insights.html" and "Jargon insights" in opened[0].read_text()
