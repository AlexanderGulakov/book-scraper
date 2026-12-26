import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "shops"))
import check  # noqa: E402
import match  # noqa: E402

def link(status=None, shop="ksd", n=1):
    return {"shop": shop, "title": f"Книга {n}", "author": "А. Автор", "url": f"https://x/{n}", "status": status}

def page(avail, extra=""):
    return ('<script type="application/ld+json">{"@type":"Product","name":"X","offers":'
            f'{{"price":"300.00","availability":"https://schema.org/{avail}"}}}}</script>{extra}')

def test_read_page():
    assert check.read_page("ksd", page("OutOfStock")) == ("немає", 300.0)
    assert check.read_page("ksd", "<html></html>") == (None, None)

def test_yakaboo_visible_text_wins_over_schema():
    line = '<span class="ui-shipment-status__text">  Очікується з 28.01.27 </span>'
    assert check.read_page("yakaboo", page("InStock", line))[0] == "передзамовлення"

def test_first_check_silent_unknown_is_not_change():
    silent, changes, _ = check.compare([(link(None, n=1), "є", 1), (link("є", n=2), None, None),
                                        (link("немає", n=3), "є", 1), (link("є", n=4), "є", 1)])
    assert [l["title"] for l, _, _ in silent] == ["Книга 1"]
    assert [l["title"] for l, _, _ in changes] == ["Книга 3"]

def test_broken_shop_reported():
    _, _, broken = check.compare([(link("є", n=i), None, None) for i in range(3)])
    assert broken == ["ksd"]

def test_every_change_lands_in_some_message():
    changes = [(link("немає", n=i), "є", 300.0) for i in range(120)]
    messages = check.chunks(changes)
    assert sum(len(part) for _, part in messages) == 120
    assert all(len(text) <= 4096 for text, _ in messages)

def test_similar_words_are_not_the_same_book():
    assert not match.same_word("таємниця", "таємний")
    assert match.same_word("переспівниця", "переспівниця")

def test_slug_and_title_fold_alike():
    word = "".join(match.TR.get(c, c) for c in "зеландію")
    assert match.skel(word) == match.skel("zelandiyu")
