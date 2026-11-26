"""Auto-discover page paths, form selectors, captcha and the shop flow of a site and store them in the DB.

    python -m app.services.discover <slug>                dry run
    python -m app.services.discover <slug> --save         write to DB
    python -m app.services.discover <slug> --save --reset clear old discovered values first
    python -m app.services.discover --all --save          every active project

config["locked"] lists keys never overwritten, e.g. "paths.login", "selectors.login_submit".
A locked path is visited first and its best form is trusted for that page kind.
discover_site() returns paths, selectors, captcha, flow and notes for the sync service.
The shop flow (product, cart, checkout, payment) is read-only and never submits an order.
"""
import json
import os
import re
import sys
import time
from collections import deque
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from pydantic import ValidationError
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models.project import Project
from app.schemas.site import DEFAULT_TEST_EMAIL, DEFAULT_TEST_PASSWORD, CaptchaKeys
from app.services.discover_flow import discover_flow

BUDGET_SECONDS = 150
PAGE_TIMEOUT = 25000
MAX_PAGES = 16
MAX_CLICKS = 6
BLOCK = {"image", "media", "font"}

KEYWORDS = {
    "login": ["login", "log in", "sign in", "signin"],
    "register": ["register", "registration", "sign up", "signup", "create account", "create an account"],
    "forgot": ["forgot", "reset", "lost password"],
    "contact": [
        "contact", "get in touch", "reach us", "enquiry", "inquiry", "write to us", "talk to us",
        "let's talk", "lets talk", "hire us", "get a quote", "request a quote", "free consultation",
    ],
    "cart": ["cart", "basket"],
}
REQUIRED = ("login", "register", "forgot", "contact")
FALLBACK = {
    "login": ["/login", "/users/login", "/signin", "/auth/login", "/account/login"],
    "register": ["/register", "/users/registration", "/users/register", "/users/signup", "/signup", "/auth/register"],
    "forgot": ["/forgot-password", "/password/reset", "/users/password/reset", "/forgot"],
    "contact": [
        "/contact", "/contact-us", "/contactus", "/contact_us", "/contacts", "/get-in-touch",
        "/enquiry", "/inquiry", "/reach-us", "/support", "/about/contact",
    ],
    "cart": ["/cart", "/basket", "/shopping-cart"],
}
NAME_FIELDS = {"name", "first_name", "last_name", "firstname", "lastname", "fname", "lname", "full_name", "fullname"}
TEST_KEYS = {"6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI", "10000000-ffff-ffff-ffff-000000000001"}
TRIGGER_NODES = 'a[href^="#"], a[href^="javascript:"], button, [data-bs-toggle], [data-toggle], [role=button]'

