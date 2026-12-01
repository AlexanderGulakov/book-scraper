"""Що робити з оголошенням: викинути, зберегти мовчки, чи ще й написати в Telegram.

Навіщо окремий модуль. До 2026-09-22 рішення було одне: `max_price` вирішував
одночасно, чи слати повідомлення і чи взагалі пам'ятати оголошення. Через це
кожне послаблення порогу заради статистики оберталось спамом у Telegram, а
кожне звуження заради тиші вбивало вибірку, на якій тримається аналітика.

Тепер результатів три:

    skip    — не зберігати взагалі (сміття, чуже видання, не та книжка);
    store   — зберегти в базу для статистики, але промовчати;
    notify  — зберегти і написати.

І окремо від них — прапорець `analytics`: комплект варто показати очима, але
рахувати по ньому медіану немає сенсу, бо в кожному комплекті свій набір книг.

Порядок перевірок навмисний: спершу все, що взагалі не є потрібною книжкою
(інакше сміття потрапить у статистику й зсуне медіану), потім комплекти,
і лише наприкінці — ціна.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

import bundles

# Літери, яких в українській абетці немає. Найдешевша ознака російськомовного
# оголошення, але НЕ достатня: «Гарри Поттер и узник Азкабана» не містить
# жодної з них. Тому нижче є ще два рівні.
RUSSIAN_LETTERS = set("ыъэё")

# Скільки чужих літер ще можна списати на описку в ПРІЗВИЩІ, якщо книжку вже
# впізнано за українською назвою з каталогу. Привід — реальний пропуск
# 2026-12-01: «Стрімка могила Роберт Гэлбрейт» за 900 грн, оголошення
# українське від першого до останнього слова, українське видання, українська
# назва книжки — і одне «э» у транслітерації прізвища викинуло його з усіх
# одинадцяти ґалбрейтівських пошуків. Мовчки, бо так і має поводитись фільтр.
#
# Двійка, а не нуль: трапляється «Гэлбрейт Роберт» ще й у описі, тобто та
# сама описка двічі. Російський ТЕКСТ стільки чужих літер не вміщає майже
# ніколи — там їх десятки.
RUSSIAN_STRAY_MAX = 2

# Слова, які в українському тексті трапитись не можуть. «и» окремим словом —
# найсильніша з них: українською це «і» або «й», і саме вона ловить
# «Гарри Поттер И узник Азкабана», де жодної чужої літери немає.
RUSSIAN_WORDS = [
    "и", "или", "новая", "новый", "состояние", "страниц", "переплет",
    "издательство", "издание", "твердый", "мягкий", "отличном", "хорошем",
]

# Слова, які досить знайти підрядком (їх український відповідник пишеться
# інакше, тож хибного спрацювання бути не може).
RUSSIAN_SUBSTRINGS = ["издательств", "переплет", "состояние", "страниц",
                      # Пряма вказівка на мову видання. Доти її ловила сама
                      # лише «ы» в «языке» — тобто рахунок літер. Відколи
                      # пара чужих літер списується на описку в прізвищі
                      # (`RUSSIAN_STRAY_MAX`), цього замало: «книга на
                      # русском языке» мусить відкидатись за словами, а не
                      # за однією літерою.
                      "русск", "русском", "русская", "русские", "на русском"]

# Прямі вказівки на англомовне видання. Українське оголошення пише саме так:
# «англійською», «англомовне видання», «на англійській». Форми «англійської»
# тут свідомо НЕМАЄ: «переклад з англійської» стоїть у половині описів
# українських видань, і корінь «англ» відрізав би їх усі.
ENGLISH_MARKERS = [
    "англійською", "англомовн", "на англійській", "англійською мовою",
    "in english", "english edition", "англ. мов", "(англ)", "(eng)",
]

# Мова видання, названа прямо в оголошенні. Українське оголошення пише саме
# так: «польською», «в'єтнамською», «німецькою». Список явний, а не регулярка
# на «-ською»: під неї підпадають «міською», «київською» й інші прикметники,
# і ціна помилки тут — мовчки викинута потрібна книжка.
FOREIGN_LANGUAGE_MARKERS = [
    "польською", "польскою", "російською", "білоруською", "німецькою",
    "французькою", "іспанською", "італійською", "португальською",
    "нідерландською", "голландською", "шведською", "норвезькою", "данською",
    "фінською", "чеською", "словацькою", "словенською", "хорватською",
    "сербською", "болгарською", "румунською", "угорською", "грецькою",
    "турецькою", "литовською", "латиською", "латвійською", "естонською",
    "грузинською", "вірменською", "казахською", "узбецькою", "азербайджанською",
    "китайською", "японською", "корейською", "арабською", "івритом",
    "в'єтнамською", "в'єтнамскою", "в'єтнамській", "тайською", "гінді",
    "мовою оригіналу",
]

# Видавництва, які видають російською. Звіряються ЦІЛИМ СЛОВОМ, а не підрядком.
#
# Чому це важливо. Спершу тут лежало голе «аст» (видавництво АСТ) і бралось
# підрядком — а «аст» сидить усередині «п'яТА ЧАСТина», «ластівка», «майстер».
# Через це тихо загинуло оголошення «Гаррі Поттер і Орден Фенікса» за 220 грн:
# в описі стояло «п'ята частина пригод». Три літери підрядком — це не фільтр,
# це рулетка.
RUSSIAN_PUBLISHERS = ["росмен", "росмэн", "rosman", "махаон", "эксмо", "аст"]


@dataclass(frozen=True)
class Decision:
    action: str            # "skip" | "store" | "notify"
    analytics: bool = True  # чи брати оголошення в статистику цін
    reason: str = ""        # людською мовою, для логів
    tag: str | None = None  # "high" — сповіщення про дорогий лот («цінність»)

    @property
    def store(self) -> bool:
        return self.action in ("store", "notify")

    @property
    def notify(self) -> bool:
        return self.action == "notify"


def _opt(entry: dict[str, Any] | None, watch: dict[str, Any], key: str,
         book_key: str | None = None, default: Any = None) -> Any:
    """Значення з каталогу books: (якщо є), інакше з watch'а, інакше default."""
    if entry is not None:
        v = entry.get(book_key or key)
        if v is not None:
            return v
    v = watch.get(key)
    return default if v is None else v


