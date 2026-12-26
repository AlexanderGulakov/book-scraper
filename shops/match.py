"""Зіставляє книги з data/books.json зі сторінками товарів.

Кандидати відбираються за адресою (транслітерована назва), а приймаються лише
після звірки назви й автора на самій сторінці. Кеш: data/pages/<shop>.jsonl,
тож прогін можна переривати й запускати знову.
"""
import html, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
import requests

H = {"User-Agent": "Mozilla/5.0 (book-availability-check; personal)", "Accept-Language": "uk"}
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
MAX_PER_PAIR = 5
STOP = {"і", "й", "та", "у", "в", "на", "про", "з", "до", "the", "a"}
SERIES = ("відьмак", "темна вежа", "голодні ігри", "бункер", "нові темні віки")

def norm(s):
    s = html.unescape(s or "").lower().replace("ґ", "г")
    s = re.sub(r"[’'ʼ`]", "", s)
    return " ".join(re.findall(r"[a-zа-яіїєыэъё0-9]+", s))

TR = {"а":"a","б":"b","в":"v","г":"h","д":"d","е":"e","є":"ie","ж":"zh","з":"z","и":"y","і":"i","ї":"i",
      "й":"i","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f",
      "х":"kh","ц":"ts","ч":"ch","ш":"sh","щ":"shch","ь":"","ю":"iu","я":"ia"}

def skel(latin):
    """Зводить різні схеми транслітерації до одного вигляду."""
    s = latin.lower()
    for a, b in (("shch","sch"),("kh","h"),("gh","h"),("g","h"),("ts","c"),("tz","c"),("y","i"),("j","i"),("w","v")):
        s = s.replace(a, b)
    s = re.sub(r"(.)\1+", r"\1", s)  # спершу склеїти "ii", щоб слово й адреса згортались однаково
    for a, b in (("iu","u"),("ia","a"),("ie","e")):
        s = s.replace(a, b)
    return s

def core(title):
    t = re.sub(r"\(.*?\)|\+.*$|, кінопроект", "", title)
    t = re.sub(r"(?i)\.?\s*ілюстроване видання", "", t).strip()
    t = re.sub(r"^Стівен Кінг ", "", t)
    parts = [p.strip() for p in t.split(". ") if p.strip()]
    vol = None
    m = re.search(r"(?i)книга (\d+)", t)
    if m:
        vol = m.group(1)
    parts = [p for p in parts if not re.fullmatch(r"(?i)книга \d+", p)]
    if len(parts) > 1 and norm(parts[0]).startswith(SERIES):
        main = parts[-1]
    else:
        main = parts[0]
    # том потрібен лише коли назва без нього однакова для кількох книг
    if norm(main) not in ("протистояння", "бот", "коко 2 0", "моцарт 2 0"):
        vol = None
    return main, vol

def words(title):
    return [w for w in norm(title).split() if w not in STOP] or norm(title).split()

def slug_tokens(url):
    s = url.rstrip("/").rsplit("/", 1)[-1]
    s = re.sub(r"\.html$|-item$", "", s)
    return [skel(t) for t in re.split(r"[-_.]+", s) if t]

def candidates(books, urls):
    index = {}
    toks = [slug_tokens(u) for u in urls]
    for i, ts in enumerate(toks):
        for t in set(ts):
            index.setdefault(t[:4], set()).add(i)
    out = []
    for b in books:
        main, vol = core(b["title"])
        ws = [skel("".join(TR.get(c, c) for c in w)) for w in words(main)]
        sets = [index.get(w[:4], set()) for w in ws]
        hit = set.intersection(*sets) if sets else set()
        hit = {i for i in hit if all(any(same_word(w, t) for t in toks[i]) for w in ws)}
        def score(i):
            extra = len(toks[i]) - len(ws)
            bad = any(t.startswith(("komplekt","nabir","elektron","audio")) for t in toks[i])
            illus = any(t.startswith(("iluistr","ilustr","iliustr","ilustr")) for t in toks[i])
            want = "ілюстр" in b["title"].lower()
            exact = sum(w in toks[i] for w in ws)
            return (bad, illus != want, len(ws) - exact, abs(extra), len(urls[i]))
        out.append([urls[i] for i in sorted(hit, key=score)[:MAX_PER_PAIR]])
    return out

def same_word(w, token):
    """Той самий корінь (відмінок, множина), а не лише спільний початок."""
    if w.isdigit() or len(w) <= 3:
        return w == token
    return token.startswith(w[:max(4, len(w) - 1)]) and abs(len(token) - len(w)) <= 1