INSPECT_JS = r'''() => {
  const CLICK = 'button, input[type=submit], input[type=image], input[type=button], a.btn, a[class*=button], [role=button]';
  const CAPTCHA = /captcha|turnstile/i;
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const esc = s => CSS.escape(s);
  const uniq = s => { try { return document.querySelectorAll(s).length === 1; } catch (e) { return false; } };
  const attr = (el, a) => (el && el.getAttribute(a)) || '';
  const detect = root => {
    if (root.querySelector('.cf-turnstile, iframe[src*="challenges.cloudflare.com"], [name="cf-turnstile-response"]')) {
      const w = root.querySelector('.cf-turnstile');
      return {type: 'turnstile', sitekey: attr(w, 'data-sitekey'), invisible: attr(w, 'data-appearance') === 'interaction-only' || attr(w, 'data-size') === 'invisible'};
    }
    if (root.querySelector('.h-captcha, iframe[src*="hcaptcha.com"], [name="h-captcha-response"]')) {
      const w = root.querySelector('.h-captcha');
      return {type: 'hcaptcha', sitekey: attr(w, 'data-sitekey'), invisible: attr(w, 'data-size') === 'invisible'};
    }
    if (root.querySelector('.g-recaptcha, iframe[src*="google.com/recaptcha"], [name="g-recaptcha-response"]')) {
      const w = root.querySelector('.g-recaptcha');
      return {type: 'recaptcha-v2', sitekey: attr(w, 'data-sitekey'), invisible: attr(w, 'data-size') === 'invisible'};
    }
    return null;
  };
  const pageCaptcha = () => {
    const v3 = [...document.scripts].map(s => s.src || '').find(s => /recaptcha\/(api|enterprise)\.js\?.*render=(?!explicit)[\w-]{20,}/.test(s));
    if (v3) { const m = v3.match(/render=([\w-]+)/); return {type: 'recaptcha-v3', sitekey: m ? m[1] : '', invisible: true}; }
    return detect(document);
  };
  const cssPath = el => {
    const parts = [];
    while (el && el.nodeType === 1 && el !== document.body) {
      if (el.id && uniq('#' + esc(el.id))) { parts.unshift('#' + esc(el.id)); return parts.join(' > '); }
      let i = 1, s = el;
      while ((s = s.previousElementSibling)) { if (s.tagName === el.tagName) i++; }
      parts.unshift(el.tagName.toLowerCase() + ':nth-of-type(' + i + ')');
      el = el.parentElement;
    }
    return 'body > ' + parts.join(' > ');
  };
  const formSel = f => {
    const c = [];
    if (f.id) c.push('form#' + esc(f.id));
    const a = f.getAttribute('action');
    if (a) c.push('form[action="' + a + '"]');
    const n = f.getAttribute('name');
    if (n) c.push('form[name="' + n + '"]');
    for (const s of c) { if (uniq(s)) return s; }
    return cssPath(f);
  };
  const elSel = (el, scope) => {
    if (el.id && uniq('#' + esc(el.id))) return '#' + esc(el.id);
    const tag = el.tagName.toLowerCase();
    const name = el.getAttribute('name');
    if (name) { const s = (scope + ' ' + tag + '[name="' + name + '"]').trim(); if (uniq(s)) return s; }
    const type = el.getAttribute('type');
    const t = (scope + ' ' + tag + (type ? '[type="' + type + '"]' : '')).trim();
    if (uniq(t)) return t;
    return cssPath(el);
  };
  const isReset = e => (e.type || '').toLowerCase() === 'reset';
  const isSubmitLike = e => e.tagName === 'BUTTON'
    ? (e.getAttribute('type') || 'submit').toLowerCase() === 'submit'
    : ['submit', 'image'].includes((e.type || '').toLowerCase());
  const forms = [...document.forms].map((f, i) => {
    const fsel = formSel(f);
    const els = [...f.querySelectorAll('input,textarea,select')].filter(e =>
      e.type !== 'hidden' && !['submit', 'image', 'button', 'reset'].includes(e.type)
      && !CAPTCHA.test(e.name || '') && !CAPTCHA.test(e.id || '') && !/recaptcha|hcaptcha/i.test(e.name || ''));
    const fields = els.map(e => ({tag: e.tagName.toLowerCase(), type: e.type || '', name: e.name || '', id: e.id || '', sel: elSel(e, fsel)}));
    const last = els.length ? els[els.length - 1] : null;
    let sub = null;
    const inside = [...f.querySelectorAll(CLICK)].filter(e => isSubmitLike(e) && !isReset(e));
    if (inside.length) { sub = {el: inside[0], how: 'inside', scope: fsel}; }
    if (!sub && f.id) {
      const linked = [...document.querySelectorAll('[form="' + f.id + '"]')].filter(e => e.matches(CLICK) && isSubmitLike(e));
      if (linked.length) {
        const s = linked[0].tagName.toLowerCase() + '[form="' + f.id + '"]';
        sub = {el: linked[0], how: 'linked', scope: '', sel: uniq(s) ? s : null};
      }
    }
    if (!sub && last) {
      let box = f.parentElement;
      for (let up = 0; box && up < 5 && !sub; up++, box = box.parentElement) {
        const near = [...box.querySelectorAll(CLICK)].filter(e => !isReset(e) && vis(e)
          && (!e.closest('form') || e.closest('form') === f)
          && (last.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING));
        if (near.length) { sub = {el: near[0], how: 'near', scope: ''}; }
      }
    }
    const box = f.closest('.modal,[role=dialog]') || f;
    const hint = ((f.id || '') + ' ' + (f.className || '') + ' ' + (f.getAttribute('action') || '') + ' '
      + (box.textContent || '').replace(/\s+/g, ' ').slice(0, 300)).toLowerCase();
    return {
      index: i, sel: fsel, visible: vis(f), fields, hint,
      captcha: detect(f) || detect(box),
      submit: sub ? {sel: sub.sel || elSel(sub.el, sub.scope), how: sub.how} : null
    };
  });
  return {forms, captcha: pageCaptcha()};
}'''
LINKS_JS = r'''els => els.map(a => ({
  href: a.href,
  raw: (a.getAttribute('href') || '').trim().toLowerCase(),
  text: ((a.innerText || '') + ' ' + (a.getAttribute('title') || '') + ' ' + (a.getAttribute('aria-label') || '')).trim().toLowerCase()
}))'''
TRIGGER_JS = r'''({words, nodes}) => {
  const out = [];
  document.querySelectorAll(nodes).forEach((el, index) => {
    if (!(el.offsetWidth || el.offsetHeight || el.getClientRects().length) || el.closest('form')) return;
    const text = ((el.innerText || '') + ' ' + (el.getAttribute('title') || '') + ' ' + (el.getAttribute('aria-label') || '')).trim().toLowerCase();
    if (!text || text.length > 60) return;
    for (const kind of Object.keys(words)) {
      if (words[kind].some(w => text.includes(w))) { out.push({kind, index, text}); break; }
    }
  });
  return out;
}'''


