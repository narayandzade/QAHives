GATEWAYS = {
    "citigate": ("CITIGATE_", "CITI_"),
    "stripe": ("STRIPE_",),
    "paypal": ("PAYPAL_",),
}
TEST_CARDS = ("4242424242424242", "4111111111111111")
TEST_EXPIRY = "07/30"
TEST_CVV = "123"

CARD = "|".join(r"[ -]?".join(n[i:i + 4] for i in range(0, len(n), 4)) for n in TEST_CARDS)
_month, _year = TEST_EXPIRY.split("/")
EXPIRY = rf"\b0?{int(_month)}\s*/\s*(?:20)?{_year}\b"

SOURCE = r"^(app|routes|resources)/"
MAIL_FILES = r"^(app/Mail/|app/Notifications/|resources/views/(?:.*/)?(?:mail|emails?)/)"
USER_MODEL = (r"^app/(Models/)?User\.php$", r"implements[^{]*MustVerifyEmail")

LOG_HINTS = (
    (r"Failed to open stream.*vendor/composer", "Run composer dump-autoload -o as the site's user, or restore the missing file"),
    (r"View \[[^\]]+\] not found", "The Blade view is missing or named differently. Check resources/views"),
    (r"foreach\(\) argument must be of type array\|object", "A variable is null where a list is expected. Check the file and line in the entry"),
    (r"Class [\"'\\\w]+ not found", "A class is missing or not autoloaded. Run composer dump-autoload -o"),
    (r"SQLSTATE", "Database error. Check the DB_ values in .env and that migrations ran"),
    (r"Permission denied", "Check ownership and write access of storage and bootstrap/cache"),
)

PATH = {
    "code": "PATH", "level": "error", "area": "APP", "title": "Laravel root not found",
    "fix": "Check that the project folder still exists and contains artisan",
}

