from tests.helpers.ai.placeholders import substitute
from tests.helpers.ai.safety import violation
from tests.helpers.shop import NAV_TIMEOUT, SET_QTY_JS, goto, lazy_scroll, ok, pause

SELECT_BY_TEXT_JS = r'''
(el, want) => {
  if (!el.options) return false;
  const clean = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const target = clean(want);
  const options = [...el.options].filter(o => !o.disabled && o.value !== '');
  const pick = options.find(o => clean(o.text) === target)
    || (target ? options.find(o => clean(o.text).includes(target)) : options[0]);
  if (!pick) return false;
  el.value = pick.value;
  el.dispatchEvent(new Event('input', {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true}));
  return true;
}
'''


def target(observation, element_id):
    frame = observation.frames[element_id]
    return frame, frame.locator(f'[data-qa-id="{element_id}"]').first


def do_click(page, observation, goal, args, element_id):
    _, locator = target(observation, element_id)
    try:
        locator.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        locator.click(timeout=5000)
    except Exception:
        locator.click(timeout=3000, force=True)
    return True


def do_fill(page, observation, goal, args, element_id):
    value, missing = substitute(str(args.get("value", "")), goal.allow_card)
    if missing:
        raise ValueError("unavailable placeholder " + ", ".join(missing))
    frame, locator = target(observation, element_id)
    try:
        locator.fill(value, timeout=4000)
    except Exception:
        frame.evaluate(SET_QTY_JS, {"sel": f'[data-qa-id="{element_id}"]', "value": value})
    return True


def do_select(page, observation, goal, args, element_id):
    _, locator = target(observation, element_id)
    return bool(locator.evaluate(SELECT_BY_TEXT_JS, str(args.get("value", ""))))


def do_check(page, observation, goal, args, element_id):
    _, locator = target(observation, element_id)
    try:
        locator.check(force=True, timeout=3000)
    except Exception:
        locator.click(timeout=3000, force=True)
    return True


def do_press_enter(page, observation, goal, args, element_id):
    _, locator = target(observation, element_id)
    locator.press("Enter", timeout=3000)
    return True


def do_scroll(page, observation, goal, args, element_id):
    page.evaluate("() => window.scrollBy(0, Math.round(window.innerHeight * 0.8))")
    lazy_scroll(page)
    return True


def do_goto(page, observation, goal, args, element_id):
    return ok(goto(page, str(args.get("url", ""))))


def do_back(page, observation, goal, args, element_id):
    page.go_back(wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    return True


def do_wait(page, observation, goal, args, element_id):
    page.wait_for_timeout(1500)
    return True


HANDLERS = {
    "click": do_click,
    "fill": do_fill,
    "select": do_select,
    "check": do_check,
    "press_enter": do_press_enter,
    "scroll": do_scroll,
    "goto": do_goto,
    "back": do_back,
    "wait": do_wait,
}
ACTIONS = tuple(HANDLERS)


def execute(page, observation, goal, args):
    kind = str(args.get("action", ""))
    if kind not in HANDLERS:
        return False, f"unsupported action {kind}"
    try:
        element_id = int(args.get("id"))
    except (TypeError, ValueError):
        element_id = None
    problem = violation(page, goal, args, observation.controls.get(element_id))
    if problem:
        return False, problem
    try:
        done = HANDLERS[kind](page, observation, goal, args, element_id)
    except Exception as error:
        return False, f"{type(error).__name__}: {str(error)[:80]}"
    if not done:
        return False, "action had no effect"
    pause(page)
    return True, "ok"