def launch_options():
    path = os.environ.get("QA_BROWSER_PATH")
    if not path:
        return {}
    return {"executable_path": path, "args": os.environ.get("QA_BROWSER_ARGS", "--no-sandbox --disable-gpu").split()}


def build_hints(project):
    cfg = project.config or {}
    hints = {
        "env": project.env,
        "login_env": cfg.get("login_env") or {},
        "test_user": cfg.get("test_user") or {},
        "captcha_keys": {},
    }
    try:
        hints["captcha_keys"] = CaptchaKeys(**(cfg.get("captcha_keys") or {})).model_dump()
    except ValidationError:
        pass
    return hints


def credentials(hints):
    user = hints.get("test_user") or {}
    if user.get("email") and user.get("password"):
        return user["email"], user["password"]
    mapping = hints.get("login_env") or {}
    email = os.environ.get(mapping.get("email") or "QA_USER_EMAIL")
    password = os.environ.get(mapping.get("password") or "QA_USER_PASSWORD")
    if email and password:
        return email, password
    return DEFAULT_TEST_EMAIL, DEFAULT_TEST_PASSWORD


def key_notes(captcha, keys):
    out = []
    for kind, info in captcha.items():
        if info["test_key"]:
            continue
        if info["type"] == "recaptcha-v3":
            out.append(f"{kind}: reCAPTCHA v3 has no official test keys, use a staging-only bypass on the server")
            continue
        if info["type"] == "hcaptcha":
            name, wanted = "h_captcha_site", keys.get("h_captcha_site")
        elif info["type"] == "recaptcha-v2":
            name, wanted = "g_captcha_site", keys.get("g_captcha_site")
        else:
            continue
        if wanted and info["sitekey"] != wanted:
            out.append(f"{kind}: the page uses a different {info['type']} site key than {name}, put {name} and its secret on staging")
    return out


def rel(base, url):
    url = url.split("#")[0].split("?")[0].rstrip("/")
    if not url.startswith(base):
        return None
    return url[len(base):] or "/"


def settle(page):
    try:
        page.wait_for_load_state("networkidle", timeout=4000)
    except Exception:
        pass
    try:
        page.wait_for_selector("form", state="attached", timeout=2500)
    except Exception:
        pass


