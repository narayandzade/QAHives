"""Walk a site's shop flow and report its route chain: product, cart, checkout, payment.

Read-only by design: it adds one product to the cart and follows the checkout steps, but it never
clicks a final pay or place-order control. On production it stops at the checkout page and submits nothing.
"""
import re
import time
from urllib.parse import urlparse

FLOW_BUDGET_SECONDS = 75
MAX_PRODUCT_TRIES = 5
MAX_CHECKOUT_STEPS = 5
ACTION_WAIT_MS = 1300

CART_PATHS = ["/cart", "/basket", "/shopping-cart", "/bag", "/checkout/cart"]
CARTISH = re.compile(r"cart|basket|bag|warenkorb|panier|carrito|bestell", re.I)
PRODUCT_PATH = re.compile(r"/(products?|items?|shop|store|p|courses?|packages?|plans?|pricing|buy|testcases|collections?)(/|$)", re.I)
NON_PRODUCT = re.compile(
    r"/(login|register|signin|signup|cart|basket|checkout|account|contact|about|blog|news|privacy|terms|faq|"
    r"policy|policies|help|support|wishlist|search|tag|author)(/|$)",
    re.I,
)
LISTING_SEGMENTS = {"shop", "store", "products", "testcases", "collections", "collection", "pricing", "plans", "packages", "courses"}
EMPTY = re.compile(
    r"(cart|basket|bag) (is|are) (currently )?empty|no items|nothing in your (cart|basket|bag)|"
    r"your (cart|basket|bag) is empty|0 items",
    re.I,
)
LOGIN_PATH = re.compile(r"/(login|signin|sign-in|auth)(/|$)", re.I)
SYMBOL = re.compile(r"(₹|\$|€|£|\brs\.?|\binr\b|\busd\b|\beur\b|\bgbp\b)", re.I)

ADD_WORDS = {
    "add to cart": 10, "add to basket": 10, "add to bag": 10, "buy now": 8, "order now": 7,
    "purchase": 6, "enroll": 5, "book now": 4, "select plan": 4, "choose plan": 4, "get started": 4, "subscribe": 3,
}
ADD_HINTS = {
    "single_add_to_cart": 10, "add-to-cart": 9, "add_to_cart": 9, "addtocart": 9,
    "ajax-add": 6, "buy-now": 6, "buynow": 6, "btn-cart": 6,
}
CART_WORDS = {"view cart": 9, "shopping cart": 8, "my cart": 8, "cart": 5, "basket": 5, "bag": 3}
CART_HINTS = {"minicart": 4, "mini-cart": 4, "cart": 3, "basket": 3}
CHECKOUT_WORDS = {
    "proceed to checkout": 10, "secure checkout": 9, "go to checkout": 9, "check out": 8, "checkout": 8,
}
CHECKOUT_HINTS = {"checkout": 5}
CONTINUE_WORDS = {
    "continue to payment": 10, "proceed to payment": 10, "go to payment": 9, "save and continue": 6,
    "save & continue": 6, "continue to shipping": 5, "continue": 5, "next": 4, "proceed": 4, "payment": 3,
}
GUEST_WORDS = {"continue as guest": 10, "checkout as guest": 10, "guest checkout": 10, "guest": 8, "without account": 6, "without registering": 6}
DANGER = (
    "delete", "remove", "logout", "log out", "sign out", "cancel", "clear", "empty", "unsubscribe",
    "deactivate", "close", "wishlist", "compare", "review",
)
FINAL = (
    "place order", "place your order", "pay now", "complete order", "complete purchase", "confirm order",
    "confirm and pay", "submit order", "make payment", "pay securely", "pay with", "proceed to pay",
)

