from tests.helpers.ai.models import Goal
from tests.helpers.checkout import at_checkout, find_card_fields
from tests.helpers.shop import lazy_scroll, open_cart, read_cards, similar


def find_listing():
    def verify(page):
        lazy_scroll(page)
        return any(card["price"] is not None for card in read_cards(page))

    return Goal(
        name="find_listing",
        instruction=(
            "Navigate to the page that lists the site's products, courses, plans or packages together with their prices "
            "(a shop, catalogue, collection or pricing page). Use the main navigation. "
            "Call done when several items with prices are visible."
        ),
        verify=verify,
        max_steps=8,
    )


def add_to_cart(project, title):
    def verify(page):
        cart = open_cart(page, project)
        return any(similar(row["title"], title) for row in cart["rows"])

    return Goal(
        name="add_to_cart",
        instruction=(
            f"Add the item '{title}' to the shopping cart. Open its page if needed, choose any required option "
            "such as size, variant or plan (the first valid one), then press the add to cart control. "
            "Do not check out. Call done once the item is in the cart."
        ),
        verify=verify,
        max_steps=10,
    )


def open_checkout(project):
    def verify(page):
        return at_checkout(page)

    return Goal(
        name="open_checkout",
        instruction=(
            "The cart already contains an item. Open the cart if needed and continue to the checkout page that asks "
            "for billing, shipping or payment details. Log in with {{LOGIN_EMAIL}} and {{LOGIN_PASSWORD}} only if the "
            "site requires it. Do not place an order. Call done when the checkout form is visible."
        ),
        verify=verify,
        max_steps=10,
    )


def reach_card_form(project):
    def verify(page):
        return "number" in find_card_fields(page)

    return Goal(
        name="reach_card_form",
        instruction=(
            "You are on the checkout. Fill every required billing and shipping field using the placeholders "
            "(EMAIL, PHONE, FIRST_NAME, LAST_NAME, FULL_NAME, ADDRESS, ADDRESS2, CITY, STATE, ZIP, COUNTRY), "
            "tick required terms checkboxes, choose the credit or debit card payment method, and continue through "
            "any steps until a card number input is visible. Never type card details and never press the final "
            "pay or place order button. Call done when the card number input is visible."
        ),
        verify=verify,
        max_steps=20,
    )