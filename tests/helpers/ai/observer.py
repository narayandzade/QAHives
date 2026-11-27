import hashlib

from tests.helpers.ai.models import Observation
from tests.helpers.shop import js

SNAPSHOT_JS = js("cfg", r'''
document.querySelectorAll('[data-qa-id]').forEach(e => e.removeAttribute('data-qa-id'));
const OVERLAY = '[role=dialog], [aria-modal=true], .modal, .popup, [class*=modal], [class*=popup], [class*=drawer], [class*=minicart], [class*=mini-cart], .swal2-popup';
const usable = e => {
  if ((e.type || '') === 'hidden') return false;
  if (vis(e)) return true;
  const l = e.labels && e.labels[0];
  return !!(l && vis(l) && (e.type === 'checkbox' || e.type === 'radio'));
};
const rank = e => e.closest(OVERLAY) ? 0 : (region(e) === 'main' ? 1 : (region(e) === 'nav' ? 2 : 3));
const nodes = [...document.querySelectorAll('a[href], button, input, select, textarea, summary, [role=button], [role=tab], [role=option], [role=menuitem], [onclick]')]
  .filter(usable)
  .map((e, i) => ({e, i, r: rank(e)}))
  .sort((a, b) => a.r - b.r || a.i - b.i)
  .slice(0, cfg.limit)
  .map(x => x.e);
const items = nodes.map((e, i) => {
  const id = cfg.start + i + 1;
  e.setAttribute('data-qa-id', String(id));
  const type = (e.type || e.tagName).toLowerCase();
  const secret = type === 'password' || /card|cvv|cvc|csc|expir/i.test((e.name || '') + (e.id || '') + (e.getAttribute('autocomplete') || ''));
  const label = [...(e.labels || [])].map(l => clean(l.innerText)).join(' ');
  const item = {
    id,
    tag: e.tagName.toLowerCase(),
    type,
    text: clean(e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').slice(0, 70),
    label: label.slice(0, 60),
    name: (e.name || e.id || '').slice(0, 40),
    placeholder: (e.placeholder || '').slice(0, 40),
    href: e.tagName === 'A' ? (e.getAttribute('href') || '').slice(0, 80) : '',
    area: e.closest(OVERLAY) ? 'popup' : region(e),
    required: !!e.required,
    disabled: !!(e.disabled || e.getAttribute('aria-disabled') === 'true'),
    checked: !!e.checked
  };
  if (['input', 'textarea'].includes(item.tag) && !secret && !['checkbox', 'radio'].includes(type)) {
    item.value = String(e.value || '').slice(0, 40);
  }
  if (item.tag === 'select') item.options = [...e.options].slice(0, 15).map(o => clean(o.text).slice(0, 30));
  return item;
});
return {
  url: location.href,
  title: document.title,
  text: (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, cfg.text),
  items
};
''')


def ordered_frames(page):
    return [page.main_frame] + [frame for frame in page.frames if frame != page.main_frame]


def observe(page, settings):
    controls, frames = {}, {}
    url, title, text = page.url, "", ""
    for frame in ordered_frames(page):
        used = len(controls)
        if used >= settings.max_controls:
            break
        is_main = frame == page.main_frame
        try:
            data = frame.evaluate(
                SNAPSHOT_JS,
                {
                    "start": used,
                    "limit": settings.max_controls - used,
                    "text": settings.text_limit if is_main else 300,
                },
            )
        except Exception:
            continue
        if is_main:
            url, title, text = data["url"], data["title"], data["text"]
        elif data["items"] and data["text"]:
            text += " | frame: " + data["text"]
        for item in data["items"]:
            controls[item["id"]] = item
            frames[item["id"]] = frame
    digest = hashlib.md5(f"{url}|{text[:300]}|{len(controls)}".encode("utf-8")).hexdigest()
    return Observation(url=url, title=title, text=text, controls=controls, frames=frames, signature=digest)