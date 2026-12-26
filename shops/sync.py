"""Запускається на ноутбуці: непродані книги з xlsx -> зіставлення -> посилання в MongoDB.

    python shops/sync.py            # після купівлі/продажу книг або правок у таблиці перегляду
    python shops/sync.py --dry-run  # лише показати, що зміниться

У базу йдуть назви, автори й посилання. Ціни купівлі та примітки лишаються у файлі.
"""
import argparse, glob, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
DATA = os.path.join(HERE, "data")
XLSX = os.environ.get("BOOKS_XLSX") or os.path.expanduser("~/Desktop/Claude result/Книги — облік.xlsx")
REVIEW = os.path.join(DATA, "Перевірка посилань.xlsx")

def unsold_books(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    books = {}
    for row in wb["Книги"].iter_rows(values_only=True):
        if isinstance(row[0], (int, float)) and row[1]:
            title, author = str(row[1]).strip(), str(row[2] or "").strip()
            books.setdefault((title.lower(), author.lower()), {"title": title, "author": author})
    return list(books.values())

def rejected():
    """Посилання, позначені «х» у таблиці перегляду. Запам'ятовуються назавжди."""
    path = os.path.join(DATA, "rejected.json")
    urls = set(json.load(open(path, encoding="utf-8"))) if os.path.exists(path) else set()
    if os.path.exists(REVIEW):
        import openpyxl
        wb = openpyxl.load_workbook(REVIEW, read_only=True)
        for name in ("Перевірити", "Решта"):
            for row in wb[name].iter_rows(min_row=2, values_only=True):
                if str(row[0] or "").strip():
                    urls.add(row[6])
    json.dump(sorted(urls), open(path, "w", encoding="utf-8"), indent=1)
    return urls

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    bad = rejected()
    books = unsold_books(XLSX)
    json.dump(books, open(os.path.join(DATA, "books.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    # match.py обмежений за часом і продовжує з кешу, тож крутимо, доки не лишиться хвоста
    for script in ("collect.py", "match.py"):
        for _ in range(10):
            out = subprocess.run([sys.executable, os.path.join(HERE, script)], capture_output=True, text=True,
                                 encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, check=True).stdout
            print(out, end="")
            if script == "collect.py" or all("лишилось 0," in line for line in out.splitlines()):
                break
    titles = {(b["title"], b["author"]) for b in books}
    links = {}
    for f in glob.glob(os.path.join(DATA, "matches_*.json")):
        for m in json.load(open(f, encoding="utf-8")):
            if m["url"] not in bad and (m["title"], m["author"]) in titles:
                links[m["url"]] = {k: m[k] for k in ("shop", "title", "author", "url")}
    print(f"книг {len(books)}, посилань {len(links)}, відхилено вручну {len(bad)}")
    if args.dry_run:
        return
    from check import open_collection
    coll = open_collection()
    for url, link in links.items():
        coll.update_one({"_id": url}, {"$set": link}, upsert=True)  # статус уже відомих не чіпаємо
    removed = coll.delete_many({"_id": {"$nin": list(links)}}).deleted_count
    print(f"у базі {len(links)}, прибрано {removed}")

if __name__ == "__main__":
    main()
