import re

from app.services.doctor_core import finding
from app.services.doctor_source import env_call_files, env_call_finding, site_is_live

LOCAL_SMTP = {"localhost", "127.0.0.1", "0.0.0.0", "mailpit", "mailhog", "smtp.mailtrap.io", "sandbox.smtp.mailtrap.io"}
MAIL_VIEW = re.compile(
    r"""(?:view|markdown|text)\s*:\s*['"]([\w.\-]+)['"]|->(?:view|markdown|text)\(\s*['"]([\w.\-]+)['"]"""
)
LOCAL_LINK = re.compile(r"https?://(?:localhost|127\.0\.0\.1)", re.I)
MAIL_PATH = re.compile(r"/(?:mail|emails?)/")
VERIFY_SIGNALS = re.compile(
    r"Registered|sendEmailVerificationNotification|RegistersUsers|CreatesNewUsers|Fortify|Breeze"
)
VERIFY_ROUTES = re.compile(
    r"""verification\.verify|['"]verify['"]\s*=>\s*true|VerifyEmailController|EmailVerificationRequest"""
)


def check_mail(root, env, code):
    found = []
    live = site_is_live(env)
    level = "error" if live else "warn"
    mailer = (env.get("MAIL_MAILER") or env.get("MAIL_DRIVER") or "").lower()
    host = env.get("MAIL_HOST", "").lower()
    sender = env.get("MAIL_FROM_ADDRESS", "").lower()
    if sender and re.search(r"@example\.(com|org|net)$", sender):
        found.append(finding(
            level, "MAIL_FROM", "MAIL_FROM_ADDRESS is a placeholder",
            f"Found {sender}. Providers reject it and receivers mark the mail as spam.",
            "Set MAIL_FROM_ADDRESS to a real address on the site's domain",
            area="MAIL", file=".env",
        ))
    if live and mailer in ("log", "array"):
        found.append(finding(
            "error", "MAIL_LOG", "Mails are not delivered",
            f"MAIL_MAILER={mailer} only writes mails to the log, so registration and order emails never reach users.",
            "Set MAIL_MAILER=smtp and fill the SMTP values",
            area="MAIL", file=".env",
        ))
    elif live and mailer == "smtp" and host in LOCAL_SMTP:
        found.append(finding(
            "error", "MAIL_HOST_LOCAL", "MAIL_HOST points to a local or test inbox",
            f"Found {host}. Mails are captured or refused and never reach real users.",
            "Set MAIL_HOST to the real SMTP server",
            area="MAIL", file=".env",
        ))
    elif mailer == "smtp" and host and host not in LOCAL_SMTP and not (env.get("MAIL_USERNAME") and env.get("MAIL_PASSWORD")):
        found.append(finding(
            "warn", "MAIL_AUTH", "SMTP username or password is empty",
            "Most SMTP servers reject unauthenticated sending.",
            "Fill MAIL_USERNAME and MAIL_PASSWORD",
            area="MAIL", file=".env",
        ))
    views = {rel for rel, _ in code if rel.startswith("resources/views/")}
    missing = []
    for rel, text in code:
        if not rel.startswith(("app/Mail/", "app/Notifications/")):
            continue
        for match in MAIL_VIEW.finditer(text):
            name = match.group(1) or match.group(2)
            target = "resources/views/" + name.replace(".", "/")
            if target + ".blade.php" not in views and target + ".php" not in views:
                missing.append((rel, name))
    if missing:
        found.append(finding(
            "error", "MAIL_VIEW", f"{len(missing)} email template(s) referenced in code do not exist",
            "; ".join(f"{rel} needs {name}" for rel, name in missing[:6]),
            "Create the missing Blade view or correct the view name. Sending fails with View not found.",
            area="MAIL", file=missing[0][0], key=",".join(f"{r}:{n}" for r, n in missing),
        ))
    local_links = [
        rel for rel, text in code
        if (rel.startswith("app/Mail/") or (rel.startswith("resources/views/") and MAIL_PATH.search(rel)))
        and LOCAL_LINK.search(text)
    ]
    if local_links:
        found.append(finding(
            "error", "MAIL_LOCAL_LINK", "Email templates contain localhost links",
            ", ".join(local_links[:8]),
            "Build links with url(), route() or config('app.url') so users get working links",
            area="MAIL", file=local_links[0],
        ))
    files = env_call_files(code, True)
    if files:
        found.append(env_call_finding(root, files, "MAIL_ENV_CALL", "Mail", "MAIL"))
    user_path, user_model = next(
        ((rel, text) for rel, text in code if rel in ("app/Models/User.php", "app/User.php")), ("", "")
    )
    if re.search(r"implements[^{]*MustVerifyEmail", user_model):
        app_text = [text for rel, text in code if rel.startswith("app/")]
        if not any(VERIFY_SIGNALS.search(text) for text in app_text):
            found.append(finding(
                "error", "REG_EVENT", "Registration never triggers the verification email",
                "The User model requires email verification, but no registration code fires the Registered event or sends the verification notification.",
                "Call event(new Registered($user)) after creating the user, or $user->sendEmailVerificationNotification()",
                area="REG", file=user_path,
            ))
        route_text = "\n".join(
            text for rel, text in code
            if rel.startswith("routes/") or rel.startswith("app/Providers/")
        )
        has_fortify = any(rel == "config/fortify.php" for rel, _ in code)
        if not has_fortify and not VERIFY_ROUTES.search(route_text):
            found.append(finding(
                "error", "REG_VERIFY_ROUTE", "Email verification routes are missing",
                "The User model requires email verification, but no verification.verify route exists. Registration fails with Route [verification.verify] not defined.",
                "Add Auth::routes(['verify' => true]) or the verification routes",
                area="REG", file="routes/web.php",
            ))
    return found