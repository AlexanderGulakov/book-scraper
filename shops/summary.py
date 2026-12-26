import collections, glob, json, os
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
M = [m for f in glob.glob(os.path.join(D, "matches_*.json")) for m in json.load(open(f, encoding="utf-8"))]
books = json.load(open(os.path.join(D, "books.json"), encoding="utf-8"))
have = collections.defaultdict(list)
for m in M: have[m["title"]].append(m)
print("пар", len(M), collections.Counter(m["confidence"] for m in M))
print("книг з посиланнями", len(have), "з", len(books))
print(collections.Counter(m["avail"] for m in M))
print("без посилань:", [b["title"] for b in books if b["title"] not in have])
import random; random.seed(1)
for m in random.sample([m for m in M if m["confidence"]=="sure"], 25): print("S", m["shop"], m["title"], "=>", m["found"][:90])
for m in random.sample([m for m in M if m["confidence"]=="check"], 25): print("C", m["shop"], m["title"], "=>", m["found"][:90])