def product_ld(t):
    for block in re.findall(r'(?s)<script[^>]*application/ld\+json[^>]*>(.*?)</script>', t):
        try:
            d = json.loads(block.strip(), strict=False)
        except ValueError:
            continue
        stack = [d]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack += x
            elif isinstance(x, dict):
                kind = str(x.get("@type"))
                if ("Product" in kind or "Book" in kind) and x.get("name"):
                    yield x
                stack += list(x.values())

def parse(t):
    title = re.search(r"(?s)<title[^>]*>(.*?)</title>", t)
    h1 = re.search(r"(?s)<h1[^>]*>(.*?)</h1>", t)
    avail = re.findall(r'"availability"\s*:\s*"[^"]*?(\w+)"', t) or re.findall(r'itemprop="availability"[^>]*(?:href|content)="[^"]*?(\w+)"', t)
    prods = list(product_ld(t))
    return {"name": re.sub(r"<[^>]+>", " ", h1.group(1)).strip() if h1 else (prods[0]["name"] if prods else ""),
            "title": title.group(1).strip() if title else "",
            "author": json.dumps([p.get("author") or p.get("brand") for p in prods], ensure_ascii=False),
            "avail": avail[0] if avail else None}

def verdict(book, page):
    main, vol = core(book["title"])
    name = norm(page["name"] or page["title"])
    if not all(any(same_word(w, t) for t in name.split()) for w in words(main)):
        return None
    if re.search(r"[ыэъё]", name) or re.search(r"комплект|набір|електронн|аудіо|ebook|т 1 т 2", name):
        return None
    if ("ілюстр" in book["title"].lower()) != ("ілюстр" in name):
        return None
    if vol and not re.search(rf"\b{vol}\b", name.replace("2 0", "")):
        return None
    surname = ""
    if book["author"]:
        first = book["author"].split(",")[0].replace(" та ін.", "")
        surname = norm(first).split()[-1]
    hay = norm(page["author"] + " " + page["title"] + " " + page["name"])
    author_ok = bool(surname) and surname[:max(3, len(surname) - 2)] in hay
    extra = len([w for w in words(page["name"]) if w not in words(book["title"] + " " + book["author"])])
    bare = [w for w in words(re.sub(r"\(.*?\)", "", page["name"])) if w not in words(book["title"] + " " + book["author"]) and w != "книга"]
    if not author_ok and book["author"] and bare:
        return None
    return ("sure" if author_ok and extra <= 3 else "check"), author_ok, extra

def run_shop(shop, books, end):
    path = os.path.join(DATA, f"urls_{shop}.txt")
    urls = open(path, encoding="utf-8").read().split()
    cache_path = os.path.join(DATA, "pages", f"{shop}.jsonl")
    cache = {}
    if os.path.exists(cache_path):
        for line in open(cache_path, encoding="utf-8"):
            r = json.loads(line); cache[r["url"]] = r
    session = requests.Session(); session.headers.update(H)
    matches, pending, errors = [], 0, 0
    with open(cache_path, "a", encoding="utf-8") as out:
        for book, cands in zip(books, candidates(books, urls)):
            best = None
            for url in (u for u in cands if not re.search(r"ebook|audiobook|ksd\.ua/product/.*-e$", u)):
                if url not in cache:
                    if time.time() > end or errors >= 8:
                        pending += 1; break
                    try:
                        r = session.get(url, timeout=25); r.encoding = "utf-8"
                        if r.status_code in (403, 429):
                            errors += 1; continue
                        rec = {"url": url, **(parse(r.text) if r.ok else {"name":"","title":"","author":"","avail":None})}
                    except requests.RequestException:
                        errors += 1; continue
                    cache[url] = rec; out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()
                    time.sleep(0.4)
                v = verdict(book, cache[url])
                if v:
                    rank = (v[0] != "sure", not v[1], v[2])
                    if best is None or rank < best[0]:
                        best = (rank, {"shop": shop, "title": book["title"], "author": book["author"], "url": url,
                                       "found": cache[url]["name"], "avail": cache[url]["avail"], "confidence": v[0]})
                    if v[0] == "sure" and v[2] == 0:
                        break
            if best:
                matches.append(best[1])
    json.dump(matches, open(os.path.join(DATA, f"matches_{shop}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return f"{shop}: знайдено {len(matches)}, sure {sum(m['confidence']=='sure' for m in matches)}, лишилось {pending}, помилок {errors}"

if __name__ == "__main__":
    os.makedirs(os.path.join(DATA, "pages"), exist_ok=True)
    books = json.load(open(os.path.join(DATA, "books.json"), encoding="utf-8"))
    shops = sys.argv[1:] or sorted(f[5:-4] for f in os.listdir(DATA) if f.startswith("urls_"))
    end = time.time() + 140
    with ThreadPoolExecutor(len(shops)) as pool:
        for line in pool.map(lambda s: run_shop(s, books, end), shops):
            print(line, flush=True)
