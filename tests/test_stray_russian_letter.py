"""Описка в прізвищі не робить українську книжку російською (2026-12-01).

Реальний пропуск: «Стрімка могила Роберт Гэлбрейт», 900 грн, оголошення
українське від першого до останнього слова, видання українське, назва
книжки українська — і одне «э» в транслітерації прізвища викинуло його з
усіх одинадцяти ґалбрейтівських пошуків. Мовчки: `--explain` показав
«російськомовний заголовок» по кожному watch'у.

Поправка вузька навмисне: вона діє ЛИШЕ коли книжку впізнано за каталогом
(а каталог український), і лише доки чужих літер не більше двох. Російські
слова скасовують її повністю. Тести стережуть обидві межі — і те, що
пропуск полагоджено, і те, що фільтр не став дірявим.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import rules  # noqa: E402

WATCH = {"max_price": 2000, "notify_max_price": 2000, "drop_russian": True}
ENTRY = {"name": "Ґалбрейт: Стрімка могила"}


def _decide(title, entry=ENTRY, description=None):
    return rules.decide(title=title, price=900.0, watch=WATCH, entry=entry,
                        description=description, include=["стрімка могил"],
                        watch_name="Ґалбрейт: Стрімка могила", catalog=[])


def test_той_самий_пропуск_більше_не_повторюється():
    d = _decide("Стрімка могила Роберт Гэлбрейт")
    assert d.action == "notify", d.reason


def test_описка_в_описі_теж_не_страшна():
    d = _decide("Стрімка могила", description="Книга Стрімка могила. "
                "Книга 7 Роберт Гэлбрейт Стан чудовий Олх доставка")
    assert d.action == "notify", d.reason


def test_книжку_не_впізнано_фільтр_як_був():
    """Без каталогу перевіряти нічим — лишаємось агресивними."""
    d = _decide("Стрімка могила Роберт Гэлбрейт", entry=None)
    assert d.action == "skip" and "російськомовний" in d.reason


def test_російські_слова_скасовують_поправку():
    """«состояние» — це вже текст, а не описка в прізвищі."""
    d = _decide("Стрімка могила Гэлбрейт", description="Книга в отличном состоянии")
    assert d.action == "skip" and "російськомовний опис" in d.reason


def test_справжній_російський_заголовок_далі_відкидається():
    """Чужих літер тут більше за межу — і це вже не описка."""
    d = _decide("Роберт Гэлбрейт Смертельная белизна. Твёрдый переплёт")
    assert d.action == "skip" and "російськомовний" in d.reason


def test_рахунок_літер_і_словник_рознесені():
    assert rules.russian_letters("Гэлбрейт") == 1
    assert rules.russian_by_vocabulary("Гэлбрейт") is False
    assert rules.russian_by_vocabulary("книга в отличном состоянии") is True
    assert rules.is_russian_text("Гэлбрейт") is True
