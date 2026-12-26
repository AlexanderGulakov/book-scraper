"""Збирає посилання на товари з карт сайтів книгарень у data/urls_<shop>.txt."""
import gzip, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor

import requests

H = {"User-Agent": "Mozilla/5.0 (book-availability-check; personal)", "Accept-Language": "uk"}
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# shop: (корінь карти, фільтр вкладених карт, фільтр посилань на товар)
SITEMAPS = {
    "ksd": ("https://ksd.ua/sitemap.xml", "", r"/product/"),
    "knigoland": ("https://knigoland.com.ua/sitemaps/sitemap.xml", r"sections/catalog-products", r"-item$"),
    "bookchef": ("https://bookchef.ua/sitemap_products.xml", "", r"."),
    "readeat": ("https://readeat.com/sitemap.xml", r"sitemap-products", r"/product/"),
    "vivat": ("https://vivat.com.ua/sitemap.xml", "", r"/product/"),
    "ranok": ("https://www.ranok.com.ua/sitemap.xml", r"sitemap_products", r"/info-"),
    "folio": ("https://folio.com.ua/sitemaps/sitemap.xml.gz", "", r"/books/"),
    "laboratory": ("https://laboratory.ua/sitemap.xml", r"type-products", r"/products/"),
    "nashformat": ("https://nashformat.ua/sitemap.xml", r"product", r"/products/"),
    "aba": ("https://store.ababahalamaha.com.ua/sitemap-products.xml", "", r"."),
}

def locs(url):
    r = requests.get(url, headers=H, timeout=60)
    r.raise_for_status()
    b = r.content
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    t = b.decode("utf-8", "ignore")
    return "<sitemapindex" in t, re.findall(r"<loc>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</loc>", t)

def collect(shop, budget_end):
    root, child, product = SITEMAPS[shop]
    out, queue = [], [root]
    while queue:
        if time.time() > budget_end:
            raise TimeoutError
        index, found = locs(queue.pop(0))
        if index:
            queue += [u for u in found if re.search(child, u)]
        else:
            out += [u for u in found if re.search(product, u)]
        time.sleep(0.3)
    return list(dict.fromkeys(out))

def starylev(budget_end):
    """Старий Лев не кладе книжки в карту сайту: обходимо розділ паперових книг."""
    base = "https://starylev.com.ua/bookstore/category--paperovi-knyzhky/"
    first = requests.get(base, headers=H, timeout=60).text
    last = max(int(n) for n in re.findall(r"/page--(\d+)/", first) or [1])
    cache = os.path.join(DATA, "starylev_pages")
    os.makedirs(cache, exist_ok=True)
    def page(n):
        f = os.path.join(cache, f"{n}.txt")
        if not os.path.exists(f):
            if time.time() > budget_end:
                raise TimeoutError
            t = requests.get(f"{base}page--{n}/", headers=H, timeout=60).text
            found = re.findall(r'href="(?:https://starylev\.com\.ua)?/(knyga-[^"?#]+)"', t)
            open(f, "w", encoding="utf-8").write("\n".join(found))
        return open(f, encoding="utf-8").read().split()
    with ThreadPoolExecutor(4) as pool:
        urls = ["https://starylev.com.ua/" + s for part in pool.map(page, range(1, last + 1)) for s in part]
    return list(dict.fromkeys(urls))

if __name__ == "__main__":
    end = time.time() + 150
    for shop in sys.argv[1:] or [*SITEMAPS, "starylev"]:
        path = os.path.join(DATA, f"urls_{shop}.txt")
        if os.path.exists(path):
            continue
        try:
            urls = starylev(end) if shop == "starylev" else collect(shop, end)
            open(path, "w", encoding="utf-8").write("\n".join(urls))
            print(shop, len(urls), urls[:2], flush=True)
        except Exception as e:
            print(shop, "ERR", type(e).__name__, str(e)[:150], flush=True)
