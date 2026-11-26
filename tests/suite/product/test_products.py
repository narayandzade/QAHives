import json
import re

import pytest


from tests.helpers.shop import (
    ASCENDING,
    DESCENDING,
    LEAK_TEXT,
    NAV_TIMEOUT,
    NO_RESULTS,
    NOT_FOUND_TEXT,
    SORT_JS,
    VARIANT_JS,
    add_control_on_page,
    add_or_fail,
    body_text,
    broken_url,
    card_key,
    click_selector,
    common_amount,
    console_failure,
    detail_target,
    distinct,
    evaluate,
    failures,
    find_row,
    fmt_amounts,
    goto,
    has_amount,
    lazy_scroll,
    listing_like,
    more_control,
    names,
    norm,
    ok,
    open_cart,
    option_label,
    pager_next,
    pause,
    pick,
    press_add,
    press_and_verify,
    read_cards,
    read_detail,
    readable,
    require_rows,
    run_search,
    search_term,
    sellable,
    server_console,
    shop,
    similar,
    skip_if_direct,
    trace_text,
    watch_console,
)


@pytest.mark.tid(
    "PRD-01",
    title="Product listing page loads",
    expected="Products shown with image, title and price, no broken images, no console errors, HTTP 200",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_listing_page_loads(page, project):
    found = shop(page, project)
    console_errors = watch_console(page, project)

    response = goto(page, found["url"])
    lazy_scroll(page)
    cards = read_cards(page)
    page.wait_for_load_state("load", timeout=NAV_TIMEOUT)

    assert response is not None, f"The listing page {found['url']} did not respond."
    problems = []
    serious = server_console(console_errors)
    if serious:
        problems.append(console_failure("listing page", serious))
    if failures(page):
        problems.append(f"The listing page triggered a server error: {failures(page)}.")
    if response.status != 200:
        problems.append(f"The listing page returned HTTP {response.status} instead of 200.")
    if not cards:
        problems.append("No products with a price were shown on the listing page.")
    else:
        untitled = [card for card in cards if not card["title"]]
        if untitled:
            problems.append(f"{len(untitled)} of {len(cards)} products have no title.")
        if sum(card["img"] for card in cards) == 0:
            problems.append("No product images are shown on the listing page.")
        broken = sum(card["broken"] for card in cards)
        if broken:
            problems.append(f"{broken} product image(s) on the listing page are broken.")
    assert not problems, "\n".join(problems)


@pytest.mark.tid(
    "PRD-02",
    title="Open product detail from listing (page, popup or quick view)",
    expected="Title, image, price, description and add to cart control present, no console errors",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_product_detail_opens_from_listing(page, project):
    found = shop(page, project)
    candidates = [card for card in found["cards"] if detail_target(card, found)]
    if not candidates:
        pytest.skip("Products have no separate detail page: they are added from the listing")
    card = candidates[0]
    target = detail_target(card, found)

    goto(page, found["url"])
    lazy_scroll(page)
    console_errors = watch_console(page, project)
    start = page.url.split("#")[0]

    clicked = False
    if card.get("raw"):
        locator = page.locator(f"a[href={json.dumps(card['raw'])}]").first
        try:
            locator.scroll_into_view_if_needed(timeout=2000)
            locator.click(timeout=5000)
            clicked = True
        except Exception:
            clicked = False
    if clicked:
        pause(page)
    if not clicked or page.url.split("#")[0] == start:
        response = goto(page, target)
        assert ok(response), (
            f"The product link {target} returned HTTP {response.status if response else 'no response'}."
        )

    lazy_scroll(page)
    text = body_text(page)
    info = read_detail(page, card["title"])

    problems = []
    serious = server_console(console_errors)
    if serious:
        problems.append(console_failure("product detail page", serious))
    if failures(page):
        problems.append(f"The product page triggered a server error: {failures(page)}.")
    if page.url.split("#")[0] == start:
        problems.append("Clicking the product did not leave the listing page.")
    if LEAK_TEXT.search(text):
        problems.append(f"An error page was shown for the product. Page text: {text[:300]}")
    if listing_like(page):
        problems.append(f"The link for '{card['title']}' opens a listing page, not a product page: {page.url}")
    if not similar(info["title"], card["title"]):
        problems.append(
            f"The opened product is titled '{info['title']}' but the listing title is '{card['title']}'."
        )
    if not info["img"]:
        problems.append("The product detail page shows no image.")
    if info["price"] is None:
        problems.append("The product detail page shows no price.")
    if not info["desc"]:
        problems.append("The product detail page shows no description.")
    if not add_control_on_page(page, project):
        problems.append("The product detail page has no add to cart control.")
    assert not problems, "\n".join(problems)


@pytest.mark.tid(
    "PRD-03",
    title="Price and currency consistent across listing, detail and cart",
    expected="Same price and currency symbol in all three places",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_price_consistent(page, project):
    found = shop(page, project)
    card = pick(found, priced=True)[0]
    symbols = {"listing": card["symbol"]}

    target = detail_target(card, found)
    if target and ok(goto(page, target)):
        info = read_detail(page, card["title"])
        assert not listing_like(page), (
            f"The link for '{card['title']}' opens a listing page, not a product page: {page.url}"
        )
        if info["amounts"]:
            assert common_amount(card["amounts"], info["amounts"]), (
                f"The price of '{card['title']}' does not match: the listing shows {', '.join(fmt_amounts(card['amounts']))} "
                f"but the detail page {page.url} shows {', '.join(fmt_amounts(info['amounts']))}."
            )
            symbols["detail"] = info["symbol"]

    evidence = add_or_fail(page, project, found, card)
    cart = open_cart(page, project)
    require_rows(page, found, cart, card, evidence)
    row = find_row(cart, card["title"])
    assert row is not None, (
        f"'{card['title']}' was added but is not listed on the cart page {cart['url']}. Cart lines: {names(cart['rows'])}."
    )
    assert common_amount(card["amounts"], row["amounts"]), (
        f"The price of '{card['title']}' does not match: the listing shows {', '.join(fmt_amounts(card['amounts']))} "
        f"but the cart line shows {', '.join(fmt_amounts(row['amounts']))}."
    )
    symbols["cart"] = row["symbol"]

    present = {value for value in symbols.values() if value}
    assert len(present) <= 1, f"The currency symbol differs between pages: {symbols}."


@pytest.mark.tid(
    "PRD-04",
    title="Product search or filter (if available)",
    expected="Relevant products returned and irrelevant ones excluded",
    priority="P2",
    prod=True,
    feature="cart",
)
@readable
def test_search_returns_relevant_products(page, project):
    found = shop(page, project)
    card = found["cards"][0]
    term = search_term(card)

    run_search(page, found, term)
    cards = read_cards(page)
    text = body_text(page).lower()

    assert not failures(page), f"A server error occurred while searching: {failures(page)}."
    assert not LEAK_TEXT.search(text), f"Searching '{term}' shows an error page."
    assert any(term in item["title"] for item in cards) or term in text, (
        f"Searching '{term}' returned no product with that word in its title or on the page."
    )


@pytest.mark.tid(
    "PRD-05",
    title="Out-of-stock product handling (if stock is managed)",
    expected="Add to cart blocked or disabled with a clear out-of-stock message",
    priority="P2",
    prod=True,
    feature="cart",
)
@readable
def test_out_of_stock_handling(page, project):
    found = shop(page, project)
    sold = [card for card in found["cards"] if card["soldout"]]
    if not sold:
        pytest.skip("No out-of-stock product is listed")
    card = sold[0]
    attempted = False

    if card["add"]:
        goto(page, found["url"])
        press_add(page, card["add"]["sel"], card["add"].get("kind", "cart"))
        attempted = True
    else:
        target = detail_target(card, found)
        if target and ok(goto(page, target)):
            control = add_control_on_page(page, project)
            if control:
                press_add(page, control["sel"], control["kind"])
                attempted = True
            else:
                text = body_text(page).lower()
                assert re.search(r"out of stock|sold out|unavailable|notify me|coming soon", text), (
                    f"The out-of-stock product '{card['title']}' shows no add control and no unavailability message "
                    f"on {page.url}."
                )

    if attempted:
        cart = open_cart(page, project)
        assert not any(similar(row["title"], card["title"]) for row in cart["rows"]), (
            f"The out-of-stock product '{card['title']}' could be added to the cart."
        )


@pytest.mark.tid(
    "PRD-06",
    title="Sort products (if available)",
    expected="Order changes correctly by price, name or newest, same products remain",
    priority="P2",
    prod=True,
    feature="cart",
)
@readable
def test_sort_products(page, project):
    found = shop(page, project)
    goto(page, found["url"])
    lazy_scroll(page)
    selects = evaluate(page, SORT_JS, None, []) or []
    if not selects:
        pytest.skip("The listing has no sort control")
    control = selects[0]
    ascending = next((o for o in control["options"] if ASCENDING.search(o["text"])), None)
    descending = next((o for o in control["options"] if DESCENDING.search(o["text"])), None)
    option = ascending or descending or control["options"][-1]

    page.locator(control["sel"]).first.select_option(value=option["value"])
    pause(page)
    lazy_scroll(page)
    cards = read_cards(page)
    prices = [card["price"] for card in cards if card["price"] is not None]
    shown = ", ".join(str(price) for price in prices)

    assert cards, f"No products are shown after sorting by '{option['text']}'."
    assert not failures(page), f"A server error occurred while sorting: {failures(page)}."
    if option is ascending and len(prices) > 1:
        assert prices == sorted(prices), (
            f"Sorting by '{option['text']}' did not order prices from low to high. Prices shown: {shown}."
        )
    if option is descending and option is not ascending and len(prices) > 1:
        assert prices == sorted(prices, reverse=True), (
            f"Sorting by '{option['text']}' did not order prices from high to low. Prices shown: {shown}."
        )


@pytest.mark.tid(
    "PRD-07",
    title="Pagination or load more (if available)",
    expected="Next page or extra products load, no duplicates, no missing products",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_pagination_or_load_more(page, project):
    found = shop(page, project)
    goto(page, found["url"])
    lazy_scroll(page)
    first = [card_key(card) for card in read_cards(page)]
    start = page.url.split("#")[0]
    control = pager_next(page)
    more = None if control else more_control(page)
    if control is None and more is None:
        pytest.skip("The listing has no pagination or load more control")

    if more:
        assert click_selector(page, more["sel"]), "The load more control could not be clicked."
        pause(page)
        lazy_scroll(page)
        keys = [card_key(card) for card in read_cards(page)]
        assert len(keys) > len(first), (
            f"Load more did not add products: {len(first)} were shown before and {len(keys)} after."
        )
        missing = [key for key in first if key not in keys]
        assert not missing, f"Load more removed {len(missing)} product(s) that were shown before, for example {missing[:3]}."
        return

    response = goto(page, control["href"])
    assert ok(response), f"The next page returned HTTP {response.status if response else 'no response'}."
    lazy_scroll(page)
    keys = [card_key(card) for card in read_cards(page)]
    assert page.url.split("#")[0] != start, f"The next page link {control['href']} led back to the same page."
    assert keys, f"The next page {page.url} shows no products."
    repeated = sorted(set(keys) & set(first))
    assert not repeated, (
        f"The next page repeats {len(repeated)} of its {len(keys)} products from the first page, for example {repeated[:3]}."
    )


@pytest.mark.tid(
    "PRD-08",
    title="Search with no matching result (if search available)",
    expected="No-results message shown, no error or blank page",
    priority="P2",
    prod=True,
    feature="cart",
)
@readable
def test_search_without_match(page, project):
    found = shop(page, project)
    term = "zzqxjv9881qa"

    run_search(page, found, term)
    cards = read_cards(page)
    text = body_text(page)

    assert not failures(page), f"A server error occurred while searching: {failures(page)}."
    assert not LEAK_TEXT.search(text), "Searching for a nonsense word shows an error page."
    assert not any(term in card["title"] for card in cards), "A product matched a nonsense search word."
    assert not cards or NO_RESULTS.search(text), (
        f"Searching for a nonsense word still shows {len(cards)} product(s) and no no-results message."
    )
    assert text.strip(), "Searching for a nonsense word shows a blank page."


@pytest.mark.tid(
    "PRD-09",
    title="Product variants or options selection (if available)",
    expected="Selected option and its price are carried to the cart",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_variant_selection(page, project):
    found = shop(page, project)
    cards = [card for card in distinct(sellable(found)) if detail_target(card, found)][:3]
    if not cards:
        pytest.skip("Products have no detail page to select options on")

    chosen = None
    for card in cards:
        if not ok(goto(page, detail_target(card, found))):
            continue
        groups = evaluate(page, VARIANT_JS, None, []) or []
        if groups:
            chosen = (card, groups)
            break
    if not chosen:
        pytest.skip("No product offers variants or options")

    card, groups = chosen
    labels = []
    for group in groups:
        option = group["options"][1]
        if group["kind"] == "select":
            page.locator(group["sel"]).first.select_option(value=option["value"])
        else:
            click_selector(page, option["sel"])
        labels.append(option_label(option["text"]))
        pause(page)

    info = read_detail(page, card["title"])
    control = add_control_on_page(page, project)
    assert control, f"The product page for '{card['title']}' has no add to cart control after choosing options."
    evidence = press_and_verify(page, project, card, control["sel"], control["kind"], 0)
    skip_if_direct(page)
    assert evidence, f"Adding '{card['title']}' with options gave no sign of success. {trace_text(page)}"
    cart = open_cart(page, project)
    require_rows(page, found, cart, card, evidence)
    row = find_row(cart, card["title"])
    assert row is not None, (
        f"'{card['title']}' was added but is not listed on the cart page {cart['url']}. Cart lines: {names(cart['rows'])}."
    )

    assert any(label and label in norm(row["text"]) for label in labels), (
        f"The cart line does not show the chosen options {labels}. Cart line text: {row['text'][:200]}"
    )
    if info["price"] is not None:
        assert has_amount(row["amounts"], info["price"]), (
            f"The cart shows {', '.join(fmt_amounts(row['amounts']))} but the price after choosing options was {info['price']}."
        )


@pytest.mark.tid(
    "PRD-10",
    title="Invalid or removed product URL",
    expected="Proper 404 page shown, no 500 error or stack trace",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_invalid_product_url(page, project):
    found = shop(page, project)
    targets = [detail_target(card, found) for card in found["cards"]]
    targets = [target for target in targets if target]
    if not targets:
        pytest.skip("Products have no detail page URL to alter")
    url = broken_url(targets[0])
    if not url:
        pytest.skip("Product URL has no part that can be altered")

    response = goto(page, url)
    text = body_text(page)

    assert response is not None, f"The invalid product URL {url} gave no response."
    assert response.status < 500, f"The invalid product URL {url} caused a server error (HTTP {response.status})."
    assert not LEAK_TEXT.search(text), (
        f"The invalid product URL {url} exposes an error or stack trace. Page text: {text[:300]}"
    )
    assert response.status in (404, 410) or NOT_FOUND_TEXT.search(text), (
        f"The invalid product URL {url} did not show a not-found page; it returned HTTP {response.status}."
    )