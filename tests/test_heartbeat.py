"""Пульс за розкладом: `heartbeat_at` (2026-11-30).

Раніше пульс задавався лише через `heartbeat_hours` — «не частіше ніж раз на
N годин». Це не розклад: час доби плаває, бо залежить від того, коли пульс
пішов попереднього разу. `heartbeat_at: "12:00"` дає передбачуване «раз на
добу опівдні».

Ламається воно тихо у двох місцях, і на кожне тут тест: пульс, який іде
двічі за добу, і пульс, який не йде зовсім, бо мітку з UTC порівняли з
місцевим часом.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import main as app  # noqa: E402

# Листопад, Київ = UTC+2. Отже 12:00 за Києвом — це 10:00 UTC.
NOON_UTC = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)


def _at(monkeypatch, moment):
    """Підміняє «зараз» усередині main."""
    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz) if tz else moment
    monkeypatch.setattr(app, "datetime", FakeDatetime)


def test_до_призначеного_часу_мовчить(monkeypatch):
    _at(monkeypatch, NOON_UTC - timedelta(hours=1))
    assert app.heartbeat_due({"heartbeat_at": "12:00"}, {}) is False


def test_після_призначеного_часу_іде(monkeypatch):
    _at(monkeypatch, NOON_UTC + timedelta(minutes=30))
    assert app.heartbeat_due({"heartbeat_at": "12:00"}, {}) is True


def test_двічі_за_добу_не_йде(monkeypatch):
    """🔑 Прогін крутиться щохвилини — без цієї перевірки пульс був би щоразу."""
    ws = {"heartbeat_last": (NOON_UTC + timedelta(minutes=5)).isoformat()}
    _at(monkeypatch, NOON_UTC + timedelta(hours=3))
    assert app.heartbeat_due({"heartbeat_at": "12:00"}, ws) is False


def test_наступної_доби_іде_знову(monkeypatch):
    ws = {"heartbeat_last": (NOON_UTC + timedelta(minutes=5)).isoformat()}
    _at(monkeypatch, NOON_UTC + timedelta(days=1, minutes=1))
    assert app.heartbeat_due({"heartbeat_at": "12:00"}, ws) is True


def test_вчорашній_пульс_не_заважає_сьогоднішньому(monkeypatch):
    """Мітка в UTC, ціль — у місцевому. Порівняння має бути в одному часі."""
    ws = {"heartbeat_last": (NOON_UTC - timedelta(days=1)).isoformat()}
    _at(monkeypatch, NOON_UTC + timedelta(minutes=1))
    assert app.heartbeat_due({"heartbeat_at": "12:00"}, ws) is True


def test_години_працюють_як_раніше(monkeypatch):
    """Шлях відступу: без `heartbeat_at` поведінка стара, без змін."""
    _at(monkeypatch, NOON_UTC)
    assert app.heartbeat_due({"heartbeat_hours": 8}, {}) is True
    assert app.heartbeat_due({}, {}) is False
    assert app.heartbeat_due({"heartbeat_hours": False}, {}) is False


def test_сміття_в_значенні_не_валить_прогін(monkeypatch):
    _at(monkeypatch, NOON_UTC + timedelta(hours=1))
    assert app.heartbeat_due({"heartbeat_at": "опівдні"}, {}) is False
