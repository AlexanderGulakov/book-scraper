"""Таблиця для перегляду: сумнівні збіги, усі збіги, книги без посилань."""
import glob, json, os
import openpyxl
from openpyxl.styles import Font, Alignment
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
M = sorted((m for f in glob.glob(os.path.join(D, "matches_*.json")) for m in json.load(open(f, encoding="utf-8"))),
           key=lambda m: (m["title"], m["shop"]))
books = json.load(open(os.path.join(D, "books.json"), encoding="utf-8"))
ST = {"InStock": "є", "PreOrder": "передзамовлення", "PreSale": "передзамовлення", "OutOfStock": "немає", "BackOrder": "під замовлення"}
wb = openpyxl.Workbook()
def sheet(ws, name, head, rows, widths):
    ws.title = name; ws.append(head)
    for r in rows: ws.append(r)
    for c in ws[1]: c.font = Font(bold=True)
    for i, w in enumerate(widths): ws.column_dimensions["ABCDEFGH"[i]].width = w
    ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
def rows(sel):
    for m in sel:
        yield ["", m["title"], m["author"], m["shop"], m["found"].replace("&#x27;", "'"), ST.get(m["avail"], "невідомо"), m["url"]]
head = ["Хибний? (х)", "Книга у вас", "Автор", "Книгарня", "Що знайдено", "Статус у даних сторінки", "Посилання"]
w = [13, 42, 22, 13, 55, 22, 70]
sheet(wb.active, "Перевірити", head, rows(m for m in M if m["confidence"] == "check"), w)
sheet(wb.create_sheet(), "Решта", head, rows(m for m in M if m["confidence"] == "sure"), w)
have = {m["title"] for m in M}
sheet(wb.create_sheet(), "Без посилань", ["Книга", "Автор"], ([b["title"], b["author"]] for b in books if b["title"] not in have), [50, 30])
for ws in wb.worksheets[:2]:
    for r in ws.iter_rows(min_row=2):
        r[6].hyperlink = r[6].value; r[6].style = "Hyperlink"
wb.save(os.path.join(D, "Перевірка посилань.xlsx"))
print(len([m for m in M if m["confidence"] == "check"]), len(M), len(have))