def is_test_key(sitekey):
    return sitekey in TEST_KEYS or bool(re.match(r"^1x0{10,}", sitekey or ""))


def captcha_info(raw):
    if not raw:
        return None
    key = raw.get("sitekey") or ""
    return {"type": raw["type"], "sitekey": key, "invisible": bool(raw.get("invisible")), "test_key": is_test_key(key)}


def classify(form, low):
    fields = form["fields"]
    passwords = [x for x in fields if x["type"] == "password"]
    if any(x["tag"] == "textarea" for x in fields):
        return "contact"
    if len(passwords) >= 2 or any("confirm" in x["name"].lower() for x in fields):
        return "register"
    if len(passwords) == 1:
        if any(x["name"].lower() in NAME_FIELDS for x in fields):
            return "register"
        return "login"
    if any(x["type"] == "email" or "email" in x["name"].lower() for x in fields):
        if any(w in form["hint"] or w in low for w in ("forgot", "reset", "password")):
            return "forgot"
    return None


def locked_candidate(kind, forms):
    """On a path the user locked for this kind, trust the best matching form even if classify() disagrees."""
    has_email = lambda f: any("email" in (x["type"] + x["name"]).lower() for x in f["fields"])
    if kind in ("login", "register"):
        pool = [f for f in forms if any(x["type"] == "password" for x in f["fields"])]
    elif kind == "contact":
        pool = [f for f in forms if any(x["tag"] == "textarea" for x in f["fields"]) or has_email(f)]
    elif kind == "forgot":
        pool = [f for f in forms if has_email(f)]
    else:
        pool = []
    return max(pool, key=lambda f: (f["visible"], len(f["fields"])), default=None)


def solid(item):
    """A kind is settled only by a visible form on a locked or keyword-matching page, or one opened by a click."""
    form = item.get("form")
    if not form or not form["visible"]:
        return False
    score = item["score"]
    return bool(score[0] or score[2] or item.get("via") == "click")


def submit_sel(form):
    return form["submit"]["sel"] if form["submit"] else f"{form['sel']} [data-qa-submit]"


def build_selectors(kind, form):
    key = lambda x: (x["name"] + " " + x["id"]).lower()
    is_email = lambda x: x["type"] == "email" or "email" in key(x) or "user" in key(x)
    is_pass = lambda x: x["type"] == "password" and "confirm" not in key(x)
    is_first = lambda x: any(k in key(x) for k in ("first", "fname", "given"))
    is_last = lambda x: any(k in key(x) for k in ("last", "lname", "surname", "family"))
    is_full = lambda x: x["name"].lower() in ("name", "fullname", "full_name") and not is_first(x) and not is_last(x)
    pick = lambda pred: next((x for x in form["fields"] if pred(x)), None)
    out = {f"{kind}_form": form["sel"]}
    email = pick(is_email)
    if kind in ("register", "contact"):
        for label, pred in (("first_name", is_first), ("last_name", is_last), ("name", is_full)):
            x = pick(pred)
            if x:
                out[f"{kind}_{label}"] = x["sel"]
    if kind in ("login", "register"):
        password = pick(is_pass)
        if email:
            out[f"{kind}_email"] = email["sel"]
        if password:
            out[f"{kind}_password"] = password["sel"]
    elif kind == "forgot":
        if email:
            out["forgot_email"] = email["sel"]
    elif kind == "contact":
        message = pick(lambda x: x["tag"] == "textarea")
        if email:
            out["contact_email"] = email["sel"]
        if message:
            out["contact_message"] = message["sel"]
    out[f"{kind}_submit"] = submit_sel(form)
    return out


