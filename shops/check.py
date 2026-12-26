"""Раз на день: перевіряє наявність книг за збереженими посиланнями і пише в Telegram про КОЖНУ зміну.

    python shops/check.py                  # джоба (MongoDB + Telegram)
    python shops/check.py --dry-run        # нічого не пише й не надсилає
    python shops/check.py --dry-run --local --shop ksd   # без бази, з data/matches_*.json

Правила:
  * перша перевірка посилання мовчазна: порівнювати ще нема з чим;
  * «невідомо» (сайт не відповів чи змінив розмітку) не є зміною, старий статус лишається;
  * новий статус записується лише після того, як повідомлення про нього дійшло.
"""
import argparse, glob, html, json, os, re, sys, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
from match import H, product_ld  # noqa: E402

COLLECTION = "shop_links"
NAMES = {"ksd": "КСД", "knigoland": "Книголенд", "bookchef": "BookChef", "readeat": "Readeat", "vivat": "Vivat",
         "ranok": "Ранок", "starylev": "Старий Лев", "folio": "Фоліо", "laboratory": "Лабораторія",
         "nashformat": "Наш Формат", "aba": "А-ба-ба-га-ла-ма-га", "yakaboo": "Yakaboo"}
STATUS = {"InStock": "є", "LimitedAvailability": "є", "PreOrder": "передзамовлення", "PreSale": "передзамовлення",
          "BackOrder": "очікується", "OutOfStock": "немає", "SoldOut": "немає", "Discontinued": "немає"}
ICON = {"є": "🟢", "передзамовлення": "🟡", "очікується": "🟡", "немає": "🔴"}
LIMIT = 3800
# Ці книгарні не відповідають на запити з GitHub Actions, тож їх перевіряє ноутбук (run-bookflea.bat).
HOME_ONLY = {"readeat"}
STAMP = os.path.join(HERE, "data", "last_run.txt")

def read_page(shop, text):
    """(статус або None, ціна або None) зі сторінки товару."""
    avail = re.search(r'"availability"\s*:\s*"[^"]*?(\w+)"', text) or re.search(
        r'itemprop="availability"[^>]*(?:href|content)="[^"]*?(\w+)"', text)
    status = STATUS.get(avail.group(1)) if avail else None
    if shop == "yakaboo":
        # schema.org на Yakaboo каже InStock і при передзамовленні, тож вірити можна лише видимому рядку
        line = re.search(r'ui-shipment-status__text[^>]*>\s*([^<]+?)\s*<', text)
        seen = line.group(1).lower() if line else ""
        status = ("передзамовлення" if "очікується" in seen else "немає" if "немає" in seen
                  else "є" if "наявн" in seen or "відправ" in seen else None)
    price = None
    for product in product_ld(text):
        offers = product.get("offers")
        offer = offers[0] if isinstance(offers, list) and offers else offers
        if isinstance(offer, dict):
            try:
                price = float(offer.get("price") or offer.get("lowPrice")) or None
                break
            except (TypeError, ValueError):
                pass
    return status, price

def fetch_shop(shop, links, delay=0.5):
    session = requests.Session()
    session.headers.update(H)
    out, refused = [], 0
    for link in links:
        status = price = None
        if refused < 5:  # сайт нас не хоче: не довбемо його далі
            try:
                r = session.get(link["url"], timeout=25)
                r.encoding = "utf-8"
                if r.status_code in (403, 429):
                    refused += 1
                elif r.status_code == 404:
                    status = "немає"
                elif r.ok:
                    status, price = read_page(shop, r.text)
            except requests.RequestException:
                pass
            time.sleep(delay)
        out.append((link, status, price))
    return out

def format_change(link, status, price):
    cost = f", {price:.0f} грн" if price else ""
    return (f'{ICON[status]} <b>{html.escape(link["title"])}</b>, {html.escape(link.get("author", ""))}\n'
            f'<a href="{html.escape(link["url"])}">{NAMES.get(link["shop"], link["shop"])}</a>: '
            f'{link["status"]} → <b>{status}</b>{cost}')

