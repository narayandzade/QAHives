import logging

from tests.helpers.ai.agent import run_goal
from tests.helpers.ai.config import load_settings
from tests.helpers.ai.goals import add_to_cart, find_listing, open_checkout, reach_card_form
from tests.helpers.checkout import find_card_fields
from tests.helpers.shop import lazy_scroll, path_of, read_cards

log = logging.getLogger("qa.ai")
ATTEMPTED = set()


def report(outcome):
    log.info("AI goal success=%s calls=%s reason=%s", outcome.success, outcome.calls, outcome.reason)
    for line in outcome.steps:
        log.info("  %s", line)


def run(page, goal):
    if not load_settings().ready:
        return None
    outcome = run_goal(page, goal)
    report(outcome)
    return outcome


def recover_listing(page, project):
    key = project.base_url
    if key in ATTEMPTED:
        return None
    ATTEMPTED.add(key)
    outcome = run(page, find_listing())
    if not outcome or not outcome.success:
        return None
    lazy_scroll(page)
    cards = read_cards(page)
    if not cards:
        return None
    url = page.url.split("#")[0]
    return {"url": url, "path": path_of(url), "cards": cards}


def recover_add(page, project, card):
    outcome = run(page, add_to_cart(project, card["title"]))
    return "the AI agent added the product" if outcome and outcome.success else None


def recover_checkout(page, project):
    outcome = run(page, open_checkout(project))
    return bool(outcome and outcome.success)


def recover_card_form(page, project):
    outcome = run(page, reach_card_form(project))
    if not outcome or not outcome.success:
        return {}
    fields = find_card_fields(page)
    return fields if "number" in fields else {}