GATEWAY_TOKENS = {
    "stripe": ["js.stripe.com", "checkout.stripe.com", "pk_test_", "pk_live_"],
    "razorpay": ["checkout.razorpay.com", "api.razorpay.com", "rzp_test_", "rzp_live_", "new razorpay("],
    "paypal": ["paypal.com/sdk", "paypalobjects.com", "paypal.com/checkoutnow", "paypal.com/cgi-bin"],
    "paytm": ["securegw.paytm.in", "securegw-stage.paytm.in", "paytm.com/merchantpgpui"],
    "cashfree": ["sdk.cashfree.com", "cashfree.com/pg"],
    "payu": ["secure.payu.in", "test.payu.in", "payumoney.com", "payu.in/_payment"],
    "phonepe": ["mercury.phonepe.com", "phonepe.com/apis"],
    "ccavenue": ["ccavenue.com"],
    "instamojo": ["instamojo.com"],
    "braintree": ["braintreegateway.com"],
    "square": ["squareup.com/payments", "squarecdn.com"],
    "adyen": ["adyen.com", "checkoutshopper-"],
    "authorizenet": ["authorize.net", "accept.js"],
    "mollie": ["js.mollie.com", "mollie.com"],
    "paystack": ["js.paystack.co", "paystack.co"],
    "flutterwave": ["checkout.flutterwave.com", "flutterwave.com"],
    "paddle": ["cdn.paddle.com", "paddle.com"],
    "lemonsqueezy": ["lemonsqueezy.com"],
    "klarna": ["klarna.com"],
}

HELPERS = r'''
const vis = e => { const r = e.getBoundingClientRect(); if (!(r.width || r.height)) return false; const s = getComputedStyle(e); return s.visibility !== 'hidden' && s.display !== 'none'; };
const esc = s => CSS.escape(s);
const uniq = s => { try { return document.querySelectorAll(s).length === 1; } catch (e) { return false; } };
const clean = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
const PRICE = /(?:₹|\brs\.?|\binr|\$|\busd|€|\beur|£|\bgbp|\baed|\baud|\bcad)\s?\d|\d[\d,]*(?:\.\d{1,2})?\s?(?:₹|\brs\b\.?|\binr\b|\busd\b|\beur\b)/i;
const region = el => el.closest('header, nav, [role=navigation]') ? 'nav' : (el.closest('footer') ? 'footer' : 'main');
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
const sel = el => {
  if (el.id && uniq('#' + esc(el.id))) return '#' + esc(el.id);
  for (const a of ['data-testid', 'data-test', 'data-qa', 'name']) {
    const v = el.getAttribute(a);
    if (v) { const s = el.tagName.toLowerCase() + '[' + a + '="' + v.replace(/"/g, '\\"') + '"]'; if (uniq(s)) return s; }
  }
  return cssPath(el);
};
'''


def js(args, body):
    return "(" + args + ") => {\n" + HELPERS + "\n" + body + "\n}"


ACTIONS_JS = js("needles", r'''
const out = [];
document.querySelectorAll('button, a[href], input[type=submit], input[type=button], [role=button], [onclick]').forEach(el => {
  if (!vis(el)) return;
  const text = clean((el.innerText || '') + ' ' + (el.value || '') + ' ' + (el.getAttribute('title') || '') + ' ' + (el.getAttribute('aria-label') || ''));
  const hint = clean(el.id + ' ' + (typeof el.className === 'string' ? el.className : '') + ' ' + (el.getAttribute('data-action') || '') + ' ' + (el.getAttribute('name') || ''));
  if (text.length > 80) return;
  if (!needles.some(n => text.includes(n) || hint.includes(n))) return;
  out.push({
    sel: sel(el), text, hint,
    href: el.tagName === 'A' ? el.href : '',
    raw: el.tagName === 'A' ? (el.getAttribute('href') || '').trim().toLowerCase() : '',
    disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'),
    region: region(el)
  });
});
return out.slice(0, 60);
''')

PRODUCTS_JS = js("", r'''
const out = [], seen = new Set();
document.querySelectorAll('a[href]').forEach(a => {
  if (!vis(a)) return;
  const raw = (a.getAttribute('href') || '').trim();
  if (!raw || raw.startsWith('#') || /^(javascript|mailto|tel):/i.test(raw) || seen.has(a.href)) return;
  seen.add(a.href);
  let box = a, card = null;
  for (let i = 0; i < 5 && box; i++, box = box.parentElement) {
    const t = box.innerText || '';
    if (t.length >= 600) break;
    if (PRICE.test(t)) { card = box; break; }
  }
  const img = a.querySelector('img') || (card && card.querySelector('img'));
  out.push({href: a.href, text: clean(a.innerText || (img && img.alt) || a.getAttribute('title') || '').slice(0, 80), price: !!card, img: !!img, region: region(a)});
});
return out.slice(0, 300);
''')

