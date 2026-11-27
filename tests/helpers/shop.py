import functools
import json
import os
import re
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

try:
    from dotenv import load_dotenv

    load_dotenv(override=True)
except ImportError:
    pass

NAV_TIMEOUT = 100000
ACTION_WAIT_MS = 1300
ADD_POLL_STEPS = 18
ADD_POLL_MS = 250
TOL = Decimal("0.01")

CART_PATHS = ["/cart", "/basket", "/shopping-cart", "/bag", "/checkout/cart"]
LISTING_PATHS = ["/products", "/shop", "/store", "/collections/all", "/catalog", "/product", "/items", "/courses", "/packages", "/plans", "/pricing"]
LISTING_KEYS = ("listing", "products", "shop", "store", "catalog")

CONSOLE_NOISE = re.compile(
    r"favicon|tawk\.to|hcaptcha|recaptcha|gstatic|googletagmanager|google-analytics|doubleclick|facebook|fbcdn|hotjar|clarity\.ms|cloudflareinsights",
    re.IGNORECASE,
)
ERROR_TEXT = re.compile(
    r"whoops|server error|stack trace|sqlstate|traceback|fatal error|oops|something went wrong|page expired|method not allowed",
    re.IGNORECASE,
)
LEAK_TEXT = re.compile(
    r"whoops|stack trace|sqlstate|traceback|vendor/|fatal error|undefined (variable|index|offset)|syntax error|exception in",
    re.IGNORECASE,
)
NOT_FOUND_TEXT = re.compile(
    r"not found|404|doesn'?t exist|does not exist|no longer available|can'?t be found|couldn'?t find|page .{0,20}(missing|unavailable)",
    re.IGNORECASE,
)
NO_RESULTS = re.compile(
    r"no (products?|results?|items?|matches)|nothing (found|matched)|not found|\b0 (products?|results?|items?)|couldn'?t find|did not match",
    re.IGNORECASE,
)
EMPTY = re.compile(
    r"(cart|basket|bag) (is|are) (currently )?empty|no items|nothing in your (cart|basket|bag)|your (cart|basket|bag) is empty|0 items",
    re.IGNORECASE,
)
ADDED_TEXT = re.compile(
    r"(added|adding|put|moved)\s+(it\s+)?(to|in|into)\s+(your\s+|the\s+|my\s+)?(cart|basket|bag)"
    r"|(item|product|course|package|plan)s?\s+(was\s+|has\s+been\s+|is\s+)?added"
    r"|added successfully|successfully added|view cart|go to cart|continue shopping|proceed to checkout"
    r"|(cart|basket|bag)\s+(updated|has been updated)",
    re.IGNORECASE,
)
ALREADY = re.compile(r"already (in|added to|exists in) (your )?(cart|basket|bag)|only one|limited to 1|one per", re.IGNORECASE)
COUPON_ERROR = re.compile(
    r"invalid|not valid|expired|does not exist|doesn'?t exist|not found|incorrect|unknown|cannot be applied|can'?t be applied|not applicable|wrong|no such",
    re.IGNORECASE,
)
SERVER_ERROR = re.compile(r"\b5\d\d\b|server error", re.IGNORECASE)
BAD_NUMBER = re.compile(r"\b(nan|undefined|infinity)\b", re.IGNORECASE)
CART_PATH = re.compile(r"/(cart|basket|shopping-cart|bag|checkout)(/|$)|warenkorb|panier|carrito", re.IGNORECASE)
CHECKOUT_PATH = re.compile(r"/(checkout|payment|pay)(/|$)", re.IGNORECASE)
CATEGORY_LINK = re.compile(
    r"/(category|categories|tag|tags|author|authors|brand|brands|vendor|vendors|filter|search)(/|$)"
    r"|[?&](category|cat|tag|brand|author|filter|q|s|search)=",
    re.IGNORECASE,
)
ID_PARAM = re.compile(r"[?&](id|product_id|pid)=\d+", re.IGNORECASE)
AUTH_TEXT = re.compile(r"log\s?in|sign\s?in|unauthori[sz]ed|unauthenticated|not logged|authenticat|session expired", re.IGNORECASE)
LOGIN_PATH = re.compile(r"login|signin|sign-in|/auth", re.IGNORECASE)
BAD_CART_LINK = re.compile(r"add|remove|delete|clear|empty|wishlist", re.IGNORECASE)
ADD_REQUEST = re.compile(
    r"add[-_/]?to[-_/]?(cart|basket|bag)|(cart|basket|bag)[-_/]?add|cart/(add|store|items)|basket/add", re.IGNORECASE
)
CART_REQUEST = re.compile(r"cart|basket|bag", re.IGNORECASE)
ASSET_PATH = re.compile(r"\.(js|css|png|jpe?g|gif|svg|webp|ico|woff2?|ttf|map|avif)$", re.IGNORECASE)
PAGE_NUM = re.compile(r"[?&](?:page|p|paged|pg)=(\d+)|/page/(\d+)", re.IGNORECASE)
ASCENDING = re.compile(r"low(?:est)?\s*(?:to|-|→|>)\s*high|price\s*[:\-]?\s*(?:asc|ascending)|ascending", re.IGNORECASE)
DESCENDING = re.compile(r"high(?:est)?\s*(?:to|-|→|>)\s*low|price\s*[:\-]?\s*(?:desc|descending)|descending", re.IGNORECASE)

CURRENCY = r"(?:₹|\brs\.?|\binr\b|\$|\busd\b|€|\beur\b|£|\bgbp\b|\baed\b|\baud\b|\bcad\b|د\.\s?إ|\bdhs?\b)"
NUMBER = r"\d[\d,]*(?:\.\d+)?"
AMOUNT = re.compile(rf"{CURRENCY}\s*({NUMBER})|({NUMBER})\s*{CURRENCY}", re.IGNORECASE)
BIDI = re.compile("[\u200e\u200f\u061c]")
SAVE_BEFORE = re.compile(r"(save|saving|off|discount)\W{0,12}$", re.IGNORECASE)
SAVE_AFTER = re.compile(r"^\W{0,3}(off|discount)", re.IGNORECASE)
TOTAL_LABEL = re.compile(
    r"(sub\s*-?\s*total|grand\s*total|order\s*total|total(?:\s*(?:amount|payable|price))?|amount\s*payable|to\s*pay)",
    re.IGNORECASE,
)
SYMBOLS = {"rs": "₹", "inr": "₹", "usd": "$", "eur": "€", "gbp": "£", "aed": "د.إ", "dh": "د.إ", "dhs": "د.إ"}

ADD_WEIGHTS = {
    "add to cart": 10, "add to basket": 10, "add to bag": 10, "buy now": 8, "order now": 7,
    "purchase": 6, "enroll": 5, "book now": 4, "select plan": 4, "choose plan": 4, "get started": 4, "subscribe": 3,
}
ADD_HINTS = {"single_add_to_cart": 10, "add-to-cart": 9, "add_to_cart": 9, "addtocart": 9, "ajax-add": 6}
CART_ADD = ("add to cart", "add to basket", "add to bag")
CART_WEIGHTS = {"view cart": 9, "shopping cart": 8, "my cart": 8, "cart": 5, "basket": 5, "bag": 3}
CART_HINTS = {"minicart": 4, "mini-cart": 4, "cart": 3, "basket": 3}
CHECKOUT_WEIGHTS = {"proceed to checkout": 10, "secure checkout": 9, "go to checkout": 9, "check out": 8, "checkout": 8}
CHECKOUT_HINTS = {"checkout": 5}
UPDATE_WEIGHTS = {"update cart": 10, "update basket": 10, "recalculate": 8, "refresh cart": 8, "update": 6}
MORE_WEIGHTS = {"load more": 10, "show more": 9, "view more": 9, "see more": 8}
DANGER = ("delete", "remove", "logout", "log out", "sign out", "cancel", "clear", "empty", "unsubscribe", "wishlist", "compare", "review")