def norm_apostrophes(text: str) -> str:
    """Апострофи на OLX пишуть чотирма різними символами. Без зведення до
    одного «в'єтнамською» і «вʼєтнамською» — два різні рядки."""
    out = text or ""
    for ch in "\u2019\u02bc\u0060\u00b4\u02b9":
        out = out.replace(ch, "'")
    return out


def foreign_language(text: str, markers: Iterable[str] = ()) -> str | None:
    """Назва чужої мови в тексті, якщо вона там є.

    Українську сюди не додаємо ніколи: «українською» — це якраз те, що треба.
    """
    t = norm_apostrophes(text or "").casefold()
    for m in (markers or FOREIGN_LANGUAGE_MARKERS):
        if m and norm_apostrophes(m).casefold() in t:
            return m
    return None


def has_russian_letters(text: str) -> bool:
    return any(ch in RUSSIAN_LETTERS for ch in (text or "").casefold())


def mentions_publisher(text: str, publishers: Iterable[str]) -> str | None:
    """Назва видавництва в тексті — цілим словом. Повертає знайдене або None.

    Багатослівні назви («видавництво аст») звіряються підрядком: там зайвих
    збігів не буває. Односкладові — тільки як окреме слово.
    """
    t = (text or "").casefold()
    tokens = {tok for tok in re.split(r"[^\w']+", t) if tok}
    for pub in publishers or ():
        if not pub:
            continue
        p = pub.casefold()
        if " " in p or len(p) > 6:
            if p in t:
                return pub
        elif p in tokens:
            return pub
    return None