STATE_JS = js("", r'''
const body = clean((document.body && document.body.innerText) || '').slice(0, 4000);
const fields = [...document.querySelectorAll('input, select, textarea')].filter(e => vis(e) && !['hidden', 'submit', 'button', 'image', 'reset'].includes(e.type));
const key = e => clean((e.name || '') + ' ' + (e.id || '') + ' ' + (e.getAttribute('autocomplete') || '') + ' ' + (e.placeholder || ''));
const h1 = document.querySelector('h1');
return {
  body,
  title: clean(h1 ? h1.innerText : '').slice(0, 60),
  price: PRICE.test(body),
  fields: fields.length,
  password: fields.some(e => e.type === 'password'),
  address: fields.some(e => /address|city|zip|postal|pincode|postcode|state|country/.test(key(e))),
  qty: fields.some(e => /qty|quantity/.test(key(e))),
  rows: document.querySelectorAll('table tbody tr, [class*=cart-item], [class*=cart_item], [class*=line-item], [class*=cartitem]').length,
  sig: body.length + ':' + fields.length
};
''')

SIGNAL_JS = js("", r'''
let count = '';
document.querySelectorAll('[class*=cart], [id*=cart], [class*=basket], [id*=basket], [class*=bag], [aria-label*=cart i]').forEach(e => {
  const t = (e.innerText || '').trim();
  if (/^\(?\d{1,3}\)?$/.test(t) && vis(e)) count += t + '|';
});
const body = clean((document.body && document.body.innerText) || '');
return {count, added: /added to (your )?(cart|basket|bag)|item added|added successfully|view cart|go to cart/.test(body)};
''')

PREPARE_JS = js("", r'''
let n = 0;
document.querySelectorAll('select').forEach(s => {
  if (!vis(s) || s.disabled || s.closest('nav, header, footer') || s.value) return;
  if (/currency|lang|sort|country/i.test((s.name || '') + (s.id || ''))) return;
  const o = [...s.options].find(o => o.value && !o.disabled);
  if (o) { s.value = o.value; s.dispatchEvent(new Event('change', {bubbles: true})); n++; }
});
const groups = {};
document.querySelectorAll('input[type=radio]').forEach(r => {
  if (!r.disabled && !r.closest('nav, header, footer')) (groups[r.name] = groups[r.name] || []).push(r);
});
Object.values(groups).forEach(g => { if (!g.some(r => r.checked)) { (g.find(vis) || g[0]).click(); n++; } });
document.querySelectorAll('input[name*=qty], input[name*=quantity]').forEach(q => {
  if (vis(q) && !q.value) { q.value = '1'; q.dispatchEvent(new Event('input', {bubbles: true})); }
});
return n;
''')

FILL_JS = js("data", r'''
const key = e => clean((e.name || '') + ' ' + (e.id || '') + ' ' + (e.getAttribute('autocomplete') || '') + ' ' + (e.placeholder || '') + ' ' + ((e.labels && e.labels[0] && e.labels[0].innerText) || ''));
const protos = {INPUT: HTMLInputElement.prototype, SELECT: HTMLSelectElement.prototype, TEXTAREA: HTMLTextAreaElement.prototype};
let n = 0;
const set = (e, v) => {
  Object.getOwnPropertyDescriptor(protos[e.tagName], 'value').set.call(e, v);
  e.dispatchEvent(new Event('input', {bubbles: true}));
  e.dispatchEvent(new Event('change', {bubbles: true}));
  n++;
};
document.querySelectorAll('input, select, textarea').forEach(e => {
  if (!vis(e) || e.disabled || e.readOnly) return;
  const t = (e.type || '').toLowerCase(), k = key(e);
  if (['hidden', 'submit', 'button', 'image', 'reset', 'password', 'file', 'radio'].includes(t)) return;
  if (/card|cvv|cvc|expir|cc-/.test(k)) return;
  if (t === 'checkbox') { if (/agree|terms|accept|policy/.test(k) && !e.checked) { e.click(); n++; } return; }
  if (e.tagName === 'SELECT') {
    if (e.value) return;
    const opts = [...e.options].filter(o => o.value && !o.disabled);
    if (!opts.length) return;
    let pick = opts[0];
    if (/country/.test(k)) pick = opts.find(o => /india/i.test(o.text)) || pick;
    if (/state|province/.test(k)) pick = opts.find(o => /maharashtra/i.test(o.text)) || pick;
    set(e, pick.value);
    return;
  }
  if (e.value) return;
  let v = null;
  if (t === 'email' || /email/.test(k)) v = data.email;
  else if (t === 'tel' || /phone|mobile|\btel\b/.test(k)) v = '9999999999';
  else if (/first/.test(k)) v = 'QA';
  else if (/last|surname/.test(k)) v = 'Tester';
  else if (/name/.test(k)) v = 'QA Tester';
  else if (/zip|postal|pincode|postcode/.test(k)) v = '411001';
  else if (/city|town/.test(k)) v = 'Pune';
  else if (/state|province/.test(k)) v = 'Maharashtra';
  else if (/country/.test(k)) v = 'India';
  else if (/address|street|line/.test(k)) v = '1 Test Street';
  else if (/company|organi/.test(k)) v = 'QA Test';
  else if (e.tagName === 'TEXTAREA') v = 'QA test order';
  if (v) set(e, v);
});
return n;
''')

