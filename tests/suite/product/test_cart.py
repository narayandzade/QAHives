import os
import re
from decimal import Decimal

import pytest

from tests.helpers.shop import (
    ACTIONS_JS,
    ALREADY,
    CHECKOUT_HINTS,
    CHECKOUT_PATH,
    CHECKOUT_WEIGHTS,
    COUPON_ERROR,
    COUPON_JS,
    EMPTY,
    INVALID_QUANTITIES,
    PREPARE_JS,
    TOL,
    add_control_on_page,
    add_or_fail,
    add_product,
    apply_coupon,
    badge,
    body_text,
    change_and_confirm,
    click_selector,
    confirm_removal,
    detail_target,
    evaluate,
    failures,
    find_row,
    fmt_amounts,
    goto,
    grand,
    has_amount,
    names,
    needles,
    ok,
    open_cart,
    path_of,
    pause,
    pick,
    project_path,
    quantity_issue,
    rank_actions,
    read_cart,
    readable,
    reopen,
    require_rows,
    reset_session,
    row_prices,
    same,
    saved_selector,
    set_quantity,
    shop,
    sign_in,
    similar,
    skip_if_direct,
    snapshot,
    trace_text,
    track,
    units,
)


@pytest.mark.tid(
    "CRT-01",
    title="Add product to cart",
    expected="Success feedback shown, cart count and total update",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_add_product_to_cart(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    counter = badge(page)
    cart = open_cart(page, project)

    require_rows(page, found, cart, card, evidence)
    row = find_row(cart, card["title"])
    assert row is not None, (
        f"'{card['title']}' was added but is not listed on the cart page {cart['url']}. Cart lines: {names(cart['rows'])}."
    )
    if counter is not None:
        assert counter in (1, units(cart)), f"The cart counter shows {counter} after adding one product; expected 1."
    total = grand(cart)
    if total is not None and card["price"] is not None:
        assert total >= card["price"] - TOL, (
            f"The cart total is {total}, which is lower than the product price {card['price']}."
        )


@pytest.mark.tid(
    "CRT-02",
    title="Cart shows the added item correctly",
    expected="Name, image, unit price, quantity and line total match what was added",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_cart_shows_added_item(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    cart = open_cart(page, project)
    require_rows(page, found, cart, card, evidence)
    row = find_row(cart, card["title"])
    assert row is not None, (
        f"'{card['title']}' was added but is not listed on the cart page {cart['url']}. Cart lines: {names(cart['rows'])}."
    )

    unit, line = row_prices(row)
    assert (row["qty_n"] or 1) == 1, f"The cart quantity is {row['qty']} after adding one unit; expected 1."
    if card["price"] is not None:
        assert has_amount(row["amounts"], card["price"]) or any(has_amount(row["amounts"], value) for value in card["amounts"]), (
            f"The cart line shows {fmt_amounts(row['amounts'])} but the listing price is {card['price']}."
        )
    assert unit is not None, f"The cart line for '{card['title']}' shows no price."
    assert same(line, unit * Decimal(row["qty_n"] or 1)), (
        f"The line total {line} does not equal the unit price {unit} x quantity {row['qty_n'] or 1}."
    )
    if card["img"]:
        assert row["img"], f"The cart line for '{card['title']}' shows no product image, although the listing shows one."


@pytest.mark.tid(
    "CRT-03",
    title="Change product quantity in cart",
    expected="Line total, cart total and cart count recalculate",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_change_quantity(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    cart = open_cart(page, project)
    require_rows(page, found, cart, card, evidence)
    row = find_row(cart, card["title"])
    assert row is not None, (
        f"'{card['title']}' was added but is not listed on the cart page {cart['url']}. Cart lines: {names(cart['rows'])}."
    )
    if not row["qty_sel"] and not row["plus_sel"]:
        pytest.skip("Cart has no quantity control")

    unit, _ = row_prices(row)
    assert unit is not None, f"The cart line for '{card['title']}' shows no price, so the new line total cannot be checked."
    before_total = grand(cart)
    fresh, updated = change_and_confirm(page, project, cart, row, 2)

    assert updated is not None, f"The cart line for '{card['title']}' disappeared after the quantity was changed to 2."
    if updated["qty"]:
        assert updated["qty_n"] == 2, f"The quantity field shows {updated['qty']} after it was changed to 2."
    assert any(abs(amount - unit * 2) <= TOL for amount in updated["amounts"]), (
        f"The line total did not become {unit * 2} after changing the quantity to 2. "
        f"Amounts shown on the line: {fmt_amounts(updated['amounts'])}."
    )
    after_total = grand(fresh)
    if before_total is not None and after_total is not None:
        assert after_total > before_total, (
            f"The cart total did not increase after raising the quantity ({before_total} -> {after_total})."
        )
    if fresh["subtotal"] is not None:
        lines = [row_prices(item)[1] for item in fresh["rows"]]
        assert all(line is not None for line in lines), "A cart line shows no price, so the subtotal cannot be checked."
        assert same(fresh["subtotal"], sum(lines)), (
            f"The subtotal {fresh['subtotal']} does not equal the sum of the line totals {sum(lines)}."
        )


@pytest.mark.tid(
    "CRT-04",
    title="Remove product from cart",
    expected="Item removed, cart count and total update",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_remove_product(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    cart = open_cart(page, project)
    require_rows(page, found, cart, card, evidence)
    row = find_row(cart, card["title"])
    assert row is not None, (
        f"'{card['title']}' was added but is not listed on the cart page {cart['url']}. Cart lines: {names(cart['rows'])}."
    )
    if not row["remove_sel"]:
        pytest.skip("Cart has no remove control")

    before_total = grand(cart)
    assert click_selector(page, row["remove_sel"]), "The remove control in the cart could not be clicked."
    pause(page)
    confirm_removal(page)

    fresh = read_cart(page)
    gone = fresh["empty"] or not any(similar(item["title"], row["title"]) for item in fresh["rows"])
    if not gone:
        fresh = reopen(page, project, cart)
        gone = fresh["empty"] or not any(similar(item["title"], row["title"]) for item in fresh["rows"])
    assert gone, f"'{card['title']}' is still in the cart after it was removed. Cart lines: {names(fresh['rows'])}."
    after_total = grand(fresh)
    if before_total is not None and after_total is not None and fresh["rows"]:
        assert after_total < before_total, (
            f"The cart total did not drop after removing an item ({before_total} -> {after_total})."
        )
    if not fresh["rows"] and after_total is not None:
        assert after_total == 0, f"The cart is empty but still shows a total of {after_total}."
    counter = badge(page)
    if counter is not None and not fresh["rows"]:
        assert counter == 0, f"The cart counter shows {counter} after the only item was removed; expected 0."


@pytest.mark.tid(
    "CRT-05",
    title="Empty cart state",
    expected="Empty cart message shown, checkout not possible",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_empty_cart_state(page, project):
    track(page)
    cart = open_cart(page, project)
    assert not cart["rows"], f"A fresh session already has items in the cart: {names(cart['rows'])}."
    if not cart["empty"] and not cart["page"]:
        pytest.skip("No cart page or drawer could be opened")
    assert cart["empty"], f"The empty cart shows no empty-cart message. Page text: {cart['body'][:300]}"

    items = evaluate(page, ACTIONS_JS, needles(CHECKOUT_WEIGHTS, CHECKOUT_HINTS), []) or []
    controls = rank_actions(items, CHECKOUT_WEIGHTS, CHECKOUT_HINTS)
    if controls:
        click_selector(page, controls[0]["sel"])
        pause(page)
        text = body_text(page)
        reached = bool(re.search(r"checkout|payment", path_of(page.url), re.IGNORECASE))
        assert not reached or EMPTY.search(text), f"Checkout opened ({page.url}) although the cart is empty."


@pytest.mark.tid(
    "CRT-06",
    title="Coupon valid and invalid (if available)",
    expected="Valid coupon discounts the total, invalid coupon rejected with a message",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_coupon(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    cart = open_cart(page, project)
    require_rows(page, found, cart, card, evidence)
    controls = evaluate(page, COUPON_JS, None, None)
    if not controls:
        pytest.skip("Cart has no coupon field")

    before_total = grand(cart)
    apply_coupon(page, controls, "QA-INVALID-CODE-0000")
    text = body_text(page)
    fresh = read_cart(page)
    assert COUPON_ERROR.search(text), (
        f"No rejection message was shown for an invalid coupon code. Page text: {text[:300]}"
    )
    if before_total is not None and grand(fresh) is not None:
        assert same(grand(fresh), before_total), (
            f"An invalid coupon code changed the cart total ({before_total} -> {grand(fresh)})."
        )

    code = os.getenv("QA_COUPON_CODE", "").strip()
    if code:
        controls = evaluate(page, COUPON_JS, None, None)
        assert controls, "The coupon field disappeared after an invalid code was applied."
        apply_coupon(page, controls, code)
        applied = read_cart(page)
        assert before_total is not None and grand(applied) is not None, (
            "The cart shows no total, so the coupon discount cannot be checked."
        )
        assert grand(applied) < before_total, (
            f"The valid coupon '{code}' did not reduce the total ({before_total} -> {grand(applied)})."
        )


@pytest.mark.tid(
    "CRT-07",
    title="Add the same product twice",
    expected="Quantity merges into one line, line total and cart total correct",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_add_same_product_twice(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    first = open_cart(page, project)
    require_rows(page, found, first, card, evidence)
    row = find_row(first, card["title"])
    assert row is not None, (
        f"'{card['title']}' was added but is not listed on the cart page {first['url']}. Cart lines: {names(first['rows'])}."
    )
    unit, _ = row_prices(row)
    assert unit is not None, f"The cart line for '{card['title']}' shows no price, so the merged total cannot be checked."

    evidence = add_product(page, project, found, card, baseline=units(first))
    skip_if_direct(page)
    if not evidence:
        if ALREADY.search(body_text(page)):
            pytest.skip("Product can only be added once per cart")
        pytest.fail(
            f"Adding '{card['title']}' a second time gave no sign of success. {trace_text(page)}"[:1600], pytrace=False
        )
    cart = open_cart(page, project)
    if len(cart["rows"]) == 1 and (cart["rows"][0]["qty_n"] or 1) == 1 and ALREADY.search(cart["body"]):
        pytest.skip("Product can only be added once per cart")

    assert len(cart["rows"]) == 1, (
        f"Adding the same product twice created {len(cart['rows'])} cart lines instead of one: {names(cart['rows'])}."
    )
    merged = cart["rows"][0]
    if merged["qty"]:
        assert merged["qty_n"] == 2, f"The quantity is {merged['qty']} after adding the same product twice; expected 2."
    assert any(abs(amount - unit * 2) <= TOL for amount in merged["amounts"]), (
        f"The line total did not become {unit * 2} after adding the product twice. "
        f"Amounts shown on the line: {fmt_amounts(merged['amounts'])}."
    )
    total = grand(cart)
    if total is not None:
        assert total >= unit * 2 - TOL, f"The cart total {total} is lower than two units of {unit}."


@pytest.mark.tid(
    "CRT-08",
    title="Add two different products",
    expected="Two separate lines shown, cart total equals the sum of line totals",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_add_two_different_products(page, project):
    found = shop(page, project)
    first, second = pick(found, count=2)

    add_or_fail(page, project, found, first)
    evidence = add_or_fail(page, project, found, second)
    cart = open_cart(page, project)

    assert len(cart["rows"]) == 2, (
        f"Two different products were added but the cart shows {len(cart['rows'])} line(s) instead of 2: "
        f"{names(cart['rows'])}. Cart page: {cart['url']}. Last add: {evidence}. {trace_text(page)}"
    )
    for card in (first, second):
        assert any(similar(row["title"], card["title"]) for row in cart["rows"]), (
            f"'{card['title']}' is missing from the cart. Cart lines: {names(cart['rows'])}."
        )
    lines = [row_prices(row)[1] for row in cart["rows"]]
    assert all(line is not None for line in lines), "A cart line shows no price, so the totals cannot be checked."
    expected = sum(lines)
    if cart["subtotal"] is not None:
        assert same(cart["subtotal"], expected), (
            f"The subtotal {cart['subtotal']} does not equal the sum of the line totals {expected}."
        )
    else:
        total = cart["total"]
        assert total is not None, "The cart shows no total."
        assert total >= expected - TOL, f"The cart total {total} is lower than the sum of the line totals {expected}."


@pytest.mark.tid(
    "CRT-09",
    title="Invalid quantity (zero, negative, decimal, text, above stock)",
    expected="Rejected or corrected with a message, cart total stays valid",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_invalid_quantity(page, project):
    found = shop(page, project)
    card = pick(found)[0]
    problems = []

    for index, value in enumerate(INVALID_QUANTITIES):
        if index:
            reset_session(page)
        track(page)
        page._qa_failed.clear()
        evidence = add_or_fail(page, project, found, card)
        cart = open_cart(page, project)
        require_rows(page, found, cart, card, evidence)
        row = find_row(cart, card["title"])
        assert row is not None, (
            f"'{card['title']}' was added but is not listed on the cart page {cart['url']}. Cart lines: {names(cart['rows'])}."
        )
        if not row["qty_sel"]:
            pytest.skip("Cart has no editable quantity field")

        set_quantity(page, row, value)
        text = body_text(page)
        failed = failures(page)
        fresh = reopen(page, project, cart)
        issue = quantity_issue(fresh, text, failed)
        if issue:
            problems.append(f"quantity {value!r}: {issue}")

    assert not problems, "Invalid quantities were not handled properly. " + "; ".join(problems)


@pytest.mark.tid(
    "CRT-10",
    title="Cart persists after refresh and navigation",
    expected="Items, quantities and totals unchanged after reload and moving between pages",
    priority="P0",
    prod=True,
    feature="cart",
)
@readable
def test_cart_persists(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    before = open_cart(page, project)
    require_rows(page, found, before, card, evidence)
    expected = snapshot(before)

    after = reopen(page, project, before)
    assert snapshot(after) == expected, (
        f"The cart changed after a reload. Before (item, quantity): {expected}. After: {snapshot(after)}."
    )
    if grand(before) is not None and grand(after) is not None:
        assert same(grand(before), grand(after)), (
            f"The cart total changed after a reload ({grand(before)} -> {grand(after)})."
        )

    goto(page, project.base_url.rstrip("/") + "/")
    goto(page, found["url"])
    away = open_cart(page, project)
    assert snapshot(away) == expected, (
        f"The cart changed after moving between pages. Before (item, quantity): {expected}. After: {snapshot(away)}."
    )


@pytest.mark.tid(
    "CRT-11",
    title="Cart count badge consistent across pages",
    expected="Header cart count matches cart contents on every page",
    priority="P1",
    prod=True,
    feature="cart",
)
@readable
def test_cart_counter_consistent(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card)
    cart = open_cart(page, project)
    require_rows(page, found, cart, card, evidence)

    pages = {"listing": found["url"], "home": project.base_url.rstrip("/") + "/"}
    target = detail_target(card, found)
    if target:
        pages["product"] = target
    if cart["page"]:
        pages["cart"] = cart["url"]

    values = {}
    for name, url in pages.items():
        goto(page, url)
        values[name] = badge(page)

    present = {name: value for name, value in values.items() if value is not None}
    if not present:
        pytest.skip("The site shows no cart counter")
    missing = [name for name, value in values.items() if value is None]
    assert not missing, f"The cart counter is missing on the {', '.join(missing)} page(s). Counters found: {values}."
    assert len(set(present.values())) == 1, f"The cart counter differs between pages: {values}."
    shown = next(iter(present.values()))
    assert shown in (units(cart), len(cart["rows"])), (
        f"The cart counter shows {shown} but the cart holds {units(cart)} unit(s) in {len(cart['rows'])} line(s)."
    )


@pytest.mark.tid(
    "CRT-12",
    title="Guest cart kept after login (if applicable)",
    expected="Items retained or merged with the account cart as per site rule",
    priority="P1",
    live="login",
    feature="cart",
)
@readable
def test_guest_cart_kept_after_login(page, project, credentials):
    login_path = project_path(project, "login")
    email_field = saved_selector(project, "login_email")
    password_field = saved_selector(project, "login_password")
    if not (login_path and email_field and password_field):
        pytest.skip("Login form is not configured for this project")
    found = shop(page, project)
    card = pick(found)[0]

    evidence = add_or_fail(page, project, found, card, guest=True)
    guest = open_cart(page, project)
    require_rows(page, found, guest, card, evidence)

    assert sign_in(page, project, credentials.email, credentials.password), (
        f"Login did not complete on {project.url('login')}; the browser is on {page.url}."
    )

    cart = open_cart(page, project)
    assert any(similar(row["title"], card["title"]) for row in cart["rows"]), (
        f"The guest cart item '{card['title']}' is missing after login. Cart lines: {names(cart['rows'])}."
    )


@pytest.mark.tid(
    "CRT-13",
    title="Rapid double-click on add to cart",
    expected="Only one unit added per intended click, no duplicate lines",
    priority="P2",
    prod=True,
    feature="cart",
)
@readable
def test_rapid_double_click_add(page, project):
    found = shop(page, project)
    card = pick(found)[0]

    if card["add"]:
        assert ok(goto(page, found["url"])), f"The listing page {found['url']} did not open."
        selector, kind = card["add"]["sel"], card["add"].get("kind", "cart")
    else:
        target = detail_target(card, found)
        assert target and ok(goto(page, target)), f"The product page for '{card['title']}' did not open."
        evaluate(page, PREPARE_JS)
        control = add_control_on_page(page, project)
        assert control, f"The product page {page.url} has no add to cart control."
        selector, kind = control["sel"], control["kind"]

    start = page.url.split("#")[0]
    locator = page.locator(selector).first
    try:
        locator.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        locator.dblclick(timeout=5000)
    except Exception:
        pytest.skip("Add to cart control could not be double-clicked")
    pause(page)

    after = page.url.split("#")[0]
    if kind == "buy" and after != start and CHECKOUT_PATH.search(path_of(after)):
        pytest.skip(f"Products are sold with Buy now and go straight to checkout ({after}), so there is no cart to test")

    cart = open_cart(page, project)
    require_rows(page, found, cart, card)
    assert len(cart["rows"]) == 1, (
        f"A double click created {len(cart['rows'])} cart lines instead of one: {names(cart['rows'])}."
    )
    quantity = cart["rows"][0]["qty_n"] or 1
    assert quantity <= 2, f"A double click added {quantity} units; expected at most 2."
    assert not failures(page), f"A server error occurred after the double click: {failures(page)}."