INVALID_QUANTITIES = ("0", "-1", "abc", "1.5", "999999")
CONFIRM_SELECTOR = (
    "button.swal2-confirm, .swal-button--confirm, [role=dialog] button:has-text('Yes'), "
    "[role=dialog] button:has-text('OK'), [role=dialog] button:has-text('Confirm'), "
    "[role=dialog] button:has-text('Remove'), .modal.show button.btn-danger"
)
SEARCH_TOGGLES = (
    "button[aria-label*='search' i], [class*='search-toggle'], [class*='search-icon'], [class*='search-btn']"
)

HELPERS = r'''
const vis = e => { const r = e.getBoundingClientRect(); if (!(r.width || r.height)) return false; const s = getComputedStyle(e); return s.visibility !== 'hidden' && s.display !== 'none'; };
const esc = s => CSS.escape(s);
const uniq = s => { try { return document.querySelectorAll(s).length === 1; } catch (e) { return false; } };
const clean = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
const PRICE = /(?:₹|\brs\.?|\binr|\$|\busd|€|\beur|£|\bgbp|\baed|\baud|\bcad|د\.\s?إ|\bdhs?)[\s\u200e\u200f\u061c]?\d|\d[\d,]*(?:\.\d{1,2})?\s?(?:₹|\brs\b\.?|\binr\b|\busd\b|\beur\b|\baed\b|د\.\s?إ)/i;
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


def readable(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        message = None
        try:
            return func(*args, **kwargs)
        except AssertionError as error:
            message = re.split(r"\nassert ", str(error))[0].strip() or "Assertion failed"
        pytest.fail(message[:1600], pytrace=False)

    return wrapper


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

CARDS_JS = js("cfg", r'''
const BASE = 'header, nav, footer, [role=navigation], [class*=minicart], [class*=mini-cart], [class*=cart-drawer]';
const EXTRA = 'aside, [class*=sidebar], [class*=related], [class*=recommend], [class*=similar], [class*=also-like], .swiper-slide-duplicate, .slick-cloned, .owl-item.cloned';
const CAT = /\/(category|categories|tag|tags|author|authors|brand|brands|vendor|vendors|filter|search)(\/|$)|[?&](category|cat|tag|brand|author|filter|q|s|search)=/i;
const PROD = /\/(product|products|item|items|course|courses|package|packages|plan|plans|p)\/[^\/?#]+|[?&](id|product_id|pid|product)=\d+/i;
const LABEL = /categor|badge|label|tag|brand|author|vendor|meta|price|rating|review|sku|stock|discount|offer|btn|button|wish/i;
const collect = excl => {
  const groups = new Map();
  document.querySelectorAll('a[href]').forEach(a => {
    if (!vis(a) || a.closest(excl)) return;
    const raw = (a.getAttribute('href') || '').trim();
    if (!raw || /^(javascript|mailto|tel):/i.test(raw)) return;
    let box = a, card = null;
    for (let i = 0; i < 6 && box && box !== document.body; i++, box = box.parentElement) {
      const t = box.innerText || '';
      if (t.length >= 700) break;
      if (PRICE.test(t)) { card = box; break; }
    }
    if (!card) return;
    if (!groups.has(card)) groups.set(card, []);
    groups.get(card).push(a);
  });
  return groups;
};
let groups = collect(BASE + ', ' + EXTRA);
if (!groups.size) groups = collect(BASE);
const sig = c => c.tagName + '.' + String(c.className || '').split(/\s+/).filter(Boolean).filter(x => !/^(active|show|selected|hover|first|last|odd|even)$/i.test(x)).sort().join('.');
const cards = [...groups.keys()];
const counts = new Map();
cards.forEach(c => counts.set(sig(c), (counts.get(sig(c)) || 0) + 1));
let top = null, topCount = 0;
counts.forEach((n, s) => { if (n > topCount) { top = s; topCount = n; } });
const keep = topCount >= 2 && topCount >= cards.length * 0.5 ? new Set(cards.filter(c => sig(c) === top)) : new Set(cards);
const headingOf = card => {
  const hs = [...card.querySelectorAll('h1, h2, h3, h4, h5, h6')].filter(e => vis(e) && clean(e.innerText).length > 1);
  if (hs.length) return hs[0];
  const cs = [...card.querySelectorAll('[class*=title], [class*=name]')].filter(e => vis(e) && clean(e.innerText).length > 1 && !LABEL.test(typeof e.className === 'string' ? e.className : ''));
  return cs[0] || null;
};
const linkScore = (a, heading, title) => {
  let path = '';
  try { const u = new URL(a.href); path = u.pathname + u.search; } catch (e) {}
  const t = clean(a.innerText);
  let s = 0;
  if (heading && (heading.contains(a) || a.contains(heading))) s += 6;
  if (title && t && (title.includes(t) || t.includes(title))) s += 4;
  if (PROD.test(path)) s += 3;
  if (CAT.test(path)) s -= 8;
  if (a.querySelector('img')) s += 1;
  return s + Math.min(t.length, 40) / 40;
};
const out = [];
groups.forEach((links, card) => {
  if (!keep.has(card)) return;
  const heading = headingOf(card);
  const headText = clean(heading ? heading.innerText : '');
  const imgs = [...card.querySelectorAll('img')].filter(vis);
  const best = links.slice().sort((x, y) => linkScore(y, heading, headText) - linkScore(x, heading, headText))[0];
  const title = (headText || clean(best.innerText) || clean(imgs[0] && imgs[0].alt) || clean(best.getAttribute('title'))).slice(0, 120);
  let add = null, top = 0;
  card.querySelectorAll('button, a[href], input[type=submit], input[type=button], [role=button], [onclick]').forEach(el => {
    if (!vis(el) || el.disabled || el.getAttribute('aria-disabled') === 'true') return;
    const text = clean((el.innerText || '') + ' ' + (el.value || '') + ' ' + (el.getAttribute('title') || '') + ' ' + (el.getAttribute('aria-label') || ''));
    const hint = clean(el.id + ' ' + (typeof el.className === 'string' ? el.className : '') + ' ' + (el.getAttribute('data-action') || '') + ' ' + (el.getAttribute('name') || ''));
    if (text.length > 60 || /wishlist|compare|review/.test(text + ' ' + hint)) return;
    let score = 0;
    Object.keys(cfg.add).forEach(k => { if (text.includes(k)) score = Math.max(score, cfg.add[k] + (text === k ? 2 : 0)); });
    Object.keys(cfg.hint).forEach(k => { if (hint.includes(k)) score = Math.max(score, cfg.hint[k]); });
    if (score > top) { top = score; add = {sel: sel(el), text, hint}; }
  });
  const text = clean(card.innerText);
  out.push({
    href: best.href,
    raw: (best.getAttribute('href') || '').trim(),
    title,
    text: text.slice(0, 400),
    img: imgs.length,
    broken: imgs.filter(i => i.complete && i.naturalWidth === 0 && (i.currentSrc || i.getAttribute('src'))).length,
    add,
    soldout: /out of stock|sold out|currently unavailable|notify me|coming soon/.test(text)
  });
});
return out.slice(0, 80);
''')

DETAIL_JS = js("want", r'''
const words = clean(want || '').split(/[^a-z0-9]+/).filter(w => w.length > 2);
const heads = [...document.querySelectorAll('h1, h2, h3, [itemprop=name], [class*=product-title], [class*=product-name]')].filter(e => vis(e) && !e.closest('header, nav, footer'));
const hit = heads.find(e => { const t = clean(e.innerText); return words.length && words.filter(w => t.includes(w)).length / words.length >= 0.6; });
const h1 = hit || document.querySelector('h1') || heads[0] || null;
let box = h1, scope = null;
for (let i = 0; i < 8 && box && box !== document.body; i++, box = box.parentElement) {
  if (PRICE.test(box.innerText || '')) { scope = box; break; }
}
const text = clean((scope || document.body).innerText).slice(0, 1500);
const og = document.querySelector('meta[property="og:title"]');
const title = clean(h1 ? h1.innerText : '') || clean(og ? og.content : '') || clean(document.title);
const img = [...document.querySelectorAll('img')].some(i => {
  if (!vis(i) || i.closest('header, nav, footer')) return false;
  const r = i.getBoundingClientRect();
  return r.width >= 50 && r.height >= 50;
}) || [...document.querySelectorAll('[style*=background-image]')].some(e => {
  if (!vis(e) || e.closest('header, nav, footer')) return false;
  const r = e.getBoundingClientRect();
  return r.width >= 100 && r.height >= 100;
});
const long = e => (e.textContent || '').replace(/\s+/g, ' ').trim().length > 40;
const desc = [...document.querySelectorAll('p, li, [class*=desc], [id*=desc], [class*=overview], [class*=about], [itemprop=description]')].some(e => vis(e) && !e.closest('header, nav, footer') && long(e) && clean(e.innerText) !== clean(h1 ? h1.innerText : '')) ||
  [...document.querySelectorAll('.tab-pane, [role=tabpanel]')].some(long);
return {title: title.slice(0, 120), text, img, desc};
''')

BADGE_JS = js("", r'''
const out = [];
document.querySelectorAll('[class*=cart], [id*=cart], [class*=basket], [id*=basket], [aria-label*=cart i], [data-cart-count], a[href*=cart] span, a[href*=cart] [class*=badge], a[href*=cart] [class*=count]').forEach(e => {
  if (!vis(e) || !e.closest('header, nav, [class*=header], [class*=navbar]')) return;
  const t = (e.innerText || '').trim();
  if (/^\(?\d{1,3}\)?$/.test(t)) out.push(parseInt(t.replace(/\D/g, ''), 10));
});
return out;
''')

ALERT_JS = js("", r'''
const out = [];
document.querySelectorAll('[role=alert], .alert-danger, .alert-error, .toast-error, .swal2-error, .error-message, .invalid-feedback').forEach(e => {
  if (!vis(e)) return;
  const t = (e.innerText || '').replace(/\s+/g, ' ').trim();
  if (t) out.push(t.slice(0, 120));
});
return [...new Set(out)].slice(0, 3);
''')

STORAGE_JS = r'''
() => {
  const out = [];
  for (const store of [window.localStorage, window.sessionStorage]) {
    try {
      for (let i = 0; i < store.length; i++) {
        const key = store.key(i);
        if (/cart|basket|bag/i.test(key)) out.push(key + '=' + store.getItem(key));
      }
    } catch (e) {}
  }
  return out.join('|');
}
'''

CART_LINKS_JS = js("", r'''
const out = [];
document.querySelectorAll('a[href]').forEach(a => {
  if (!vis(a)) return;
  const raw = (a.getAttribute('href') || '').trim();
  if (!raw || /^(javascript|mailto|tel|#)/i.test(raw)) return;
  let path = '';
  try { path = new URL(a.href).pathname; } catch (e) { return; }
  const t = clean((a.innerText || '') + ' ' + (a.getAttribute('aria-label') || '') + ' ' + (a.getAttribute('title') || '') + ' ' + (typeof a.className === 'string' ? a.className : ''));
  if (/\/(cart|basket|shopping-cart|bag)(\/|$)/i.test(path) || /\bcart\b|basket/.test(t)) out.push(a.href.split('#')[0]);
});
return [...new Set(out)].slice(0, 6);
''')

PAGER_JS = js("", r'''
const out = [];
document.querySelectorAll('a[href]').forEach(a => {
  if (!vis(a)) return;
  const href = a.href || '';
  if (!/[?&](page|p|paged|pg)=\d+|\/page\/\d+/i.test(href)) return;
  out.push({
    href,
    text: clean(a.innerText),
    pager: !!a.closest('[class*=pagination], [class*=pager], [aria-label*=pagination i], ul.pagination')
  });
});
return out.slice(0, 80);
''')

ROWS_JS = js("cfg", r'''
const skip = e => e.closest('header, nav, footer, [role=navigation]');
const related = e => e.closest('aside, [class*=related], [class*=recommend], [class*=similar], [class*=also-like], [class*=upsell], [class*=cross-sell], [class*=suggest]');
const qtySel = 'input[name*=qty i], input[name*=quantity i], input[type=number], select[name*=qty i], select[name*=quantity i], input[class*=qty i], input[class*=quantity i]';
const COLUMN = /^(product|products|product name|product details|product title|item|items|item name|name|title|type|size|color|colour|variant|option|options|sku|brand|category|description|details|image|photo|price|unit price|qty|quantity|subtotal|total|action|actions|remove)$/;
const anchors = [];
document.querySelectorAll(qtySel).forEach(e => {
  if (!vis(e) || skip(e) || e.type === 'hidden') return;
  if (/coupon|promo|zip|postal|phone|pincode/.test(clean((e.name || '') + ' ' + (e.id || '') + ' ' + (e.placeholder || '')))) return;
  anchors.push(e);
});
if (!anchors.length) {
  document.querySelectorAll('a, button, [role=button], i, span').forEach(e => {
    if (!vis(e) || skip(e)) return;
    const k = clean((e.innerText || '') + ' ' + (e.id || '') + ' ' + (typeof e.className === 'string' ? e.className : '') + ' ' + (e.getAttribute('aria-label') || '') + ' ' + (e.getAttribute('title') || '') + ' ' + (e.getAttribute('href') || ''));
    if (/remove|delete|trash/.test(k) && !/wishlist/.test(k)) anchors.push(e);
  });
}
const seen = new Set();
const rows = [];
const climb = a => {
  let box = a.parentElement, row = null;
  for (let i = 0; i < 8 && box && box !== document.body; i++, box = box.parentElement) {
    const t = box.innerText || '';
    if (t.length >= 1200) break;
    if (PRICE.test(t) && box.querySelector('a[href], img, h1, h2, h3, h4, h5, h6')) { row = box; break; }
  }
  if (!row || seen.has(row)) return;
  seen.add(row);
  if (/add to cart|add to basket|buy now/.test(clean(row.innerText))) return;
  rows.push({el: row, anchor: a});
};
anchors.forEach(climb);
if (!rows.length && cfg && cfg.hrefs && cfg.hrefs.length) {
  document.querySelectorAll('a[href]').forEach(a => {
    if (!vis(a) || skip(a)) return;
    let p = '';
    try { p = new URL(a.href).pathname.replace(/\/$/, ''); } catch (e) { return; }
    if (cfg.hrefs.includes(p)) climb(a);
  });
}
if (!rows.length && cfg && cfg.titles && cfg.titles.length) {
  const wants = cfg.titles.map(t => clean(t).split(/[^a-z0-9]+/).filter(w => w.length > 2)).filter(w => w.length);
  document.querySelectorAll('h1, h2, h3, h4, h5, h6, a, p, span, td, th, div, li, strong, b').forEach(e => {
    if (!vis(e) || skip(e)) return;
    const t = clean(e.innerText);
    if (!t || t.length > 200) return;
    if (wants.some(w => w.filter(x => t.includes(x)).length / w.length >= 0.8)) climb(e);
  });
}
const emptyMessage = /(cart|basket|bag) (is|are) (currently )?empty|nothing in your (cart|basket|bag)|no items/i.test(document.body.innerText || '');
if (!rows.length && !emptyMessage) {
  const wants = ((cfg && cfg.titles) || []).map(t => clean(t).split(/[^a-z0-9]+/).filter(w => w.length > 2)).filter(w => w.length);
  const cand = [...document.querySelectorAll('tr, li, article, [class*=cart-item], [class*=cart_item], [class*=cartitem], [class*=cart-product], [class*=basket-item], [class*=line-item], [class*=order-item]')].filter(e => vis(e) && !skip(e) && !related(e));
  const hasContent = e => !!e.querySelector('a[href], img, h1, h2, h3, h4, h5, h6');
  const items = cand.filter(e => {
    const t = e.innerText || '';
    if (t.length < 3 || t.length >= 1200 || !PRICE.test(t) || !hasContent(e)) return false;
    if (/^\s*(sub\s*-?\s*total|grand\s*total|total)/i.test(t) && !e.querySelector('img')) return false;
    if (/add to cart|add to basket|buy now/.test(clean(t))) return false;
    return !cand.some(o => o !== e && e.contains(o) && PRICE.test(o.innerText || '') && hasContent(o));
  });
  const named = items.filter(e => { const t = clean(e.innerText); return wants.some(w => w.filter(x => t.includes(x)).length / w.length >= 0.8); });
  (named.length ? named : items).forEach(el => { if (!seen.has(el)) { seen.add(el); rows.push({el, anchor: el}); } });
}
const final = rows.filter(r => !rows.some(o => o !== r && o.el.contains(r.el)));
const wantsOf = ((cfg && cfg.titles) || []).map(t => clean(t).split(/[^a-z0-9]+/).filter(w => w.length > 2)).filter(w => w.length);
const matches = t => wantsOf.some(w => w.filter(x => t.includes(x)).length / w.length >= 0.6);
const pathOf = a => { try { return new URL(a.href).pathname.replace(/\/$/, ''); } catch (e) { return ''; } };
const PRODLINK = /\/(product|products|item|items|course|courses|package|packages|plan|plans|p)\/[^\/?#]+/i;
const linkText = a => clean(a.innerText) || clean(a.getAttribute('title')) || clean((a.querySelector('img') || {}).alt);
return final.map(({el, anchor}) => {
  const qtyEl = anchor.matches('input, select') ? anchor : el.querySelector(qtySel);
  const links = [...el.querySelectorAll('a[href]')].filter(a => vis(a) && !/remove|delete/.test((a.getAttribute('href') || '').toLowerCase())).map(a => ({a, t: linkText(a)})).filter(x => x.t.length > 1 && !COLUMN.test(x.t));
  const heads = [...el.querySelectorAll('h1, h2, h3, h4, h5, h6, [class*=title], [class*=name]')].filter(e => vis(e) && e.tagName !== 'TH' && !e.closest('thead, th')).map(e => ({e, t: clean(e.innerText)})).filter(x => x.t.length > 1 && !COLUMN.test(x.t));
  const chosen = links.find(x => cfg && cfg.hrefs && cfg.hrefs.includes(pathOf(x.a)) && x.t.length > 2) ||
    heads.find(x => matches(x.t)) ||
    links.find(x => matches(x.t)) ||
    links.find(x => PRODLINK.test(pathOf(x.a))) ||
    heads[0] || links[0] || null;
  let title = chosen ? chosen.t : '';
  if (!title) { const img = el.querySelector('img'); title = clean(img ? img.alt : ''); }
  if (COLUMN.test(title)) title = '';
  const kids = [...el.querySelectorAll('a, button, [role=button], input[type=button], input[type=submit], i, span')].filter(vis);
  const hintOf = e => clean((e.innerText || '') + ' ' + (e.id || '') + ' ' + (typeof e.className === 'string' ? e.className : '') + ' ' + (e.getAttribute('aria-label') || '') + ' ' + (e.getAttribute('title') || '') + ' ' + (e.getAttribute('href') || '') + ' ' + (e.value || ''));
  const shortText = e => clean(e.innerText).length <= 3;
  const remove = kids.find(e => (/remove|delete|trash/.test(hintOf(e)) || (shortText(e) && /^(×|✕|✖|x)$/.test(clean(e.innerText)))) && !/wishlist|save for later/.test(hintOf(e)));
  const plus = kids.find(e => clean(e.innerText) === '+' || /plus|increase|increment|qty-up|qty_up/.test(hintOf(e)));
  const minus = kids.find(e => ['-', '−', '–'].includes(clean(e.innerText)) || /minus|decrease|decrement|qty-down|qty_down/.test(hintOf(e)));
  return {
    title,
    text: clean(el.innerText).slice(0, 400),
    qty: qtyEl ? String(qtyEl.value || '') : '',
    qty_sel: qtyEl ? sel(qtyEl) : null,
    remove_sel: remove ? sel(remove) : null,
    plus_sel: plus ? sel(plus) : null,
    minus_sel: minus ? sel(minus) : null,
    img: [...el.querySelectorAll('img')].some(vis)
  };
});
''')

SEARCH_JS = js("", r'''
const el = [...document.querySelectorAll('input[type=search], input[name=q], input[name=s], input[name=search], input[name=query], input[name=keyword], input[name=keywords], input[placeholder*=search i], input[aria-label*=search i]')].find(e => vis(e) && !e.disabled);
return el ? sel(el) : null;
''')

SORT_JS = js("", r'''
const out = [];
document.querySelectorAll('select').forEach(s => {
  if (!vis(s) || s.closest('header, nav, footer')) return;
  const key = clean((s.name || '') + ' ' + (s.id || '') + ' ' + (typeof s.className === 'string' ? s.className : ''));
  const options = [...s.options].filter(o => !o.disabled && o.value).map(o => ({value: o.value, text: clean(o.text)}));
  const texts = options.map(o => o.text).join(' ');
  if (/sort|orderby|order_by|ordering/.test(key) || /price|newest|popular|low to high|high to low/.test(texts)) out.push({sel: sel(s), options});
});
return out;
''')

VARIANT_JS = js("", r'''
const out = [];
document.querySelectorAll('select').forEach(s => {
  if (!vis(s) || s.disabled || s.closest('header, nav, footer')) return;
  const key = clean((s.name || '') + ' ' + (s.id || ''));
  if (/currency|lang|sort|order|country|qty|quantity|state|region|per.?page|limit/.test(key)) return;
  const options = [...s.options].filter(o => o.value && !o.disabled).map(o => ({value: o.value, text: clean(o.text)}));
  if (options.length >= 2) out.push({kind: 'select', sel: sel(s), options});
});
const groups = {};
document.querySelectorAll('input[type=radio]').forEach(r => {
  if (r.disabled || r.closest('header, nav, footer')) return;
  if (/pay|ship|currency|lang|gateway|delivery/.test(clean((r.name || '') + ' ' + (r.id || '')))) return;
  (groups[r.name] = groups[r.name] || []).push(r);
});
Object.values(groups).forEach(list => {
  if (list.length < 2) return;
  const label = r => (r.labels && r.labels[0]) ? r.labels[0] : r;
  if (!list.some(r => vis(r) || vis(label(r)))) return;
  out.push({kind: 'radio', options: list.map(r => ({sel: sel(label(r)), text: clean(label(r).innerText || r.value || '').slice(0, 40)}))});
});
return out;
''')

COUPON_JS = js("", r'''
const input = [...document.querySelectorAll('input')].find(e => vis(e) && !e.closest('header, nav, footer') && !['hidden', 'checkbox', 'radio'].includes(e.type) && /coupon|promo|voucher|discount|gift/.test(clean((e.name || '') + ' ' + (e.id || '') + ' ' + (e.placeholder || '') + ' ' + (e.getAttribute('aria-label') || ''))));
if (!input) return null;
let box = input.parentElement, apply = null;
for (let i = 0; i < 4 && box && !apply; i++, box = box.parentElement) {
  apply = [...box.querySelectorAll('button, input[type=submit], input[type=button], a, [role=button]')].find(e => {
    if (!vis(e)) return false;
    const t = clean((e.innerText || '') + ' ' + (e.value || '') + ' ' + (e.getAttribute('aria-label') || ''));
    return /\b(apply|redeem|use|submit|add|check)\b/.test(t) && !/checkout|remove|clear|cancel/.test(t);
  }) || null;
}
return {input: sel(input), apply: apply ? sel(apply) : null};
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
return n;
''')

SET_QTY_JS = r'''
(cfg) => {
  const el = document.querySelector(cfg.sel);
  if (!el) return false;
  const proto = el.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, cfg.value);
  el.dispatchEvent(new Event('input', {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true}));
  el.dispatchEvent(new Event('blur', {bubbles: true}));
  return true;
}
'''

LAZY_SCROLL_JS = r'''
async () => {
  let y = 0;
  for (let i = 0; i < 25 && y <= document.body.scrollHeight; i++, y += 700) {
    window.scrollTo(0, y);
    await new Promise(r => setTimeout(r, 120));
  }
  window.scrollTo(0, 0);
}
'''

_SHOP = {}
_BAD = {}


def path_of(url):
    return urlparse(url).path.rstrip("/")


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def similar(first, second):
    a, b = norm(first), norm(second)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    left, right = set(a.split()), set(b.split())
    return len(left & right) / max(1, min(len(left), len(right))) >= 0.6


def parse_amount(token):
    token = token.strip()
    if "," in token and "." in token:
        if token.rfind(",") > token.rfind("."):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif "," in token:
        head, _, tail = token.rpartition(",")
        if head and len(tail) in (1, 2):
            token = head.replace(",", "") + "." + tail
        else:
            token = token.replace(",", "")
    return Decimal(token)


def amounts_in(text):
    values = []
    text = BIDI.sub("", text or "")
    for match in AMOUNT.finditer(text):
        before = text[max(0, match.start() - 14):match.start()]
        after = text[match.end():match.end() + 6]
        if SAVE_BEFORE.search(before) or SAVE_AFTER.search(after):
            continue
        try:
            values.append(parse_amount(match.group(1) or match.group(2)))
        except Exception:
            continue
    return values


def symbol_in(text):
    match = re.search(CURRENCY, BIDI.sub("", text or ""), re.IGNORECASE)
    if not match:
        return None
    token = match.group(0).lower().rstrip(".")
    return SYMBOLS.get(token, token.upper())


def parse_qty(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return int(value) if value == int(value) else None


def same(first, second):
    return first is not None and second is not None and abs(first - second) <= TOL


def has_amount(amounts, target):
    return target is not None and any(same(amount, target) for amount in amounts or [])


def common_amount(first, second):
    return any(same(a, b) for a in first or [] for b in second or [])


def fmt_amounts(values):
    return sorted({str(value) for value in values or []})


def names(rows):
    titles = [row["title"] if isinstance(row, dict) else str(row) for row in rows or []]
    return ", ".join(f"'{title}'" for title in titles) if titles else "none"


def read_totals(text):
    subtotal = total = None
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    for index, line in enumerate(lines):
        match = TOTAL_LABEL.search(line)
        if not match:
            continue
        values = amounts_in(line)
        if not values and index + 1 < len(lines) and AMOUNT.fullmatch(lines[index + 1]):
            values = amounts_in(lines[index + 1])
        if not values:
            continue
        if "sub" in match.group(1).lower():
            subtotal = subtotal if subtotal is not None else values[0]
        else:
            total = values[0]
    return subtotal, total


def needles(*groups):
    return sorted({word for group in groups for word in group})


def control_kind(text, hint):
    if any(word in (text or "") for word in CART_ADD) or any(word in (hint or "") for word in ADD_HINTS):
        return "cart"
    return "buy"


def rank_actions(items, weights, hints=None, allow=("main", "nav")):
    ranked = []
    for item in items or []:
        if item["disabled"] or item["region"] not in allow:
            continue
        text = item["text"]
        if any(word in text for word in DANGER):
            continue
        score = 0
        for word, weight in weights.items():
            if word in text:
                score = max(score, weight + (2 if text == word else 0))
        for word, weight in (hints or {}).items():
            if word in item["hint"]:
                score = max(score, weight)
        if score:
            ranked.append((score, item))
    ranked.sort(key=lambda pair: -pair[0])
    return [item for _, item in ranked]


def evaluate(page, script, arg=None, default=None):
    try:
        return page.evaluate(script, arg)
    except Exception:
        return default


def is_add_request(method, path):
    return bool(ADD_REQUEST.search(path)) or (method == "POST" and bool(CART_REQUEST.search(path)))


def record_response(page, response):
    try:
        request = response.request
        if response.status >= 500:
            page._qa_failed.append(f"{request.method} {response.status} {response.url}")
        parts = urlparse(response.url)
        if ASSET_PATH.search(parts.path) or CONSOLE_NOISE.search(response.url):
            return
        if request.resource_type in ("xhr", "fetch", "document") and (
            request.method != "GET" or ADD_REQUEST.search(parts.path)
        ):
            page._qa_resp.append(response)
            del page._qa_resp[:-40]
    except Exception:
        pass


def track(page):
    if getattr(page, "_qa_log", None) is None:
        page._qa_log = []
        page._qa_failed = []
        page._qa_resp = []
        page._qa_units = 0
        page._qa_trace = {}
        page._qa_paths = set()
        page._qa_titles = set()
        page._qa_login_tried = False
        page.set_default_timeout(20000)
        page.on("request", lambda request: page._qa_log.append((request.method, request.url)))
        page.on("response", lambda response: record_response(page, response))
        page.on("dialog", lambda dialog: dialog.accept())
    return page._qa_log


def failures(page):
    return list(getattr(page, "_qa_failed", []))


def settle(page):
    try:
        page.wait_for_load_state("networkidle", timeout=3000)
    except PlaywrightTimeout:
        pass


def pause(page):
    page.wait_for_timeout(ACTION_WAIT_MS)
    settle(page)


def goto(page, url):
    track(page)
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    except PlaywrightTimeout:
        return None
    except Exception:
        return None
    settle(page)
    return response


def ok(response):
    return response is not None and response.status < 400


def lazy_scroll(page):
    evaluate(page, LAZY_SCROLL_JS)
    settle(page)


def body_text(page):
    try:
        return " ".join(page.locator("body").inner_text(timeout=5000).split())
    except Exception:
        return ""


def raw_text(page):
    try:
        return page.locator("body").inner_text(timeout=5000)
    except Exception:
        return ""


def page_lines(page):
    return {line.strip() for line in raw_text(page).splitlines() if line.strip()}


def click_selector(page, selector, timeout=5000):
    locator = page.locator(selector).first
    try:
        locator.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        locator.click(timeout=timeout)
    except Exception:
        try:
            locator.click(timeout=3000, force=True)
        except Exception:
            return False
    return True


def watch_console(page, project):
    errors = []
    ignored = [str(item) for item in (getattr(project, "ignore_console", ()) or ())]
    site_host = urlparse(project.base_url).netloc.lower()

    def foreign(url):
        host = urlparse(url).netloc.lower()
        return bool(host) and host != site_host

    def keep(text):
        return not CONSOLE_NOISE.search(text) and not any(item in text for item in ignored)

    def on_console(message):
        if message.type != "error":
            return
        try:
            source = (message.location or {}).get("url", "")
        except Exception:
            source = ""
        text = message.text
        if text.startswith("Failed to load resource") and source:
            text = f"{text} ({source})"
        if keep(text) and not foreign(source):
            errors.append(text)

    def on_pageerror(error):
        text = str(error)
        stack = getattr(error, "stack", "") or ""
        urls = re.findall(r"https?://[^\s)\"']+", stack)
        if urls and all(foreign(url) for url in urls):
            return
        if keep(text):
            errors.append(text)

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    return errors


def console_failure(label, errors):
    unique = list(dict.fromkeys(errors))
    return f"CONSOLE_ERRORS {json.dumps(unique, ensure_ascii=False)}\nConsole errors on {label}"


def project_path(project, key):
    try:
        return project.paths.get(key)
    except Exception:
        return None


def saved_selector(project, key):
    try:
        value = project.sel(key)
    except Exception:
        return None
    return value or None


def flow_info(project):
    value = getattr(project, "flow", None)
    if isinstance(value, dict):
        return value
    path = os.environ.get("QA_PROJECT_JSON")
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
    sources = [data]
    config = data.get("config")
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except Exception:
            config = None
    if isinstance(config, dict):
        sources.append(config)
    for source in sources:
        flow = source.get("_flow") if isinstance(source, dict) else None
        if isinstance(flow, dict):
            return flow
    return {}


def read_cards(page):
    raw = evaluate(page, CARDS_JS, {"add": ADD_WEIGHTS, "hint": ADD_HINTS}, []) or []
    merged = {}
    for item in raw:
        key = (item["href"] or "").split("#")[0]
        if key in merged:
            keep = merged[key]
            if not keep["title"] and item["title"]:
                keep["title"] = item["title"]
            if not keep["add"] and item["add"]:
                keep["add"] = item["add"]
            if len(item["text"]) > len(keep["text"]):
                keep["text"] = item["text"]
            keep["img"] += item["img"]
            keep["broken"] += item["broken"]
            keep["soldout"] = keep["soldout"] or item["soldout"]
            continue
        merged[key] = item
    cards = []
    for item in merged.values():
        amounts = amounts_in(item["text"])
        item["amounts"] = amounts
        item["price"] = min(amounts) if amounts else None
        item["symbol"] = symbol_in(item["text"])
        if item["add"]:
            item["add"]["kind"] = control_kind(item["add"]["text"], item["add"].get("hint", ""))
        cards.append(item)
    return cards


def card_key(card):
    parts = urlparse((card.get("href") or "").split("#")[0])
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() not in ("page", "p", "paged", "pg")]
    return parts.path.rstrip("/").lower() + "?" + urlencode(query)


def read_detail(page, want=""):
    info = evaluate(page, DETAIL_JS, want, {}) or {}
    text = info.get("text", "")
    amounts = amounts_in(text)
    info["amounts"] = amounts
    info["price"] = min(amounts) if amounts else None
    info["symbol"] = symbol_in(text)
    info.setdefault("title", "")
    info.setdefault("img", False)
    info.setdefault("desc", False)
    return info


def badge(page):
    values = evaluate(page, BADGE_JS, None, []) or []
    return values[0] if values else None


def server_console(errors):
    return [error for error in errors if SERVER_ERROR.search(error)]


def alert_texts(page):
    return evaluate(page, ALERT_JS, None, []) or []


def storage_state(page):
    return evaluate(page, STORAGE_JS, None, "") or ""


def listing_candidates(project):
    base = project.base_url.rstrip("/")
    flow = flow_info(project)
    paths = []
    if flow.get("listing"):
        paths.append(flow["listing"])
    for key in LISTING_KEYS:
        path = project_path(project, key)
        if path:
            paths.append(path)
    paths += LISTING_PATHS
    paths.append("/")
    urls = []
    for path in paths:
        urls.append(base + (path if path.startswith("/") else "/" + path))
    return list(dict.fromkeys(urls))


def locate_listing(page, project):
    track(page)
    for url in listing_candidates(project):
        if not ok(goto(page, url)):
            continue
        lazy_scroll(page)
        cards = read_cards(page)
        if cards:
            clean_url = page.url.split("#")[0]
            return {"url": clean_url, "path": path_of(clean_url), "cards": cards}
    return None


def shop(page, project):
    key = project.base_url
    if key not in _SHOP:
        _SHOP[key] = locate_listing(page, project)
    found = _SHOP[key]
    if not found:
        from tests.helpers.ai.fallback import recover_listing

        found = _SHOP[key] = recover_listing(page, project)
    if not found:
        pytest.skip("No product listing with prices was found on the site")
    return found


def detail_target(card, found):
    href = (card.get("href") or "").split("#")[0]
    if not href:
        return None
    parts, base = urlparse(href), urlparse(found["url"])
    if parts.netloc != base.netloc:
        return None
    if path_of(href) == found["path"] and parts.query == base.query:
        return None
    tail = parts.path + ("?" + parts.query if parts.query else "")
    if CATEGORY_LINK.search(tail) and not ID_PARAM.search(tail):
        return None
    return href


def sellable(found):
    return [card for card in found["cards"] if not card["soldout"] and (card["add"] or detail_target(card, found))]


def distinct(cards):
    seen, out = set(), []
    for card in cards:
        key = (norm(card["title"]), card["href"])
        if key[0] in {item[0] for item in seen} or key in seen:
            continue
        seen.add(key)
        out.append(card)
    return out


def mark_bad(found, card):
    _BAD.setdefault(found["url"], set()).add(card_key(card))


def pick(found, count=1, priced=False):
    cards = sellable(found)
    if priced:
        cards = [card for card in cards if card["price"] is not None]
    bad = _BAD.get(found["url"], set())
    cards = sorted(distinct(cards), key=lambda card: card_key(card) in bad)
    if len(cards) < count:
        pytest.skip("Not enough products that can be added to a cart were found on the listing")
    return cards[:count]


def saved_add(page, project):
    selector = saved_selector(project, "product_add_to_cart")
    if not selector:
        return None
    try:
        locator = page.locator(selector)
        if locator.count() == 1 and locator.first.is_visible():
            return selector
    except Exception:
        return None
    return None


def add_candidates(page):
    items = evaluate(page, ACTIONS_JS, needles(ADD_WEIGHTS, ADD_HINTS), []) or []
    ranked = rank_actions(items, ADD_WEIGHTS, ADD_HINTS, allow=("main",))
    for item in ranked:
        item["kind"] = control_kind(item["text"], item["hint"])
    return ranked


def add_control_on_page(page, project):
    selector = saved_add(page, project)
    if selector:
        return {"sel": selector, "kind": "cart"}
    candidates = add_candidates(page)
    return candidates[0] if candidates else None


def add_selector_on_page(page, project):
    control = add_control_on_page(page, project)
    return control["sel"] if control else None


def listing_like(page):
    return len(read_cards(page)) >= 8 or len(add_candidates(page)) >= 5


def site_requests(page):
    host = urlparse(page.url).netloc
    out = []
    for method, url in list(getattr(page, "_qa_log", [])):
        parts = urlparse(url)
        if parts.netloc != host or ASSET_PATH.search(parts.path):
            continue
        out.append((method, parts.path))
    return out


def add_evidence(page, state):
    for method, path in site_requests(page):
        if is_add_request(method, path):
            return "cart request sent"
    after_url = page.url.split("#")[0]
    if after_url != state["url"] and CART_PATH.search(path_of(after_url)):
        return "redirected to the cart"
    current = badge(page)
    if current is not None and current != state["badge"]:
        return "cart counter changed"
    if storage_state(page) != state["storage"]:
        return "cart storage changed"
    fresh = page_lines(page) - state["lines"]
    if any(ADDED_TEXT.search(line) for line in fresh):
        return "cart message shown"
    return None


def read_body(response):
    try:
        return response.text()[:20000]
    except Exception:
        return ""


def judge_response(response):
    request = response.request
    status = response.status
    path = urlparse(response.url).path
    label = f"{request.method} {path} -> HTTP {status}"
    if 300 <= status < 400:
        location = response.headers.get("location", "")
        text = f"{label} redirected to {location}"
        if LOGIN_PATH.search(urlparse(location).path):
            return "auth", text
        return None, text
    body = read_body(response)
    snippet = " ".join(body.split())[:160]
    text = f"{label}: {snippet}" if snippet else label
    if status in (401, 403):
        return "auth", text
    if status >= 400:
        return "error", text
    stripped = body.strip()
    data = None
    if stripped.startswith(("{", "[")):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
    if isinstance(data, dict):
        flag = data.get("success", data.get("ok", data.get("status")))
        failed = (
            flag is False
            or (isinstance(flag, str) and flag.lower() in ("error", "fail", "failed", "false"))
            or bool(data.get("error"))
            or bool(data.get("errors"))
        )
        if failed:
            message = str(data.get("message") or data.get("error") or data.get("errors") or "")
            return ("auth" if AUTH_TEXT.search(message) else "error"), text
    return None, text


def check_add_responses(page):
    host = urlparse(page.url).netloc
    lines, issue = [], None
    for response in list(getattr(page, "_qa_resp", [])):
        try:
            request = response.request
            parts = urlparse(response.url)
        except Exception:
            continue
        if parts.netloc != host or not is_add_request(request.method, parts.path):
            continue
        kind, text = judge_response(response)
        lines.append(text)
        if kind and issue is None:
            issue = (kind, text)
    return lines[-3:], issue


def press_add(page, selector, kind="cart"):
    log = track(page)
    log.clear()
    page._qa_resp.clear()
    state = {
        "url": page.url.split("#")[0],
        "badge": badge(page),
        "storage": storage_state(page),
        "lines": page_lines(page),
    }
    page._qa_trace = {
        "selector": selector,
        "kind": kind,
        "clicked": False,
        "url": state["url"],
        "badge": state["badge"],
        "issue": None,
        "issue_kind": None,
        "direct": False,
        "responses": [],
    }
    if not click_selector(page, selector):
        return None
    page._qa_trace["clicked"] = True
    evidence = None
    for _ in range(ADD_POLL_STEPS):
        page.wait_for_timeout(ADD_POLL_MS)
        evidence = add_evidence(page, state)
        if evidence:
            break
    if evidence:
        pause(page)
    else:
        settle(page)
    trace = page._qa_trace
    after = page.url.split("#")[0]
    trace["after_url"] = after
    trace["badge_after"] = badge(page)
    trace["requests"] = [f"{method} {path}" for method, path in site_requests(page)][-6:]
    trace["alerts"] = alert_texts(page)
    trace["new_text"] = [line[:100] for line in sorted(page_lines(page) - state["lines"])[:4]]
    lines, issue = check_add_responses(page)
    trace["responses"] = lines
    if issue:
        trace["issue_kind"], trace["issue"] = issue
        evidence = None
    if kind == "buy" and CHECKOUT_PATH.search(path_of(after)) and not CHECKOUT_PATH.search(path_of(state["url"])):
        trace["direct"] = True
    return evidence


def trace_text(page):
    trace = getattr(page, "_qa_trace", None) or {}
    if "selector" not in trace:
        return ""
    if not trace["selector"]:
        return f"No add to cart control was found on {trace.get('url', page.url)}."
    parts = [
        f"Control {trace['selector']} {'was clicked' if trace.get('clicked') else 'could not be clicked'} on {trace.get('url')}",
        f"page after click: {trace.get('after_url', page.url.split('#')[0])}",
        f"cart counter: {trace.get('badge')} -> {trace.get('badge_after')}",
        f"site requests after click: {trace.get('requests') or 'none'}",
        f"new page text: {trace.get('new_text') or 'none'}",
    ]
    if trace.get("issue"):
        parts.append(f"the site rejected the add request: {trace['issue']}")
    elif trace.get("responses"):
        parts.append(f"add responses: {trace['responses']}")
    if trace.get("alerts"):
        parts.append(f"alerts shown: {trace['alerts']}")
    if trace.get("cart_check"):
        parts.append(f"cart check: {trace['cart_check']}")
    return ". ".join(str(part) for part in parts)


def skip_if_direct(page):
    trace = getattr(page, "_qa_trace", None) or {}
    if trace.get("direct"):
        pytest.skip(
            f"Products are sold with Buy now and go straight to checkout ({trace.get('after_url')}), so there is no cart to test"
        )


def verify_in_cart(page, project, card, baseline):
    base = getattr(page, "_qa_units", 0) if baseline is None else baseline
    cart = open_cart(page, project)
    held = units(cart)
    hit = any(similar(row["title"], card["title"]) for row in cart["rows"]) and held > base
    page._qa_trace["cart_check"] = f"{held} unit(s) in {[row['title'] for row in cart['rows']]} on {cart['url']}"
    return "product found in the cart" if hit else None


def press_and_verify(page, project, card, selector, kind, baseline=None):
    evidence = press_add(page, selector, kind)
    trace = page._qa_trace
    if evidence or not trace.get("clicked") or trace.get("issue_kind"):
        return evidence
    return verify_in_cart(page, project, card, baseline)


def add_product(page, project, found, card, baseline=None):
    track(page)
    page._qa_paths.add(path_of(card["href"]))
    page._qa_titles.add(card["title"])
    if card["add"]:
        if not ok(goto(page, found["url"])):
            return None
        selector, kind = card["add"]["sel"], card["add"].get("kind", "cart")
    else:
        target = detail_target(card, found)
        if not target or not ok(goto(page, target)):
            return None
        evaluate(page, PREPARE_JS)
        control = add_control_on_page(page, project)
        if not control:
            page._qa_trace = {"selector": None, "clicked": False, "url": page.url.split("#")[0]}
            return None
        selector, kind = control["sel"], control["kind"]
    return press_and_verify(page, project, card, selector, kind, baseline)


def sign_in(page, project, email=None, password=None):
    track(page)
    page._qa_login_tried = True
    email = (email or os.getenv("QA_USER_EMAIL", "")).strip()
    password = (password or os.getenv("QA_USER_PASSWORD", "")).strip()
    email_field = saved_selector(project, "login_email")
    password_field = saved_selector(project, "login_password")
    if not (email and password and project_path(project, "login") and email_field and password_field):
        return False
    login_url = project.url("login")
    if not ok(goto(page, login_url)):
        return False
    try:
        page.fill(email_field, email)
        page.fill(password_field, password)
    except Exception:
        return False
    submit = saved_selector(project, "login_submit")
    if submit and "data-qa-submit" not in submit:
        click_selector(page, submit)
    else:
        page.press(password_field, "Enter")
    try:
        page.wait_for_url(lambda url: path_of(url) != path_of(login_url), timeout=20000)
    except PlaywrightTimeout:
        return False
    settle(page)
    return True


def add_or_fail(page, project, found, card, baseline=None, guest=False):
    evidence = add_product(page, project, found, card, baseline)
    skip_if_direct(page)
    trace = getattr(page, "_qa_trace", None) or {}
    if not evidence and trace.get("issue_kind") == "auth":
        if guest:
            pytest.skip(f"Adding to the cart needs a logged-in user, so there is no guest cart: {trace['issue']}")
        if not page._qa_login_tried and sign_in(page, project):
            evidence = add_product(page, project, found, card, baseline)
            skip_if_direct(page)
            trace = getattr(page, "_qa_trace", None) or {}
        if not evidence and trace.get("issue_kind") == "auth":
            pytest.skip(f"Adding to the cart needs a logged-in user and the QA login did not work: {trace['issue']}")
    if failures(page) or not evidence:
        mark_bad(found, card)
    assert not failures(page), f"Server error while adding '{card['title']}': {failures(page)}. {trace_text(page)}"
    assert evidence, f"Adding '{card['title']}' to the cart gave no sign of success. {trace_text(page)}"
    return evidence


def read_cart(page):
    rows = []
    cfg = {"hrefs": sorted(getattr(page, "_qa_paths", ())), "titles": sorted(getattr(page, "_qa_titles", ()))}
    for raw in evaluate(page, ROWS_JS, cfg, []) or []:
        raw["amounts"] = amounts_in(raw["text"])
        raw["qty_n"] = parse_qty(raw["qty"])
        raw["symbol"] = symbol_in(raw["text"])
        rows.append(raw)
    body = body_text(page).lower()
    subtotal, total = read_totals(raw_text(page))
    cart = {
        "rows": rows,
        "subtotal": subtotal,
        "total": total,
        "empty": bool(EMPTY.search(body)) and not rows,
        "body": body,
        "url": page.url.split("#")[0],
        "page": bool(CART_PATH.search(path_of(page.url))),
    }
    if cart["page"]:
        page._qa_units = units(cart)
    return cart


def cart_urls(project, links=()):
    base = project.base_url.rstrip("/")
    paths = []
    saved = project_path(project, "cart")
    if saved:
        paths.append(saved)
    for step in flow_info(project).get("steps") or []:
        if isinstance(step, dict) and step.get("step") == "cart" and step.get("path"):
            paths.append(step["path"])
    urls = [base + (path if path.startswith("/") else "/" + path) for path in paths]
    urls += list(links)
    urls += [base + path for path in CART_PATHS]
    return list(dict.fromkeys(urls))


def open_cart(page, project):
    cart = read_cart(page)
    if cart["rows"] and (cart["page"] or not add_candidates(page)):
        return cart
    origin = page.url.split("#")[0]
    host = urlparse(project.base_url).netloc
    links = [
        href
        for href in evaluate(page, CART_LINKS_JS, None, []) or []
        if urlparse(href).netloc == host and not BAD_CART_LINK.search(path_of(href))
    ]
    for url in cart_urls(project, links):
        if not ok(goto(page, url)):
            continue
        cart = read_cart(page)
        if cart["rows"] or cart["empty"]:
            return cart
    if origin.startswith("http"):
        goto(page, origin)
    items = evaluate(page, ACTIONS_JS, needles(CART_WEIGHTS, CART_HINTS), []) or []
    for item in rank_actions(items, CART_WEIGHTS, CART_HINTS)[:3]:
        if click_selector(page, item["sel"]):
            pause(page)
            cart = read_cart(page)
            if cart["rows"] or cart["empty"]:
                return cart
    return read_cart(page)


def require_rows(page, found, cart, card, evidence=None):
    if cart["rows"]:
        return
    mark_bad(found, card)
    state = "shows an empty-cart message" if cart["empty"] else "shows no item rows that could be read"
    message = (
        f"'{card['title']}' is not in the cart: the cart page {cart['url']} {state}. "
        f"Add result: {evidence or 'no sign of success'}. {trace_text(page)}. Cart text: {cart['body'][:200]}"
    )
    pytest.fail(message[:1600], pytrace=False)


def reopen(page, project, cart):
    try:
        page.reload(wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    except Exception:
        pass
    settle(page)
    return read_cart(page) if cart["page"] else open_cart(page, project)


def grand(cart):
    return cart["total"] if cart["total"] is not None else cart["subtotal"]


def row_prices(row):
    amounts = sorted(row["amounts"])
    qty = Decimal(row["qty_n"] or 1)
    for unit in amounts:
        for line in amounts:
            if abs(unit * qty - line) <= TOL:
                return unit, line
    if amounts:
        return amounts[0], amounts[-1]
    return None, None


def find_row(cart, title):
    for row in cart["rows"]:
        if similar(row["title"], title):
            return row
    return cart["rows"][0] if len(cart["rows"]) == 1 else None


def units(cart):
    return sum((row["qty_n"] or 1) for row in cart["rows"])


def snapshot(cart):
    return sorted((norm(row["title"]), row["qty_n"] or 1) for row in cart["rows"])


def reset_session(page):
    try:
        page.context.clear_cookies()
    except Exception:
        pass
    evaluate(page, "() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }")
    page._qa_units = 0
    page._qa_login_tried = False


def set_quantity(page, row, target):
    if row["qty_sel"]:
        evaluate(page, SET_QTY_JS, {"sel": row["qty_sel"], "value": str(target)})
        try:
            page.locator(row["qty_sel"]).first.press("Enter", timeout=1500)
        except Exception:
            pass
        pause(page)
        items = evaluate(page, ACTIONS_JS, needles(UPDATE_WEIGHTS), []) or []
        for item in rank_actions(items, UPDATE_WEIGHTS, allow=("main",))[:1]:
            click_selector(page, item["sel"])
            pause(page)
        return True
    if row["plus_sel"] and isinstance(target, int):
        for _ in range(max(0, target - (row["qty_n"] or 1))):
            click_selector(page, row["plus_sel"])
            pause(page)
        return True
    return False


def change_and_confirm(page, project, cart, row, target):
    set_quantity(page, row, target)
    fresh = read_cart(page)
    updated = find_row(fresh, row["title"])
    if not updated or (updated["qty"] and updated["qty_n"] != target):
        fresh = reopen(page, project, cart)
        updated = find_row(fresh, row["title"])
    return fresh, updated


def confirm_removal(page):
    locator = page.locator(CONFIRM_SELECTOR).first
    try:
        if locator.is_visible():
            locator.click(timeout=3000)
            pause(page)
    except Exception:
        pass


def quantity_issue(cart, text, failed):
    if failed:
        return f"server error {failed[-1]}"
    if ERROR_TEXT.search(text):
        return "error page or message shown"
    if BAD_NUMBER.search(cart["body"]):
        return "NaN or undefined shown in the cart"
    for row in cart["rows"]:
        if row["qty"] and row["qty_n"] is None:
            return f"invalid quantity '{row['qty']}' was kept"
        if row["qty_n"] is not None and row["qty_n"] < 1:
            return "quantity below 1 was kept"
    total = grand(cart)
    if total is not None and total < 0:
        return "negative total"
    return None


def apply_coupon(page, controls, code):
    page.locator(controls["input"]).first.fill(code)
    if controls["apply"]:
        click_selector(page, controls["apply"])
    else:
        page.locator(controls["input"]).first.press("Enter")
    pause(page)


def find_search(page):
    for _ in range(2):
        selector = evaluate(page, SEARCH_JS, None, None)
        if selector:
            return selector
        toggles = page.locator(SEARCH_TOGGLES)
        for index in range(min(toggles.count(), 3)):
            try:
                if toggles.nth(index).is_visible():
                    toggles.nth(index).click(timeout=2000)
                    page.wait_for_timeout(600)
                    break
            except Exception:
                continue
    return None


def run_search(page, found, term):
    goto(page, found["url"])
    selector = find_search(page)
    if not selector:
        pytest.skip("The site has no search field")
    field = page.locator(selector).first
    field.fill(term)
    field.press("Enter")
    pause(page)
    lazy_scroll(page)


def search_term(card):
    words = re.findall(r"[a-z]{4,}", card["title"])
    return max(words, key=len) if words else card["title"][:12]


def page_number(url):
    match = PAGE_NUM.search(url or "")
    if not match:
        return 1
    return int(match.group(1) or match.group(2))


def pager_next(page):
    current = page_number(page.url)
    host = urlparse(page.url).netloc
    best = None
    for item in evaluate(page, PAGER_JS, None, []) or []:
        if urlparse(item["href"]).netloc != host or not PAGE_NUM.search(item["href"]):
            continue
        number = page_number(item["href"])
        if number <= current:
            continue
        rank = (number, 0 if item["pager"] else 1)
        if best is None or rank < best[0]:
            best = (rank, item)
    return best[1] if best else None


def more_control(page):
    items = evaluate(page, ACTIONS_JS, needles(MORE_WEIGHTS), []) or []
    for item in rank_actions(items, MORE_WEIGHTS):
        if not item["href"] or item["raw"] in ("", "#") or item["raw"].startswith("javascript"):
            return item
    return None


def broken_url(href):
    parts = urlparse(href)
    query = dict(parse_qsl(parts.query))
    for key in ("id", "product_id", "pid", "product"):
        if key in query:
            query[key] = "99999999"
            return urlunparse(parts._replace(query=urlencode(query)))
    segments = [segment for segment in parts.path.split("/") if segment]
    if not segments:
        return None
    segments[-1] = "qa-no-such-product-98765"
    return urlunparse(parts._replace(path="/" + "/".join(segments), query=""))


def option_label(text):
    return norm(re.split(r"[(\-–+]", text)[0])