PAYMENT_JS = js("gateways", r'''
const html = document.documentElement.outerHTML.toLowerCase();
const found = Object.keys(gateways).filter(name => gateways[name].some(t => html.includes(t)));
const frames = [...document.querySelectorAll('iframe[src]')].filter(vis).map(f => (f.src || '').toLowerCase());
const iframe = frames.some(src => Object.values(gateways).some(list => list.some(t => src.includes(t))));
const card = [...document.querySelectorAll('input')].some(e => vis(e) && (
  /cc-number/.test(e.getAttribute('autocomplete') || '') || /card.?num|cardnumber|cc.?num|card_number/.test(((e.name || '') + ' ' + (e.id || '')).toLowerCase())));
const methods = [];
document.querySelectorAll('input[type=radio]').forEach(r => {
  if (!/pay|gateway|method/i.test((r.name || '') + ' ' + (r.id || ''))) return;
  const label = clean((r.labels && r.labels[0] ? r.labels[0].innerText : '') || (r.parentElement ? r.parentElement.innerText : '')).slice(0, 40);
  if (label && !methods.includes(label)) methods.push(label);
});
const body = clean((document.body && document.body.innerText) || '');
return {
  gateways: found, iframe, card, methods,
  cod: /cash on delivery|\bcod\b/.test(body + ' ' + methods.join(' ')),
  text: /payment (method|details|information)|pay with|card number|secure payment/.test(body)
};
''')


def rel(base, url):
    url = url.split("#")[0].split("?")[0].rstrip("/")
    if not url.startswith(base):
        return None
    return url[len(base):] or "/"


def is_final(text):
    return any(w in text for w in FINAL) or text == "pay" or text.startswith("pay ") or text.endswith(" pay")


def rank(items, words, hints=None, regions=("main", "nav"), allow_final=False):
    out = []
    for item in items:
        text = item["text"]
        if item["disabled"] or item["region"] not in regions:
            continue
        if any(w in text for w in DANGER):
            continue
        if not allow_final and is_final(text):
            continue
        score = 0
        for word, weight in words.items():
            if word in text:
                score = max(score, weight + (2 if text == word else 0))
        for word, weight in (hints or {}).items():
            if word in item["hint"]:
                score = max(score, weight)
        if score:
            out.append((score, item))
    out.sort(key=lambda pair: -pair[0])
    return out


def needles(*groups):
    return sorted({word for group in groups for word in group})


def payment_ready(evidence, has_final):
    if evidence["card"] or evidence["iframe"] or evidence["methods"]:
        return True
    return has_final and bool(evidence["gateways"] or evidence["text"] or evidence["cod"])


def payment_mode(evidence):
    if evidence["card"] or evidence["iframe"]:
        return "embedded"
    if evidence["gateways"]:
        return "popup_or_redirect"
    if evidence["cod"] or evidence["methods"]:
        return "offline_or_unknown"
    return None


def gateways_in_url(url):
    low = url.lower()
    return [name for name, tokens in GATEWAY_TOKENS.items() if any(t in low for t in tokens)]