def sitemap_urls(ctx, base, kinds):
    parts = urlparse(base)
    roots = list(dict.fromkeys([base + "/sitemap.xml", f"{parts.scheme}://{parts.netloc}/sitemap.xml"]))
    needles = set()
    for kind in kinds:
        for word in KEYWORDS[kind]:
            needles.add(word.replace(" ", "-"))
            needles.add(word.replace(" ", ""))
    found, seen = [], set()

    def fetch(url, depth):
        if url in seen or len(seen) > 6:
            return
        seen.add(url)
        try:
            response = ctx.request.get(url, timeout=8000, max_redirects=3)
            if response.status >= 400:
                return
            text = response.text()
        except Exception:
            return
        for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", text):
            if loc.endswith(".xml") and depth < 1:
                fetch(loc, depth + 1)
            elif loc.startswith(base) and any(n in loc.lower() for n in needles) and loc not in found:
                found.append(loc)

    for root in roots:
        fetch(root, 0)
    return found[:6]


def probe(ctx, base, found, deadline):
    """Fast HTTP check of sitemap and common URLs for page kinds not settled yet."""
    wanted = [k for k in KEYWORDS if not (k in found and (solid(found[k]) or k == "cart"))]
    urls = [(u, "sitemap") for u in sitemap_urls(ctx, base, [k for k in wanted if k != "cart"])]
    for kind in wanted:
        for p in FALLBACK[kind]:
            if time.time() > deadline:
                return urls
            try:
                if ctx.request.get(base + p, timeout=8000, max_redirects=3).status < 400:
                    urls.append((base + p, "probe"))
                    break
            except Exception:
                pass
    return urls


def cart_exists(ctx, base, path):
    try:
        response = ctx.request.get(base + path, timeout=8000, max_redirects=3)
    except Exception:
        return False
    return response.status < 400 and rel(base, response.url) not in (None, "/")


def open_triggers(page, missing, state, deadline):
    """Click popup or drawer buttons that look like the missing page kinds and yield the forms they reveal."""
    try:
        triggers = page.evaluate(TRIGGER_JS, {"words": {k: KEYWORDS[k] for k in missing}, "nodes": TRIGGER_NODES})
    except Exception:
        return
    before = page.url.split("#")[0]
    for trigger in triggers[:3]:
        if state["clicks"] >= MAX_CLICKS or time.time() > deadline:
            return
        state["clicks"] += 1
        try:
            page.locator(TRIGGER_NODES).nth(trigger["index"]).click(timeout=2500)
            page.wait_for_timeout(700)
        except Exception:
            continue
        if page.url.split("#")[0] != before:
            try:
                page.goto(before, wait_until="domcontentloaded")
                settle(page)
            except Exception:
                return
            continue
        yield page.evaluate(INSPECT_JS)


