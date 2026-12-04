import fnmatch
import re

from app.services.doctor_core import finding
from app.services.doctor_source import env_call_files, env_call_finding, site_is_live

GATEWAYS = {
    "stripe": (("stripe/stripe-php", "laravel/cashier"), ("STRIPE_",)),
    "razorpay": (("razorpay/razorpay",), ("RAZORPAY_", "RAZOR_")),
    "paypal": (("srmklive/paypal", "paypal/"), ("PAYPAL_",)),
    "mollie": (("mollie/",), ("MOLLIE_",)),
    "cashfree": (("cashfree",), ("CASHFREE_",)),
    "paytm": (("paytm",), ("PAYTM_",)),
    "payu": (("payu",), ("PAYU_",)),
    "phonepe": (("phonepe",), ("PHONEPE_",)),
}
SECRET_NAME = re.compile(r"KEY|SECRET|TOKEN|SALT|MERCHANT", re.I)
MODE_NAME = re.compile(r"MODE|ENV|SANDBOX", re.I)
MODE_TEST_VALUES = {"sandbox", "test", "testing", "staging", "true", "1"}
TEST_VALUE = re.compile(r"_test_|^rzp_test|^test_", re.I)
LIVE_KEY = re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{10,}|\brzp_live_[A-Za-z0-9]{6,}")
ROUTE_POST = re.compile(r"""Route::(?:post|match|any)\(\s*(?:\[[^\]]*\]\s*,\s*)?['"]([^'"]+)['"]""")
HOOK_URI = re.compile(
    r"webhook|callback|ipn|notify|(?:stripe|razorpay|paypal|paytm|payu|cashfree|phonepe|mollie)\S*(?:success|response|return|status|verify)",
    re.I,
)
QUOTED = re.compile(r"""['"]([^'"\s]+)['"]""")
SIGNATURE = re.compile(
    r"signature|checksum|hash_hmac|hash_equals|constructEvent|payments->get|payment->fetch|getPayment|orders->get|verifyWebhook",
    re.I,
)
HOOK_FUNC = re.compile(r"function\s+\w*(?:webhook|ipn)\w*\s*\(", re.I)
AMOUNT_INPUT = re.compile(
    r"""\$request->(?:(?:input|get|post|query)\(\s*['"](?:amount|total|price)['"]|(?:amount|total|price)\b)"""
)


def detect_gateways(root, env):
    try:
        composer = (root / "composer.json").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        composer = ""
    found = {}
    for name, (packages, prefixes) in GATEWAYS.items():
        keys = sorted(k for k in env if k.upper().startswith(prefixes))
        if keys or any(p in composer for p in packages):
            found[name] = keys
    return found


def in_test_mode(env, keys):
    for key in keys:
        value = env.get(key, "").strip().lower()
        if not value:
            continue
        if TEST_VALUE.search(value):
            return True
        if MODE_NAME.search(key) and value in MODE_TEST_VALUES:
            return True
    return False


def csrf_exceptions(code):
    patterns = []
    for rel, text in code:
        if rel != "bootstrap/app.php" and not rel.endswith("Middleware/VerifyCsrfToken.php"):
            continue
        starts = [i for i in (text.find("validateCsrfTokens"), text.find("$except")) if i >= 0]
        if not starts:
            continue
        start = min(starts)
        for match in QUOTED.finditer(text[start:start + 2000]):
            patterns.append(match.group(1).strip("/"))
    return patterns


def uncovered_hooks(code):
    patterns = csrf_exceptions(code)
    rows = []
    for rel, text in code:
        if rel != "routes/web.php":
            continue
        if "withoutMiddleware" in text or "VerifyCsrfToken" in text:
            continue
        for match in ROUTE_POST.finditer(text):
            uri = match.group(1).strip("/")
            if not HOOK_URI.search(uri):
                continue
            if any(fnmatch.fnmatch(uri, p) for p in patterns):
                continue
            rows.append("/" + uri)
    return rows


def check_payment(site, root, env, code):
    gateways = detect_gateways(root, env)
    if not gateways:
        return []
    found = []
    live = site_is_live(env)
    for name, keys in sorted(gateways.items()):
        empty = sorted(k for k in keys if SECRET_NAME.search(k) and not env.get(k))
        if empty:
            found.append(finding(
                "error", "PAY_KEYS", f"{name.title()} credentials are empty",
                ", ".join(empty),
                "Fill the values in .env, then run php artisan config:clear",
                area="PAY", file=".env", key=name,
            ))
        if live and in_test_mode(env, keys):
            found.append(finding(
                "error", "PAY_TEST", f"{name.title()} runs in test or sandbox mode on the live site",
                "Customers cannot really pay, or payments are only simulated.",
                "Use the live keys and switch the mode to live",
                area="PAY", file=".env", key=name,
            ))
    if live and env.get("APP_URL", "").strip().lower().startswith("http://"):
        found.append(finding(
            "error", "PAY_HTTPS", "Live site with a payment gateway uses http",
            "Gateways refuse http callback URLs and card data must travel over https.",
            "Set APP_URL to the https address and force https",
            area="PAY", file=".env",
        ))
    leaked = [rel for rel, text in code if LIVE_KEY.search(text)]
    if leaked:
        found.append(finding(
            "error", "PAY_SECRET_CODE", "Live payment keys are written inside source files",
            ", ".join(leaked[:8]),
            "Rotate the keys at the gateway, then move them to .env and read them with config()",
            area="PAY", file=leaked[0],
        ))
    files = env_call_files(code, False)
    if files:
        found.append(env_call_finding(root, files, "PAY_ENV_CALL", "Payment", "PAY"))
    hooks = uncovered_hooks(code)
    if hooks:
        found.append(finding(
            "error", "PAY_CSRF_HOOK", "Payment callback routes are not excluded from CSRF",
            ", ".join(hooks[:8]),
            "Add these URIs to the CSRF exceptions in bootstrap/app.php. Gateways get 419 and the order stays unpaid.",
            area="PAY", file="routes/web.php", key=",".join(hooks),
        ))
    unsigned = [
        rel for rel, text in code
        if rel.startswith("app/") and HOOK_FUNC.search(text) and not SIGNATURE.search(text)
        and not re.search(r"extends\s+(?:CashierController|WebhookController)", text)
    ]
    if unsigned:
        found.append(finding(
            "error", "PAY_SIGNATURE", "Payment webhook handler does not verify the gateway signature",
            ", ".join(unsigned[:8]),
            "Verify the signature or fetch the payment from the gateway before marking an order paid",
            area="PAY", file=unsigned[0],
        ))
    words = tuple(gateways)
    tamper = [
        rel for rel, text in code
        if rel.startswith("app/Http/Controllers/") and AMOUNT_INPUT.search(text)
        and any(w in text.lower() for w in words)
    ]
    if tamper:
        found.append(finding(
            "warn", "PAY_AMOUNT", "Payment amount is taken from the request",
            ", ".join(tamper[:8]),
            "Calculate the amount on the server from the order or cart, never from user input",
            area="PAY", file=tamper[0],
        ))
    return found