def is_russian_text(text: str, *, words: Iterable[str] = (),
                    substrings: Iterable[str] = ()) -> bool:
    """Три незалежні ознаки російського тексту, бо кожна окремо дірява.

    1. Чужі літери (ы ъ э ё) — точно, але їх може не бути зовсім.
    2. Ціле слово зі списку — ловить «Гарри Поттер И узник Азкабана».
    3. Підрядок («издательств») — ловить форми, які не збігаються зі словником.

    Свідомо агресивніше за фільтр заголовка: тут хибне спрацювання коштує
    одного пропущеного оголошення, а пропуск — засміченої статистики.
    """
    return (russian_letters(text) > 0
            or russian_by_vocabulary(text, words=words, substrings=substrings))


def russian_letters(text: str) -> int:
    """Скільки в тексті літер, яких в українській абетці немає взагалі."""
    return sum(1 for ch in (text or "").casefold() if ch in RUSSIAN_LETTERS)


def russian_by_vocabulary(text: str, *, words: Iterable[str] = (),
                          substrings: Iterable[str] = ()) -> bool:
    """Те саме, але БЕЗ рахунку літер — лише слова й підрядки.

    Окремо від `is_russian_text`, щоб можна було відрізнити «тут російські
    слова» від «тут одна чужа літера»: ціна помилки в цих двох випадках
    зовсім різна (див. `RUSSIAN_STRAY_MAX`).
    """
    t = (text or "").casefold()
    for w in (substrings or RUSSIAN_SUBSTRINGS):
        if w and w in t:
            return True
    tokens = {tok for tok in re.split(r"[^\w']+", t) if tok}
    return bool(tokens & {w.casefold() for w in (words or RUSSIAN_WORDS) if w})


def letter_mix(text: str) -> tuple[int, float]:
    """(скільки літер, яка частка з них латиниця).

    Рахуємо частку, а не наявність: у половині українських оголошень стоїть
    англійська назва поруч із українською («Black House Stephen King Чорний
    дім Стівен Кінг»), і будь-яка перевірка «є латиниця» викинула б їх усі.
    """
    lat = cyr = 0
    for ch in (text or ""):
        if "a" <= ch.lower() <= "z":
            lat += 1
        elif "Ѐ" <= ch <= "ӿ":
            cyr += 1
    total = lat + cyr
    return total, (lat / total if total else 0.0)


def is_english_text(text: str, *, min_letters: int = 40, share: float = 0.75,
                    markers: Iterable[str] = ()) -> bool:
    """Чи текст англомовний — за прямою вказівкою або за часткою латиниці.

    Одного підрахунку літер не досить, і це коштувало двох пропущених
    оголошень: «Гаррі Поттер і філософський камінь англійською» описане
    УКРАЇНСЬКОЮ — продавець просто каже, якою мовою книжка. Латиниці в такому
    описі нуль, а видання англійське.

    Тому спершу прямі маркери, і лише потім частка латиниці. Поріг частки
    високий навмисне: два англійські слова в назві — це звичайна українська
    книгарня, а не англомовне видання.
    """
    t = (text or "").casefold()
    if any(m.casefold() in t for m in (markers or ENGLISH_MARKERS) if m):
        return True
    total, lat = letter_mix(text)
    return total >= min_letters and lat >= share


def needs_description(watch: dict[str, Any]) -> bool:
    """Чи має сенс витрачати зайвий запит на опис цього оголошення.

    Опис коштує +1 HTTP-запит, тож тягнемо його лише там, де від нього справді
    залежить рішення: комплекти в Кідрука і видавництво/мова в Гаррі Поттері.
    """
    return bool(watch.get("needs_description"))


def is_bundle_text(text: str, watch_name: str = "", *,
                   catalog: Iterable[dict[str, Any]] = (),
                   include: Iterable[str] = (),
                   bundle_keywords: Iterable[str] = (),
                   min_repeats: int = 2) -> bool:
    """Чи схоже, що в оголошенні кілька книжок. Уся логіка — у `bundles`.

    Тут текст — це заголовок РАЗОМ з описом, а не лише заголовок: у Кідрука
    комплект часто видно тільки з опису («продам усі п'ять книг однією
    посилкою»), а назва каже просто «Макс Кідрук».
    """
    return bundles.looks_like_bundle(text, watch_name, catalog=catalog,
                                     include=include,
                                     bundle_keywords=bundle_keywords,
                                     min_repeats=min_repeats)


