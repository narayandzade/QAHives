import pytest

from tests.helpers.checkout import (
    BAD_CARD_NUMBER,
    EMAIL_INVALID_JS,
    EMAIL_MESSAGE,
    EXPIRED_EXPIRY,
    INVALID_JS,
    REJECT,
    SUCCESS_TEXT,
    clear_billing,
    fill_billing,
    find_card_fields,
    frames_lines,
    order_number,
    pay_with,
    prepare_checkout,
    press_pay,
    reach_payment,
    read_fields,
    wait_outcome,
    where,
)
from tests.helpers.shop import (
    LEAK_TEXT,
    TOL,
    amounts_in,
    badge,
    body_text,
    console_failure,
    evaluate,
    failures,
    find_row,
    grand,
    open_cart,
    raw_text,
    read_totals,
    readable,
    server_console,
    settle,
    similar,
    track,
    watch_console,
)


@pytest.mark.tid(
    "CHK-01",
    title="Open checkout from cart",
    expected="Checkout page loads with billing or card fields, a price, no server error",
    priority="P0",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_page_opens(page, project):
    console_errors = watch_console(page, project)

    prepare_checkout(page, project)
    text = body_text(page)

    serious = server_console(console_errors)
    assert not serious, console_failure("checkout page", serious)
    assert not failures(page), f"The checkout page triggered a server error: {failures(page)}."
    assert not LEAK_TEXT.search(text), f"An error page was shown at checkout. Page text: {text[:300]}"
    assert amounts_in(text), f"The checkout page shows no price or total. {where(page)}"


@pytest.mark.tid(
    "CHK-02",
    title="Order summary matches the cart",
    expected="Product name shown and checkout total not lower than the cart total",
    priority="P0",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_summary_matches_cart(page, project):
    context = prepare_checkout(page, project)
    cart = context["cart"]
    if cart is None:
        pytest.skip("The site has no readable cart page (Buy now, popup or drawer cart), so there is no cart to compare")
    card = context["card"]
    row = find_row(cart, card["title"])
    title = row["title"] if row else card["title"]
    text = raw_text(page)

    assert similar(title, body_text(page)), f"The product '{title}' is not shown in the checkout summary. {where(page)}"
    subtotal, total = read_totals(text)
    shown = total if total is not None else subtotal
    assert shown is not None, f"The checkout page shows no total or subtotal. {where(page)}"
    cart_total = grand(cart)
    if cart_total is not None:
        assert shown >= cart_total - TOL, f"The checkout total {shown} is lower than the cart total {cart_total}."


@pytest.mark.tid(
    "CHK-03",
    title="Empty required checkout fields",
    expected="Field-level validation shown, order not placed",
    priority="P0",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_empty_required_fields(page, project):
    prepare_checkout(page, project)
    clear_billing(page)
    baseline = frames_lines(page)

    assert press_pay(page), f"No place order or continue control was found at checkout. {where(page)}"
    page.wait_for_timeout(2000)
    lines = frames_lines(page)
    fresh = " ".join(sorted(lines - baseline))

    assert not (SUCCESS_TEXT.search(" ".join(lines)) and not find_card_fields(page)), (
        f"The empty checkout form looks accepted. {where(page)}"
    )
    shown = evaluate(page, INVALID_JS, None, 0) > 0 or REJECT.search(fresh)
    assert shown, f"Submitting the empty checkout form showed no field-level validation. {where(page)}"


@pytest.mark.tid(
    "CHK-04",
    title="Invalid email at checkout",
    expected="Email rejected with a message, order not placed",
    priority="P1",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_invalid_email(page, project):
    prepare_checkout(page, project)
    email = next((field for field in read_fields(page) if field["kind"] == "email"), None)
    if not email:
        pytest.skip("The checkout page has no email field")
    fill_billing(page, {"email": "not-an-email"})
    baseline = frames_lines(page)

    assert press_pay(page), f"No place order or continue control was found at checkout. {where(page)}"
    page.wait_for_timeout(2000)
    lines = frames_lines(page)
    fresh = " ".join(sorted(lines - baseline))

    assert not (SUCCESS_TEXT.search(" ".join(lines)) and not find_card_fields(page)), (
        f"The order was accepted with the email 'not-an-email'. {where(page)}"
    )
    invalid = evaluate(page, EMAIL_INVALID_JS, email["sel"], False)
    assert invalid or EMAIL_MESSAGE.search(fresh), (
        f"The email 'not-an-email' was not rejected with an email message. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-05",
    title="Card payment form shown",
    expected="Card number, expiry and CVV fields available for the Citigate gateway",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_card_form_shown(page, project):
    context = reach_payment(page, project)
    fields = context["fields"]
    text = body_text(page)

    assert not LEAK_TEXT.search(text), f"An error page was shown on the payment step. {where(page)}"
    assert "number" in fields, "The card number field is missing."
    assert "expiry" in fields or ("month" in fields and "year" in fields), "The card expiry field is missing."
    assert "cvv" in fields, "The card CVV field is missing."


@pytest.mark.tid(
    "CHK-06",
    title="Invalid card number",
    expected="Payment declined or rejected with a message, no order created",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_invalid_card_number(page, project):
    _, (status, text) = pay_with(page, project, number=BAD_CARD_NUMBER)

    assert status != "success", f"An order was confirmed with the invalid card number {BAD_CARD_NUMBER}. {where(page)}"
    assert status == "declined", (
        f"No decline or validation message was shown for the invalid card number {BAD_CARD_NUMBER}. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-07",
    title="Expired card",
    expected="Payment rejected with a message, no order created",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_expired_card(page, project):
    _, (status, text) = pay_with(page, project, expiry=EXPIRED_EXPIRY)

    assert status != "success", f"An order was confirmed with the expired date {EXPIRED_EXPIRY}. {where(page)}"
    assert status == "declined", (
        f"No decline or validation message was shown for the expired date {EXPIRED_EXPIRY}. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-08",
    title="Empty card fields",
    expected="Validation shown, no payment taken",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_empty_card_fields(page, project):
    reach_payment(page, project)
    baseline = frames_lines(page)

    assert press_pay(page), f"No pay control was found on the payment step. {where(page)}"
    status, text = wait_outcome(page, baseline, 15)

    assert status != "success", f"An order was confirmed with empty card fields. {where(page)}"
    assert status == "declined" or evaluate(page, INVALID_JS, None, 0) > 0, (
        f"Submitting empty card fields showed no validation. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-09",
    title="Successful payment with the Citigate test card",
    expected="Order confirmed with an order number, no server error",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_success(page, project):
    _, (status, text) = pay_with(page, project)

    assert not failures(page), f"A server error occurred during payment: {failures(page)}."
    assert status == "success", f"The payment with the Citigate test card was not completed (status {status}). {where(page)}"
    assert order_number(text), f"The confirmation page shows no order number. {where(page)}"


@pytest.mark.tid(
    "CHK-10",
    title="Confirmation shows the ordered product and total",
    expected="Product name and an amount not lower than the product price shown",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_confirmation_content(page, project):
    context, (status, text) = pay_with(page, project)
    card = context["card"]

    assert status == "success", f"The payment was not completed (status {status}), so the confirmation cannot be checked. {where(page)}"
    assert similar(card["title"], text), f"The product '{card['title']}' is not shown on the confirmation page. {where(page)}"
    assert any(amount >= card["price"] - TOL for amount in amounts_in(text)), (
        f"The confirmation page shows no amount of at least the product price {card['price']}. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-11",
    title="Cart emptied after successful order",
    expected="Cart has no items and the counter shows 0",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_cart_empty_after_order(page, project):
    _, (status, text) = pay_with(page, project)

    assert status == "success", f"The payment was not completed (status {status}), so the cart cannot be checked. {where(page)}"
    cart = open_cart(page, project)
    assert not cart["rows"], f"The cart still holds items after the order was placed: {[row['title'] for row in cart['rows']]}."
    counter = badge(page)
    assert counter in (None, 0), f"The cart counter shows {counter} after the order was placed; expected 0."


@pytest.mark.tid(
    "CHK-12",
    title="Reload confirmation page",
    expected="No second payment request, no error page, same order number",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_confirmation_reload_safe(page, project):
    _, (status, text) = pay_with(page, project)

    assert status == "success", f"The payment was not completed (status {status}), so the reload cannot be checked. {where(page)}"
    number = order_number(text)
    log = track(page)
    mark = len(log)
    try:
        page.reload(wait_until="domcontentloaded", timeout=100000)
    except Exception:
        pass
    settle(page)

    posts = [f"{method} {url}" for method, url in log[mark:] if method == "POST"]
    after = body_text(page)
    assert not posts, f"Reloading the confirmation page sent a new request: {posts[:3]}."
    assert not LEAK_TEXT.search(after), f"Reloading the confirmation page shows an error. {where(page)}"
    if number:
        again = order_number(after)
        assert again in (None, number), f"The order number changed after a reload ({number} -> {again})."