POINTERS = [
    {"code": "ENV", "kind": "no_env", "level": "error", "area": "ENV", "title": "No readable .env file",
     "fix": "Create .env in the Laravel root"},
    {"code": "APP_KEY", "kind": "env_empty", "keys": ["APP_KEY"], "level": "error", "area": "ENV",
     "title": "APP_KEY is empty", "detail": "Sessions and encrypted data fail",
     "fix": "Run php artisan key:generate", "file": ".env"},
    {"code": "DEBUG", "kind": "env_bad", "key": "APP_DEBUG", "bad": r"^true$", "set": {"APP_DEBUG": "false"},
     "level": "warn", "area": "ENV", "title": "APP_DEBUG is true", "fix": "Set APP_DEBUG=false", "file": ".env"},
    {"code": "APP_URL", "kind": "env_bad", "key": "APP_URL", "bad": r"^$|localhost|127\.0\.0\.1|\.test\b|\.local\b",
     "level": "warn", "area": "ENV", "title": "APP_URL is empty or local",
     "fix": "Set APP_URL to the public https URL", "file": ".env"},
    {"code": "SESSION_COOKIE", "kind": "cookie", "level": "error", "area": "APP",
     "title": "Session cookie name is shared with another site on the same domain", "fix": ""},
    {"code": "CSRF", "kind": "csrf", "level": "error", "area": "APP",
     "title": "{n} view(s) have POST forms without a CSRF token",
     "fix": "Add @csrf inside each POST form. This is the usual cause of 419 Page Expired"},

    {"code": "MAIL_MAILER", "kind": "env_bad", "key": "MAIL_MAILER", "bad": r"^$|^(log|array)$",
     "level": "warn", "live_level": "error", "area": "MAIL", "title": "Mails are not delivered",
     "detail": "MAIL_MAILER is empty or log, so registration and order emails never reach users",
     "fix": "Set MAIL_MAILER=smtp and fill the SMTP values", "file": ".env"},
    {"code": "MAIL_HOST_LOCAL", "kind": "env_bad", "key": "MAIL_HOST",
     "bad": r"^(localhost|127\.0\.0\.1|0\.0\.0\.0|mailpit|mailhog|.*mailtrap\.io)$",
     "when": "live", "level": "error", "area": "MAIL", "title": "MAIL_HOST points to a local or test inbox",
     "fix": "Set MAIL_HOST to the real SMTP server", "file": ".env"},
    {"code": "MAIL_FROM", "kind": "env_bad", "key": "MAIL_FROM_ADDRESS", "bad": r"^$|@example\.(com|org|net)$",
     "level": "warn", "live_level": "error", "area": "MAIL", "title": "MAIL_FROM_ADDRESS is empty or a placeholder",
     "fix": "Use a real address on the site's domain", "file": ".env"},
    {"code": "MAIL_SMTP", "kind": "env_empty", "keys": ["MAIL_HOST", "MAIL_PORT", "MAIL_USERNAME", "MAIL_PASSWORD"],
     "when": ("MAIL_MAILER", r"^smtp$"), "level": "warn", "area": "MAIL", "title": "SMTP settings are incomplete",
     "fix": "Fill the missing values in .env, then run php artisan config:clear", "file": ".env"},
    {"code": "MAIL_VIEW", "kind": "mail_view", "files": r"^(app/Mail/|app/Notifications/)",
     "regex": r"""(?:view|markdown|text)\s*:\s*['"]([\w.\-]+)['"]|->(?:view|markdown|text)\(\s*['"]([\w.\-]+)['"]""",
     "level": "error", "area": "MAIL", "title": "{n} email template(s) referenced in code do not exist",
     "fix": "Create the missing Blade view or correct the view name"},
    {"code": "MAIL_LOCAL_LINK", "kind": "code_has", "files": MAIL_FILES, "regex": r"(?i)https?://(?:localhost|127\.0\.0\.1)",
     "level": "error", "area": "MAIL", "title": "Email templates contain localhost links",
     "fix": "Build links with url(), route() or config('app.url')"},
    {"code": "MAIL_ENV_CALL", "kind": "code_has", "files": r"^(app|routes|resources)/",
     "regex": r"""\benv\(\s*['"]MAIL_""", "level": "warn", "area": "MAIL",
     "title": "Mail settings are read with env() outside config files",
     "fix": "Read them with config(). After config:cache, env() returns null"},

    {"code": "REG_EVENT", "kind": "code_lacks", "gate": USER_MODEL,
     "needs": (r"^app/", r"Registered|sendEmailVerificationNotification|RegistersUsers|CreatesNewUsers|Fortify|Breeze"),
     "level": "error", "area": "REG", "title": "Registration never triggers the verification email",
     "detail": "The User model requires verification but nothing fires the Registered event",
     "fix": "Call event(new Registered($user)) after creating the user"},
    {"code": "REG_ROUTE", "kind": "code_lacks", "gate": USER_MODEL,
     "needs": (r"^(routes/|app/Providers/|config/fortify\.php)",
               r"(?i)verification\.verify|['\"]verify['\"]\s*=>\s*true|VerifyEmailController|EmailVerificationRequest|fortify"),
     "level": "error", "area": "REG", "title": "Email verification routes are missing",
     "detail": "Registration fails with Route [verification.verify] not defined",
     "fix": "Add Auth::routes(['verify' => true]) or the verification routes"},

    {"code": "PAY_KEYS", "kind": "gateway_empty", "secret": r"KEY|SECRET|TOKEN|SALT|MERCHANT|PASSWORD|CLIENT_ID",
     "when": "gateway", "level": "error", "area": "PAY", "title": "{gw} credentials are empty",
     "fix": "Fill the values in .env, then run php artisan config:clear", "file": ".env"},
    {"code": "PAY_TEST", "kind": "gateway_test", "test_value": r"(?i)_test_|^test_|^sandbox",
     "mode_key": r"(?i)MODE|ENV|SANDBOX", "mode_test": ("sandbox", "test", "testing", "staging", "true", "1"),
     "when": "live+gateway", "level": "error", "area": "PAY", "title": "{gw} runs in test or sandbox mode on the live site",
     "detail": "Customers cannot really pay", "fix": "Use the live keys and set the mode to live", "file": ".env"},
    {"code": "PAY_HTTPS", "kind": "env_bad", "key": "APP_URL", "bad": r"^http://",
     "when": "live+gateway", "level": "error", "area": "PAY", "title": "Live site with a payment gateway uses http",
     "fix": "Set APP_URL to the https address and force https", "file": ".env"},
    {"code": "PAY_CARD", "kind": "code_has", "files": SOURCE, "regex": CARD, "when": "gateway",
     "level": "warn", "live_level": "error", "area": "PAY", "title": "Fixed test card number is written in source files",
     "fix": "Remove the card number from views and code. Customers must enter their own card"},
    {"code": "PAY_EXPIRY", "kind": "code_has", "files": SOURCE, "regex": rf"(?i)(?:expir\w*|exp_?date)[^\n]{{0,60}}{EXPIRY}",
     "when": "gateway", "level": "warn", "live_level": "error", "area": "PAY",
     "title": f"Fixed expiry date {TEST_EXPIRY} is written in source files",
     "fix": "Remove the preset expiry date. Validate the customer's own date as a future date"},
    {"code": "PAY_CVV", "kind": "code_has", "files": SOURCE,
     "regex": rf"""(?i)(?:cvv|cvc|security_?code)[^\n]{{0,60}}["']{TEST_CVV}["']""", "when": "gateway",
     "level": "warn", "live_level": "error", "area": "PAY", "title": f"Fixed CVV {TEST_CVV} is written in source files",
     "fix": "Remove the preset CVV. Never store or prefill it"},
    {"code": "PAY_SECRET_CODE", "kind": "code_has", "files": SOURCE + "|^config/",
     "regex": r"\b(?:sk|rk)_live_[A-Za-z0-9]{10,}", "when": "gateway", "level": "error", "area": "PAY",
     "title": "Live payment keys are written inside source files",
     "fix": "Rotate the keys at the gateway, then move them to .env and read them with config()"},
    {"code": "PAY_ENV_CALL", "kind": "code_has", "files": r"^(app|routes|resources)/",
     "regex": r"""\benv\(\s*['"](?:STRIPE|PAYPAL|CITIGATE|CITI)_""", "when": "gateway", "level": "warn", "area": "PAY",
     "title": "Payment settings are read with env() outside config files",
     "fix": "Read them with config(). After config:cache, env() returns null"},
    {"code": "PAY_CSRF_HOOK", "kind": "csrf_hooks", "route": r"""Route::(?:post|match|any)\(\s*(?:\[[^\]]*\]\s*,\s*)?['"]([^'"]+)['"]""",
     "hook": r"(?i)webhook|callback|ipn|notify|(?:stripe|paypal|citi\w*)\S*(?:success|response|return|status|verify)",
     "when": "gateway", "level": "error", "area": "PAY", "title": "Payment callback routes are not excluded from CSRF",
     "fix": "Add these URIs to the CSRF exceptions in bootstrap/app.php. Gateways get 419 and orders stay unpaid"},
    {"code": "PAY_SIGNATURE", "kind": "file_lacks", "files": r"^app/",
     "has": r"(?i)function\s+\w*(?:webhook|ipn)\w*\s*\(",
     "lacks": r"(?i)signature|checksum|hash_hmac|hash_equals|constructEvent|verifyWebhook|verify-webhook-signature",
     "skip": r"extends\s+(?:CashierController|WebhookController)", "when": "gateway", "level": "error", "area": "PAY",
     "title": "Payment webhook handler does not verify the gateway signature",
     "fix": "Verify the signature or fetch the payment from the gateway before marking an order paid"},
    {"code": "PAY_AMOUNT", "kind": "code_has", "files": r"^app/Http/Controllers/",
     "regex": r"""\$request->(?:(?:input|get|post|query)\(\s*['"](?:amount|total|price)['"]|(?:amount|total|price)\b)""",
     "also": r"(?i)stripe|paypal|citi", "when": "gateway", "level": "warn", "area": "PAY",
     "title": "Payment amount is taken from the request",
     "fix": "Calculate the amount on the server from the order or cart, never from user input"},

    {"code": "LOG", "kind": "log", "days": 7, "files": 2, "groups": 5, "level": "error", "area": "LOG",
     "title": "Recent error in the log", "fix": ""},
]