def decide(*, title: str, price: float | None, watch: dict[str, Any],
           entry: dict[str, Any] | None = None, description: str | None = None,
           include: Iterable[str] = (), watch_name: str = "",
           catalog: Iterable[dict[str, Any]] = ()) -> Decision:
    """Головна функція модуля. `watch` — опції watch'а (вже злиті з defaults)."""

    hay = f"{title or ''}\n{description or ''}"

    # 1. Позиція каталогу може бути помічена як «нам це взагалі не потрібно»
    #    (сувеніри, альманахи, енциклопедії Гаррі Поттера).
    if entry is not None and entry.get("skip"):
        return Decision("skip", reason=f"каталог: {entry.get('name')} позначено skip")

    # 1а. «Ця книжка в нас уже є — але в комплекті з іншими потрібна». Раніше
    #     це писали в каталозі вручну: `skip: true` плюс `not: [інші томи,
    #     комплект, набір…]`. Виходив другий, гірший детектор комплекту —
    #     і він ламав перший: `not:` не давав позиції збігтися, тож
    #     `distinct_books` бачив у «Місто кісток Місто попелу» одну книжку.
    #     Тепер рішення приймає той самий `is_bundle_text`, що й усі решта.
    if entry is not None and entry.get("skip_unless_bundle"):
        if not is_bundle_text(hay, watch_name or str(watch.get("name") or ""),
                              catalog=catalog, include=include,
                              bundle_keywords=watch.get("bundle_keywords") or ()):
            return Decision(
                "skip", reason=f"каталог: {entry.get('name')} — потрібна лише в комплекті")

    # 2. Слова-вбивці. На відміну від exclude_keywords вони дивляться і в опис,
    #    бо видавництво в заголовку не пишуть майже ніколи.
    for w in list(_opt(entry, watch, "drop_keywords", default=[]) or []):
        if w and w.casefold() in hay.casefold():
            return Decision("skip", reason=f"стоп-слово «{w}»")

    # 3. Чужомовне видання — геть, і російське, і англомовне. Причина в обох
    #    випадках та сама: у них свій ринок і свої ціни, тож у спільній
    #    статистиці вони лише зсувають медіану, а в Telegram — заважають.
    #
    #    Ознак кілька, бо кожна окремо дірява: заголовок «Гаррі Поттер, вид.
    #    Росмен» українських літер не порушує, а «Гарри Поттер и узник
    #    Азкабана» не згадує видавництва.
    if _opt(entry, watch, "drop_russian", default=False):
        def foreign(text: str) -> bool:
            """Чи текст справді чужомовний — з поправкою на впізнану книжку.

            Каталог `books:` складений з УКРАЇНСЬКИХ назв. Якщо заголовок
            збігся з позицією каталогу, книжка українська, і пара чужих літер
            у прізвищі автора цього не скасовує — це описка продавця, а не
            російське видання. Російські слова й підрядки («состояние»,
            «издательство») скасовують: там ідеться вже про текст, а не про
            одну літеру.

            Книжку не впізнано — поводимось як раніше, агресивно: ціна
            помилки там інша, бо перевірити нічим.
            """
            if not is_russian_text(text):
                return False
            if entry is None or russian_by_vocabulary(text):
                return True
            return russian_letters(text) > RUSSIAN_STRAY_MAX

        if foreign(title):
            return Decision("skip", reason="російськомовний заголовок")
        if description and foreign(description):
            return Decision("skip", reason="російськомовний опис")
        pub = mentions_publisher(hay, _opt(entry, watch, "russian_publishers",
                                           default=RUSSIAN_PUBLISHERS) or [])
        if pub:
            return Decision("skip", reason=f"російське видавництво «{pub}»")

    # 3а. Чужа мова, названа прямо («в'єтнамською», «польською»). Окремо від
    #     англійської, бо там розпізнавання інше — за часткою латиниці.
    #     Привід: під «Напівкровним принцом» найдешевшим показали те саме
    #     видання в'єтнамською за 70 грн.
    if _opt(entry, watch, "drop_foreign", default=True):
        lang = foreign_language(hay, _opt(entry, watch, "foreign_markers",
                                          default=FOREIGN_LANGUAGE_MARKERS) or ())
        if lang:
            return Decision("skip", reason=f"видання «{lang}»")

    # 3б. Англомовне — те саме, але розпізнається інакше (див. is_english_text).
    if _opt(entry, watch, "drop_english", default=False):
        markers = _opt(entry, watch, "english_markers", default=ENGLISH_MARKERS) or ()
        if description and is_english_text(description, markers=markers):
            return Decision("skip", reason="англомовний опис")
        # Заголовок перевіряємо ЗАВЖДИ, а не лише без опису: «Гаррі Поттер і
        # філософський камінь англійською» має цілком український опис.
        # Порогова частка латиниці тут вища (0.8), бо двомовний заголовок
        # («Black House Stephen King Чорний дім») — це норма.
        if is_english_text(title, min_letters=25, share=0.8, markers=markers):
            return Decision("skip", reason="англомовний заголовок")

    # 3в. «Слати все» — для книжок, яких просто мало на ринку. Ціна тоді не
    #     критерій узагалі: пропустити рідкісне оголошення дорожче, ніж
    #     отримати зайве повідомлення.
    #
    #     ⚠ Стоїть ПІСЛЯ мовних фільтрів і стоп-слів, а не перед ними: «слати
    #     все» означає все потрібне, а не все підряд. Російське видання
    #     «Вежі Ластівки» лишається непотрібним, скільки б воно не коштувало.
    #
    #     У статистику таке оголошення не йде: межа `max_price` для того й
    #     існує, щоб медіану не зсувала випадкова ціна. Прапорець знімає
    #     мовчання, а не здоровий глузд.
    if _opt(entry, watch, "notify_always", default=False):
        store_max = _opt(entry, watch, "max_price", book_key="store_max")
        countable = (price is not None and store_max is not None
                     and price <= float(store_max))
        return Decision("notify", analytics=countable, reason="книжка рідкісна — шлемо все")

    # 4. Комплект. Дивимось і заголовок, і опис.
    bundle = is_bundle_text(hay, watch_name or str(watch.get("name") or ""),
                            catalog=catalog, include=include,
                            bundle_keywords=watch.get("bundle_keywords") or ())
    bundle_analytics = bool(_opt(entry, watch, "bundle_analytics", default=True))
    analytics = bundle_analytics if bundle else True

    if bundle and _opt(entry, watch, "bundle_notify", default=False):
        # Комплект шлемо попри будь-які пороги: за набір книг просять зовсім
        # інші гроші, і жодна межа для одиночного тому тут не працює.
        return (Decision("notify", analytics=bundle_analytics,
                            reason="комплект", tag="bundle"))

    # 5. Ціна. Пороги беруться з каталогу, якщо він їх задає, інакше з watch'а.
    #    Комплект може мати власні межі: за два томи «Протистояння» просять
    #    удвічі більше, ніж за один, і одна межа на обидва випадки не працює.
    if bundle:
        b_notify = _opt(entry, watch, "notify_max_price_bundle",
                        book_key="notify_max_bundle")
        b_store = _opt(entry, watch, "max_price_bundle", book_key="store_max_bundle")
        if b_notify is not None or b_store is not None:
            watch = {**watch}
            entry = {**(entry or {})}
            if b_store is not None:
                watch["max_price"] = b_store
                entry.pop("store_max", None)
            if b_notify is not None:
                watch["notify_max_price"] = b_notify
                entry["notify_max"] = b_notify
            elif b_store is not None:
                watch["notify_max_price"] = b_store
                entry["notify_max"] = b_store

    notify_max = _opt(entry, watch, "notify_max_price", book_key="notify_max")
    notify_high = _opt(entry, watch, "notify_min_price_high", book_key="notify_min_high")
    # Нижня межа інтересу (2026-11-30). Не плутати з `notify_min_price_high`:
    # той шле ДОРОГЕ окремим типом повідомлення («скільки за це просять»), і
    # працює він АБО-зв'язкою з `notify_max_price`. А цей звужує саму вилку
    # знахідки: нижче нього оголошення просто нецікаве.
    #
    # Привід — Гаррі Поттер. Звичайні видання там не потрібні зовсім,
    # потрібні комплекти та ілюстровані, а ті не бувають дешевші за 550.
    # Без цього ключа вибір був між «слати все до 1600» і «слати лише
    # дороге, з позначкою маркера цінності» — а треба просто вилку.
    notify_min = _opt(entry, watch, "notify_min_price", book_key="notify_min")
    store_max = _opt(entry, watch, "max_price", book_key="store_max")

    # Сумісність зі старими watch'ами: поки жодного порогу Telegram не задано,
    # поводимось як до 2026-09-22 — «зберегли, значить і написали». Без цього
    # рядка десяток налаштованих watch'ів (Кінг, Ріггз, Ґалбрейт…) замовк би
    # цілком, і виглядало б це як зламаний скрапер, а не як зміна конфігу.
    if notify_max is None and notify_high is None:
        notify_max = store_max

    # Жодної межі не задано взагалі — це «без обмежень», а не «нічого не слати».
    # Без цього рядка watch без `max_price` мовчить ПОВНІСТЮ: нижче перевірки
    # написані як `is not None and ...`, тож ціна не проходить жодну з них і
    # падає у фінальний `store`. Читається конфіг рівно навпаки, і помітити це
    # можна лише за тишею — тобто ніяк.
    if notify_max is None and notify_high is None and store_max is None:
        return Decision("notify", analytics=price is not None,
                        reason="меж ціни не задано")

    if price is None:
        # Обмін / «договірна». Статистиці така ціна нічого не дає, але
        # оголошення варто пам'ятати, щоб не слати його повторно.
        if watch.get("allow_no_price"):
            return (Decision("notify", analytics=False, reason="без ціни"))
        return Decision("store", analytics=False, reason="без ціни")

    if notify_max is not None and price <= float(notify_max):
        if notify_min is None:
            return (Decision("notify", analytics=analytics,
                                reason=f"ціна ≤ {float(notify_max):g}"))
        if price >= float(notify_min):
            return (Decision("notify", analytics=analytics,
                                reason=f"ціна {float(notify_min):g}-"
                                       f"{float(notify_max):g}"))
        # Дешевше за нижню межу — не знахідка, але в базу кладемо мовчки:
        # статистика по ринку від цього не має страждати.

    if notify_high is not None and price >= float(notify_high):
        # Не «купувати», а «подивитись, скільки за це просять». У Telegram
        # такі йдуть з іншим значком, щоб не плутати з вигідною знахідкою.
        return (Decision("notify", analytics=analytics,
                            reason=f"ціна ≥ {float(notify_high):g} (маркер цінності)",
                            tag="high"))

    if store_max is None or price <= float(store_max):
        return Decision("store", analytics=analytics,
                        reason="поза межею Telegram, лишаємо для статистики")

    # Дорожче за межу статистики — але НЕ забуваємо. Падіння ціни відстежується
    # для всіх оголошень пошуку, і саме заради випадку «висіло за 1990, впало
    # до 500» воно й існує: якби ми таке оголошення не пам'ятали, порівнювати
    # згодом не було б із чим. У медіану воно не йде — `analytics=False`.
    return Decision("store", analytics=False,
                    reason=f"ціна > {float(store_max):g}: пам'ятаємо лише заради падіння ціни")
