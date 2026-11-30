"""Нижня межа знахідки: `notify_min_price` (2026-11-30).

Привід — Гаррі Поттер: звичайні видання не потрібні зовсім, потрібні
комплекти та ілюстровані, а ті не бувають дешевші за 550. Доти вибір був
між «слати все до 1600» і `notify_min_price_high`, який шле ДОРОГЕ окремим
типом повідомлення і працює АБО-зв'язкою, а не вилкою.

Головне, що тут легко зламати тихо: дешеве має й далі потрапляти В БАЗУ.
Якщо воно почне відкидатись, зникне половина ринку зі статистики — і
помітити це можна буде хіба через місяць по кривих медіанах.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import rules  # noqa: E402

WATCH = {"max_price": 2000, "notify_max_price": 1600, "notify_min_price": 550,
         "include_keywords": ["поттер"]}


def _decide(price):
    return rules.decide(title="Гаррі Поттер комплект", price=price, watch=WATCH,
                        entry=None, description=None,
                        include=WATCH["include_keywords"], watch_name="Поттер",
                        catalog=[])


def test_у_вилці_шлемо():
    d = _decide(900.0)
    assert d.action == "notify"
    assert d.notify is True


def test_дешевше_нижньої_межі_мовчки_в_базу():
    """🔑 Саме так: не «відкинуто», а «store». Статистика має лишитись повною."""
    d = _decide(300.0)
    assert d.action == "store", d.reason
    assert d.analytics is True, "дешеве далі годує медіану"


def test_на_самій_межі_шлемо():
    assert _decide(550.0).action == "notify"


def test_дорожче_верхньої_межі_як_і_було():
    d = _decide(1800.0)
    assert d.action == "store"


def test_без_нижньої_межі_поведінка_стара():
    """Шлях відступу: прибрав ключ — і все як до правки."""
    w = dict(WATCH)
    del w["notify_min_price"]
    d = rules.decide(title="Гаррі Поттер", price=300.0, watch=w, entry=None,
                     description=None, include=w["include_keywords"],
                     watch_name="Поттер", catalog=[])
    assert d.action == "notify"