def discover_site(base, locked_paths, hints=None):
    hints = hints or {}
    deadline = time.time() + BUDGET_SECONDS
    found, visited, notes = {}, set(), []
    state = {"clicks": 0}
    flow = {"paths": {}, "selectors": {}, "flow": {}, "notes": []}

    def note(text):
        if text not in notes:
            notes.append(text)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch_options())
        ctx = browser.new_context()
        ctx.route("**/*", lambda r: r.abort() if r.request.resource_type in BLOCK else r.continue_())
        page = ctx.new_page()
        page.set_default_timeout(PAGE_TIMEOUT)

        def consider(data, path, low, via):
            page_captcha = captcha_info(data["captcha"])
            forms = data["forms"]
            for form in forms:
                kind = classify(form, low)
                if not kind:
                    continue
                if kind in locked_paths and locked_paths[kind].rstrip("/") != path:
                    continue
                score = (via == "locked", "/users/" in low, any(w in low for w in KEYWORDS[kind]), via == "link", form["visible"])
                current = found.get(kind)
                if current is None or current["form"] is None or score > current["score"]:
                    own = captcha_info(form.get("captcha")) or (page_captcha if page_captcha and page_captcha["type"] == "recaptcha-v3" else None)
                    found[kind] = {"score": score, "path": path, "form": form, "captcha": own, "via": via}
            for kind, lp in locked_paths.items():
                if kind not in found and lp.rstrip("/") == path:
                    cand = locked_candidate(kind, forms)
                    if cand:
                        own = captcha_info(cand.get("captcha")) or (page_captcha if page_captcha and page_captcha["type"] == "recaptcha-v3" else None)
                        found[kind] = {"score": (True, True, True, True, True), "path": path, "form": cand, "captcha": own, "via": "locked"}
                    else:
                        note(f"locked path {lp} for {kind} has no usable form")

        queue = deque((base + p, "locked") for p in locked_paths.values())
        queue.append((base + "/", "home"))
        probed = False
        while time.time() < deadline and len(visited) < MAX_PAGES:
            if not queue:
                if probed:
                    break
                probed = True
                queue.extend(probe(ctx, base, found, deadline))
                continue
            url, via = queue.popleft()
            url = url.split("#")[0]
            if url in visited:
                continue
            visited.add(url)
            try:
                resp = page.goto(url, wait_until="domcontentloaded")
                settle(page)
            except Exception as exc:
                print("  skip", url, type(exc).__name__)
                continue
            if resp and resp.status >= 400:
                continue
            path = rel(base, page.url)
            if path is None:
                continue
            low = path.lower()
            for link in page.eval_on_selector_all("a[href]", LINKS_JS):
                raw = link["raw"]
                inert = raw in ("", "#") or raw.startswith(("#", "javascript:", "mailto:", "tel:"))
                blob = link["text"] + " " + raw
                for kind, words in KEYWORDS.items():
                    if kind in locked_paths or not any(w in blob for w in words):
                        continue
                    if inert:
                        if kind == "cart":
                            note("cart looks like a popup or drawer, it has no page of its own")
                        continue
                    link_path = rel(base, link["href"])
                    if link_path is None or link_path in ("/", path):
                        continue
                    if kind in ("cart", "contact") and kind not in found:
                        found[kind] = {"score": (False,) * 5, "path": link_path, "form": None, "captcha": None}
                    if kind != "cart":
                        queue.append((link["href"], "link"))
            consider(page.evaluate(INSPECT_JS), path, low, via)
            missing = [k for k in REQUIRED if k not in found or not solid(found[k])]
            if missing and state["clicks"] < MAX_CLICKS:
                for extra in open_triggers(page, missing, state, deadline):
                    consider(extra, path, low, "click")
            for kind in ("cart", "contact"):
                if kind in low and kind not in found and kind not in locked_paths:
                    found[kind] = {"score": (False,) * 5, "path": path, "form": None, "captcha": None}
            if all(k in found and solid(found[k]) for k in REQUIRED):
                break
        for kind in REQUIRED:
            item = found.get(kind)
            if item and item["form"] and not solid(item):
                note(f"{kind}: no dedicated page found, the form is on {item['path']} and may be hidden")

        login_item = found.get("login")
        login = None
        if login_item and login_item["form"]:
            login = {"path": login_item["path"], "selectors": build_selectors("login", login_item["form"])}
        try:
            flow = discover_flow(ctx, base, hints.get("env", "staging"), locked_paths, login, credentials(hints))
        except Exception as exc:
            note(f"shop: the flow scan failed, {type(exc).__name__}")
        for text in flow["notes"]:
            note(text)
        if flow["paths"].get("cart") and "cart" not in locked_paths:
            found["cart"] = {"score": (False,) * 5, "path": flow["paths"]["cart"], "form": None, "captcha": None, "via": "flow"}

        for kind in ("cart", "contact"):
            item = found.get(kind)
            if not item or item["form"] is not None or kind in locked_paths or item.get("via") == "flow":
                continue
            if kind == "contact":
                note(f"contact: {item['path']} was found but it has no form")
                del found[kind]
            elif not cart_exists(ctx, base, item["path"]):
                note(f"cart: {item['path']} is not a real page")
                del found[kind]
        browser.close()
    paths, selectors, captcha = {}, {}, {}
    for kind, item in found.items():
        paths[kind] = item["path"]
        info = item.get("captcha")
        if info:
            captcha[kind] = info
        if item["form"]:
            selectors.update(build_selectors(kind, item["form"]))
            how = item["form"]["submit"]["how"] if item["form"]["submit"] else "none (test shim)"
            tail = f"  captcha={info['type']} ({'test key' if info['test_key'] else 'live key'})" if info else ""
            print(f"  {kind}: {item['path']}  submit={how}{tail}")
        else:
            print(f"  {kind}: {item['path']}")
    for kind, path in flow["paths"].items():
        if kind not in locked_paths:
            paths[kind] = path
    selectors.update(flow["selectors"])
    for text in key_notes(captcha, hints.get("captcha_keys") or {}):
        note(text)
    if flow["flow"]:
        info = flow["flow"]
        print(
            f"  shop flow: {', '.join(flow['paths']) or 'nothing'}"
            f"  gateways={','.join(info.get('gateways') or []) or 'none'}  guest_checkout={info.get('guest_checkout')}"
        )
    for text in notes:
        print("  note:", text)
    return {"paths": paths, "selectors": selectors, "captcha": captcha, "flow": flow["flow"], "notes": notes}