def compare(results):
    """(тихі оновлення, зміни, книгарні, що перестали читатись)."""
    silent, changes, total, unknown = [], [], Counter(), Counter()
    for link, status, price in results:
        total[link["shop"]] += 1
        if status is None:
            unknown[link["shop"]] += 1
        elif not link.get("status"):
            silent.append((link, status, price))
        elif status != link["status"]:
            changes.append((link, status, price))
    broken = [s for s in total if total[s] >= 3 and unknown[s] * 2 >= total[s]]
    return silent, changes, broken

def chunks(changes):
    """Пакує зміни в якомога менше повідомлень: [(текст, [зміни в ньому])]."""
    out, text, part = [], "📚 <b>Книгарні: зміни наявності</b>", []
    for change in changes:
        block = format_change(*change)
        if part and len(text) + len(block) + 2 > LIMIT:
            out.append((text, part))
            text, part = "📚 <b>Книгарні: ще зміни</b>", []
        text += "\n\n" + block
        part.append(change)
    if part:
        out.append((text, part))
    return out

def open_collection():
    from main import load_env
    load_env()
    from pymongo import MongoClient
    client = MongoClient(os.environ["MONGODB_URI"], serverSelectionTimeoutMS=15000)
    return client[os.environ.get("MONGODB_DB") or "olx_watcher"][COLLECTION]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--local", action="store_true", help="посилання з data/, без бази (лише з --dry-run)")
    ap.add_argument("--shop", action="append")
    ap.add_argument("--once-a-day", action="store_true", help="нічого не робити, якщо сьогодні вже перевіряли")
    args = ap.parse_args()
    today = datetime.now().date().isoformat()
    if args.once_a_day and os.path.exists(STAMP) and open(STAMP).read() == today:
        return
    skip = HOME_ONLY if os.environ.get("GITHUB_ACTIONS") and not args.shop else set()
    if args.local and not args.dry_run:
        ap.error("--local працює лише з --dry-run")

    coll = None
    if args.local:
        links = [m for f in glob.glob(os.path.join(HERE, "data", "matches_*.json"))
                 for m in json.load(open(f, encoding="utf-8"))]
    else:
        coll = open_collection()
        links = list(coll.find())
    groups = defaultdict(list)
    for link in links:
        if link["shop"] not in skip and (not args.shop or link["shop"] in args.shop):
            groups[link["shop"]].append(link)
    if not groups:
        sys.exit("Немає жодного посилання: спершу shops/sync.py")

    with ThreadPoolExecutor(len(groups)) as pool:
        results = [r for part in pool.map(lambda kv: fetch_shop(*kv), groups.items()) for r in part]
    silent, changes, broken = compare(results)
    print(f"перевірено {len(results)}, вперше {len(silent)}, змін {len(changes)}, "
          f"невідомо {sum(s is None for _, s, _ in results)}, не читаються: {broken or 'немає'}")
    print(dict(Counter(s or "невідомо" for _, s, _ in results)))
    messages = chunks(changes)
    if broken:
        names = ", ".join(NAMES.get(s, s) for s in broken)
        messages.append((f"⚠️ Книгарні не читаються: {names}. Статуси по них не оновлювались.", []))
    if args.dry_run:
        print("\n\n".join(text for text, _ in messages))
        return

    from notify import Telegram
    bot = Telegram(os.environ["TELEGRAM_BOT_TOKEN"],
                   os.environ.get("SHOPS_CHAT_ID") or os.environ["TELEGRAM_CHAT_ID"])

    def save(link, status, price):
        coll.update_one({"_id": link["_id"]}, {"$set": {
            "status": status, "price": price, "changed": datetime.now(timezone.utc)}})

    for change in silent:
        save(*change)
    failed = 0
    for text, part in messages:
        if bot.send(text):
            for change in part:
                save(*change)
        else:
            failed += 1
        time.sleep(1)
    if failed:
        sys.exit(f"не надіслано повідомлень: {failed}; ці зміни спробуємо наступного разу")
    if args.once_a_day:
        os.makedirs(os.path.dirname(STAMP), exist_ok=True)
        open(STAMP, "w").write(today)

if __name__ == "__main__":
    main()