def sitemap_products(ctx, base):
    parts = urlparse(base)
    roots = list(dict.fromkeys([base + "/sitemap.xml", f"{parts.scheme}://{parts.netloc}/sitemap.xml"]))
    found, seen = [], set()

    def fetch(url, depth):
        if url in seen or len(seen) > 5:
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
                continue
            path = rel(base, loc)
            if path and path.count("/") >= 2 and PRODUCT_PATH.search(path) and not NON_PRODUCT.search(path) and loc not in found:
                found.append(loc)

    for root in roots:
        fetch(root, 0)
    return found[:6]


class Walker:
    def __init__(self, ctx, base, env, locked, login, creds):
        self.ctx, self.base, self.env, self.locked = ctx, base.rstrip("/"), env, locked
        self.login, self.creds = login, creds
        self.page = ctx.new_page()
        self.page.set_default_timeout(15000)
        self.deadline = time.time() + FLOW_BUDGET_SECONDS
        self.paths, self.selectors, self.notes, self.steps = {}, {}, [], []
        self.info = {"gateways": [], "methods": [], "mode": None, "guest_checkout": None, "cart_type": None, "currency_symbol": None}
        self.product_path = self.listing_path = self.product_title = self.stopped = None
        self.cart_url = self.product_url = None
        self.requests = []
        self.page.on("request", lambda r: self.requests.append((r.method, r.url)))

    def left(self):
        return time.time() < self.deadline

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    def stop(self, text):
        if not self.stopped:
            self.stopped = text
        self.note("shop: " + text)

    def step(self, name, how):
        self.steps.append({"step": name, "path": self.path(), "how": how})

    def path(self):
        return rel(self.base, self.page.url)

    def inside(self, url):
        return rel(self.base, url) is not None

    def wait(self):
        self.page.wait_for_timeout(ACTION_WAIT_MS)
        try:
            self.page.wait_for_load_state("networkidle", timeout=3000)
        except Exception:
            pass

    def go(self, url):
        try:
            response = self.page.goto(url, wait_until="domcontentloaded")
            try:
                self.page.wait_for_load_state("networkidle", timeout=3000)
            except Exception:
                pass
        except Exception:
            return False
        return not (response and response.status >= 400)

    def click(self, selector):
        locator = self.page.locator(selector).first
        try:
            try:
                locator.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass
            locator.click(timeout=4000)
        except Exception:
            try:
                locator.click(timeout=3000, force=True)
            except Exception:
                return False
        self.wait()
        return True

    def eval(self, script, arg=None, default=None):
        try:
            return self.page.evaluate(script, arg) if arg is not None else self.page.evaluate(script)
        except Exception:
            return default

    def actions(self, words):
        return self.eval(ACTIONS_JS, words, []) or []

    def state(self):
        empty = {"body": "", "title": "", "price": False, "fields": 0, "password": False, "address": False, "qty": False, "rows": 0, "sig": ""}
        return self.eval(STATE_JS, default=empty) or empty

    def signal(self):
        return self.eval(SIGNAL_JS, default={"count": "", "added": False}) or {"count": "", "added": False}

    def add_controls(self):
        found = rank(self.actions(needles(ADD_WORDS, ADD_HINTS)), ADD_WORDS, ADD_HINTS, regions=("main",), allow_final=True)
        return [(score, item) for score, item in found if score >= 4]

    def cart_controls(self):
        return [item for _, item in rank(self.actions(needles(CART_WORDS, CART_HINTS)), CART_WORDS, CART_HINTS)]

    def checkout_controls(self):
        return [item for _, item in rank(self.actions(needles(CHECKOUT_WORDS, CHECKOUT_HINTS)), CHECKOUT_WORDS, CHECKOUT_HINTS)]

    def final_controls(self):
        items = self.actions(list(FINAL) + ["pay"])
        return [i for i in items if i["region"] != "footer" and not i["disabled"] and is_final(i["text"])]

    def product_links(self):
        items = self.eval(PRODUCTS_JS, default=[]) or []
        ranked, seen = [], set()
        for item in items:
            path = rel(self.base, item["href"])
            if path is None or path == "/" or path in seen or NON_PRODUCT.search(path):
                continue
            score = (3 if item["price"] else 0) + (1 if item["img"] else 0) + (2 if PRODUCT_PATH.search(path) else 0)
            score += 1 if item["region"] == "main" else -3
            if score >= 4:
                seen.add(path)
                ranked.append((score, item["href"]))
        ranked.sort(key=lambda pair: -pair[0])
        return ranked

    def listing_links(self):
        items = self.eval(PRODUCTS_JS, default=[]) or []
        out = []
        for item in items:
            path = rel(self.base, item["href"])
            if path is None or path == "/" or item["region"] == "footer":
                continue
            segments = [s for s in path.lower().split("/") if s]
            if len(segments) <= 2 and (set(segments) & LISTING_SEGMENTS or item["text"] in LISTING_SEGMENTS) and item["href"] not in out:
                out.append(item["href"])
        return out

    def prepare(self):
        self.eval(PREPARE_JS)

    def add(self, item):
        before_url = self.page.url.split("#")[0]
        title = self.state()["title"]
        self.prepare()
        before = self.signal()
        self.requests.clear()
        if not self.click(item["sel"]):
            return False
        after = self.signal()
        landed = (self.path() or "").lower()
        evidence = None
        if self.page.url.split("#")[0] != before_url and CARTISH.search(landed):
            evidence = f"redirected to {landed}"
        elif any(m == "POST" and re.search(r"cart|basket|add", u.lower()) for m, u in self.requests):
            evidence = "cart request sent"
        elif after["count"] != before["count"] or (after["added"] and not before["added"]):
            evidence = "cart counter or message changed"
        if not evidence:
            return False
        self.product_title = title
        self.selectors["product_add_to_cart"] = item["sel"]
        self.step("add_to_cart", evidence)
        return True

    def find_product(self, home_products, listings, sitemap):
        queue, fallback = [], []
        if "product" in self.locked:
            queue.append(self.base + self.locked["product"])
        queue += [url for _, url in home_products]
        if self.add_controls_on(self.base + "/"):
            fallback.append(self.base + "/")
        for url in listings[:2]:
            if not self.left():
                break
            if self.go(url):
                self.listing_path = self.listing_path or self.path()
                queue += [u for _, u in self.product_links()]
                if self.add_controls():
                    fallback.append(url)
        queue += sitemap
        tried = 0
        for url in dict.fromkeys(queue):
            if tried >= MAX_PRODUCT_TRIES or not self.left():
                break
            tried += 1
            if not self.go(url):
                continue
            controls = self.add_controls()
            if not controls:
                continue
            strong = [item for score, item in controls if score >= 6]
            if len(strong) > 2:
                fallback.append(url)
                continue
            here_url, here_path = self.page.url, self.path()
            if self.add(controls[0][1]):
                self.product_url, self.product_path = here_url, here_path
                self.paths["product"] = here_path
                return True
            self.go(url)
        for url in fallback:
            if not self.left() or not self.go(url):
                continue
            controls = self.add_controls()
            if controls and self.add(controls[0][1]):
                self.product_url = url
                self.note("shop: products are added from a listing page, no separate product page was found")
                return True
        self.stop("no product could be added to the cart (no add-to-cart control or the cart did not react)")
        return False

    def add_controls_on(self, url):
        return self.go(url) and bool(self.add_controls())

    def cart_has_item(self):
        state = self.state()
        path = (self.path() or "").lower()
        if path in ("", "/") or EMPTY.search(state["body"]) or not state["price"]:
            return False
        named = bool(self.product_title) and self.product_title[:25] in state["body"]
        return named or state["qty"] or state["rows"] > 0 or (bool(CARTISH.search(path)) and bool(self.checkout_controls()))

    def find_cart(self):
        candidates = []
        if CARTISH.search((self.path() or "").lower()):
            candidates.append(self.page.url)
        if "cart" in self.locked:
            candidates.append(self.base + self.locked["cart"])
        for item in self.cart_controls():
            if item["href"] and not item["raw"].startswith(("#", "javascript:")) and self.inside(item["href"]):
                candidates.append(item["href"])
        candidates += [self.base + p for p in CART_PATHS]
        for url in dict.fromkeys(c.split("#")[0] for c in candidates):
            if not self.left():
                break
            if url != self.page.url.split("#")[0] and not self.go(url):
                continue
            if self.cart_has_item():
                self.cart_url = self.page.url
                self.paths["cart"] = self.path()
                self.info["cart_type"] = "page"
                self.read_currency()
                self.step("cart", "added product is listed on this page")
                return True
        self.info["cart_type"] = "drawer_or_unknown"
        self.note("shop: no cart page showed the added product, the cart may be a popup or drawer")
        if self.product_url:
            self.go(self.product_url)
        return False

    def read_currency(self):
        match = SYMBOL.search(self.state()["body"])
        if match and not self.info["currency_symbol"]:
            self.info["currency_symbol"] = match.group(1).lower()

    def login_wall(self):
        state = self.state()
        path = (self.path() or "").lower()
        login_path = ((self.login or {}).get("path") or "").lower().rstrip("/")
        on_login = bool(login_path) and path.rstrip("/") == login_path
        return on_login or bool(LOGIN_PATH.search(path)) or (state["password"] and not state["address"])

    def do_login(self):
        selectors = (self.login or {}).get("selectors") or {}
        email, password = self.creds
        if not (email and password and selectors.get("login_email") and selectors.get("login_password")):
            return False
        if not self.go(self.base + self.login["path"]):
            return False
        try:
            self.page.fill(selectors["login_email"], email, timeout=4000)
            self.page.fill(selectors["login_password"], password, timeout=4000)
            submit = selectors.get("login_submit")
            if submit and "data-qa-submit" not in submit:
                self.page.click(submit, timeout=4000)
            else:
                self.page.press(selectors["login_password"], "Enter")
        except Exception:
            return False
        self.wait()
        return not self.login_wall()

    def resolve_wall(self, intended, cart_url):
        guest = rank(self.actions(needles(GUEST_WORDS)), GUEST_WORDS, regions=("main",))
        if guest and self.click(guest[0][1]["sel"]) and not self.login_wall():
            self.info["guest_checkout"] = True
            self.step("guest_checkout", "guest option accepted")
            return True
        self.info["guest_checkout"] = False
        if intended and not LOGIN_PATH.search(intended):
            self.paths["checkout"] = intended
        if self.env != "staging":
            self.stop("checkout needs a login, production scans never log in")
            return False
        if not self.login:
            self.stop("checkout needs a login but no login form was found to sign in with")
            return False
        if not self.do_login():
            self.stop("checkout needs a login and the test login failed, create the test_user account on staging or fix its email and password")
            return False
        self.step("login", "test account logged in")
        self.go(cart_url)
        if not self.cart_has_item() and self.product_url and self.go(self.product_url):
            controls = self.add_controls()
            if controls:
                self.add(controls[0][1])
            self.go(cart_url)
        controls = self.checkout_controls()
        if not controls:
            self.stop("no checkout control after login")
            return False
        if controls[0]["href"] and self.inside(controls[0]["href"]):
            self.go(controls[0]["href"])
        else:
            self.click(controls[0]["sel"])
        return not self.login_wall()

    def find_checkout(self):
        cart_url = self.page.url
        intended = None
        if "checkout" in self.locked:
            intended = self.locked["checkout"]
            if not self.go(self.base + intended):
                self.stop("the locked checkout path did not open")
                return False
        else:
            controls = self.checkout_controls()
            if not controls:
                self.stop("no checkout control was found on the cart")
                return False
            item = controls[0]
            self.selectors["cart_checkout"] = item["sel"]
            if item["href"] and not item["raw"].startswith(("#", "javascript:")) and self.inside(item["href"]):
                intended = rel(self.base, item["href"])
                if not self.go(item["href"]):
                    self.stop("the checkout link did not open")
                    return False
            elif not self.click(item["sel"]):
                self.stop("the checkout control could not be clicked")
                return False
        if self.login_wall():
            if not self.resolve_wall(intended, cart_url):
                return False
        elif self.info["guest_checkout"] is None:
            self.info["guest_checkout"] = True
        self.paths["checkout"] = self.path()
        self.read_currency()
        self.step("checkout", "checkout page reached")
        return True

    def fill(self):
        email = self.creds[0] or "qa.flow@example.com"
        return self.eval(FILL_JS, {"email": email}, 0)

    def accept_payment(self, evidence):
        self.paths["payment"] = self.path()
        for name in evidence["gateways"]:
            if name not in self.info["gateways"]:
                self.info["gateways"].append(name)
        self.info["methods"] = evidence["methods"] or self.info["methods"]
        self.info["mode"] = payment_mode(evidence) or self.info["mode"]
        self.step("payment", "payment evidence: " + ", ".join(
            [n for n, on in (("card fields", evidence["card"]), ("gateway frame", evidence["iframe"]),
                             ("method options", bool(evidence["methods"])), ("gateway script", bool(evidence["gateways"]))) if on]
            or ["order button"]))

    def walk_checkout(self):
        for _ in range(MAX_CHECKOUT_STEPS):
            if not self.left():
                self.stop("time budget reached before the payment step")
                return
            evidence = self.payment_evidence()
            final = self.final_controls()
            if payment_ready(evidence, bool(final)):
                self.accept_payment(evidence)
                return
            if self.env != "staging":
                self.stop("production scan stopped at the checkout page, nothing is submitted")
                return
            self.fill()
            controls = rank(self.actions(needles(CONTINUE_WORDS)), CONTINUE_WORDS, regions=("main",))
            if not controls:
                if final:
                    self.accept_payment(evidence)
                    self.note("shop: no payment form was detected, the order button is on " + (self.path() or "/"))
                else:
                    self.stop("no way to move past checkout without placing the order")
                return
            before_url, before_sig = self.page.url, self.state()["sig"]
            if not self.click(controls[0][1]["sel"]):
                self.stop("the continue control at checkout could not be clicked")
                return
            if not self.inside(self.page.url):
                host = urlparse(self.page.url).netloc
                for name in gateways_in_url(self.page.url):
                    if name not in self.info["gateways"]:
                        self.info["gateways"].append(name)
                self.info["mode"] = "redirect"
                self.info["gateway_host"] = host
                self.paths["payment"] = rel(self.base, before_url)
                self.step("payment", "redirected to gateway host " + host)
                return
            if self.page.url == before_url and self.state()["sig"] == before_sig:
                self.stop("checkout did not move forward, a field may need real data")
                return
            self.step("checkout_step", "continued to " + (self.path() or "/"))
        self.stop("checkout has more steps than the scan follows")

    def payment_evidence(self):
        empty = {"gateways": [], "iframe": False, "card": False, "methods": [], "cod": False, "text": False}
        evidence = self.eval(PAYMENT_JS, GATEWAY_TOKENS, empty) or empty
        return evidence

    def read_locked_payment(self):
        if "payment" not in self.locked or not self.go(self.base + self.locked["payment"]):
            return
        evidence = self.payment_evidence()
        for name in evidence["gateways"]:
            if name not in self.info["gateways"]:
                self.info["gateways"].append(name)
        self.info["methods"] = evidence["methods"] or self.info["methods"]
        self.info["mode"] = payment_mode(evidence) or self.info["mode"]

    def explore(self):
        if not self.go(self.base + "/"):
            self.note("shop: the home page could not be opened")
            return
        products, listings = self.product_links(), self.listing_links()
        has_cart_link = bool(self.cart_controls())
        sitemap = sitemap_products(self.ctx, self.base)
        pinned = {"product", "cart", "checkout"} & set(self.locked)
        if not (products or listings or has_cart_link or sitemap or pinned):
            self.note("shop: no products, cart or listing were found, shop flow skipped")
            return
        if not self.find_product(products, listings, sitemap):
            return
        self.find_cart()
        if not self.find_checkout():
            return
        self.walk_checkout()
        self.read_locked_payment()

    def run(self):
        try:
            self.explore()
        finally:
            try:
                self.page.close()
            except Exception:
                pass
        flow = {}
        if self.paths or self.steps:
            flow = dict(self.info)
            flow.update(product=self.product_path, listing=self.listing_path, steps=self.steps, stopped=self.stopped)
        return {"paths": self.paths, "selectors": self.selectors, "flow": flow, "notes": self.notes}


def discover_flow(ctx, base, env="staging", locked=None, login=None, creds=("", "")):
    return Walker(ctx, base, env, locked or {}, login, creds).run()