def discover(base, locked_paths, hints=None):
    result = discover_site(base, locked_paths, hints)
    return result["paths"], result["selectors"]


def save(slug, paths, selectors, reset, flow=None):
    with SessionLocal() as db:
        p = db.scalar(select(Project).where(Project.slug == slug))
        cfg = dict(p.config or {})
        locked = set(cfg.get("locked", []))
        old_paths, old_sel = dict(cfg.get("paths") or {}), dict(cfg.get("selectors") or {})
        if reset:
            old_paths = {k: v for k, v in old_paths.items() if k == "home" or f"paths.{k}" in locked}
            old_sel = {k: v for k, v in old_sel.items() if f"selectors.{k}" in locked}
        cfg["paths"] = {**old_paths, **{k: v for k, v in paths.items() if f"paths.{k}" not in locked}}
        cfg["selectors"] = {**old_sel, **{k: v for k, v in selectors.items() if f"selectors.{k}" not in locked}}
        if flow:
            cfg["_flow"] = flow
        p.config = cfg
        db.commit()


def main():
    args = sys.argv[1:]
    do_save, reset = "--save" in args, "--reset" in args
    with SessionLocal() as db:
        if "--all" in args:
            projects = list(db.scalars(select(Project).where(Project.is_active.is_(True))))
        else:
            slugs = [a for a in args if not a.startswith("--")]
            projects = list(db.scalars(select(Project).where(Project.slug.in_(slugs))))
        targets = []
        for p in projects:
            cfg = p.config or {}
            locked = set(cfg.get("locked", []))
            lp = {k: v for k, v in (cfg.get("paths") or {}).items() if f"paths.{k}" in locked}
            targets.append((p.slug, p.base_url.rstrip("/"), lp, build_hints(p)))
    summary = {}
    for slug, base, locked_paths, hints in targets:
        print(f"\n== {slug} ({base})")
        try:
            result = discover_site(base, locked_paths, hints)
        except Exception as exc:
            print("  FAILED:", type(exc).__name__, exc)
            summary[slug] = "failed"
            continue
        paths, selectors = result["paths"], result["selectors"]
        missing = [k for k in REQUIRED if k not in paths and k not in locked_paths]
        summary[slug] = f"missing: {missing}" if missing else "ok"
        if len(targets) == 1:
            print("PATHS:", json.dumps(paths, indent=2))
            print("SELECTORS:", json.dumps(selectors, indent=2))
            print("FLOW:", json.dumps(result["flow"], indent=2))
        if do_save:
            save(slug, paths, selectors, reset, result["flow"])
    print("\nSUMMARY")
    for slug, status in summary.items():
        print(f"  {slug}: {status}")
    print("\nsaved to DB" if do_save else "\n(dry run, nothing saved. Add --save to write to the DB)")


if __name__ == "__main__":
    main()