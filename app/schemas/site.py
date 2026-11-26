import re
import secrets
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.pointers import (
    CAPTCHA_FEATURE_POINTERS,
    GROUP_FEATURE,
    MAIL_POINTERS,
    PRODUCTION_ALLOWED,
    feature_for,
    group_of,
    is_pointer,
)

FEATURE_PATHS = {
    "register": ["register"],
    "login": ["login"],
    "forgot": ["forgot"],
    "cart": ["cart"],
    "payment": ["checkout"],
    "contact": ["contact"],
}

FEATURE_SELECTORS = {
    "register": [],
    "login": ["login_email", "login_password", "login_submit"],
    "forgot": ["forgot_email", "forgot_submit"],
    "contact": ["contact_email", "contact_message", "contact_submit"],
}

REGISTER_SELECTORS = ["register_email", "register_password", "register_submit"]

DEFAULT_PATHS = {"home": "/"}

DEFAULT_SELECTORS = {
    "register_email": "input[name='email']",
    "register_password": "input[name='password']",
    "register_submit": "button[type='submit']",
    "login_email": "input[name='email']",
    "login_password": "input[name='password']",
    "login_submit": "button[type='submit']",
    "forgot_email": "input[name='email']",
    "forgot_submit": "button[type='submit']",
    "contact_email": "input[name='email']",
    "contact_message": "textarea[name='message']",
    "contact_submit": "button[type='submit']",
}

DEFAULT_TEST_EMAIL = "customer@example.com"
DEFAULT_TEST_PASSWORD = "123456"

GOOGLE_TEST_SITE_KEY = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"
GOOGLE_TEST_SECRET_KEY = "6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe"
HCAPTCHA_TEST_SITE_KEY = "10000000-ffff-ffff-ffff-000000000001"
HCAPTCHA_TEST_SECRET_KEY = "0x0000000000000000000000000000000000000000"


class MailConfig(BaseModel):
    provider: Literal["mailpit", "imap", "none"] = "none"
    api_url: str | None = None

    @field_validator("provider", mode="before")
    @classmethod
    def normalize_provider(cls, value):
        if value is None:
            return "none"
        if isinstance(value, str):
            value = value.strip().lower()
            return value or "none"
        return value

    @model_validator(mode="after")
    def check_api_url(self):
        if self.provider == "mailpit" and not self.api_url:
            raise ValueError("mail.api_url is required when mail.provider is mailpit")
        return self


class CaptchaConfig(BaseModel):
    type: Literal["recaptcha-v2", "recaptcha-v3", "turnstile", "hcaptcha"]
    test_mode: bool = True


class CaptchaKeys(BaseModel):
    g_captcha_site: str = GOOGLE_TEST_SITE_KEY
    g_captcha_secret: str = GOOGLE_TEST_SECRET_KEY
    h_captcha_site: str = HCAPTCHA_TEST_SITE_KEY
    h_captcha_secret: str = HCAPTCHA_TEST_SECRET_KEY


class PaymentConfig(BaseModel):
    gateway: Literal["citigate"]
    mode: Literal["sandbox"] = "sandbox"
    webhook_path: str


class TestUserConfig(BaseModel):
    email: str = DEFAULT_TEST_EMAIL
    password: str = DEFAULT_TEST_PASSWORD
    random_email: bool = True
    email_prefix: str = "qa"
    email_domain: str = "example.com"

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        value = value.strip()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value):
            raise ValueError("test_user.email must be a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        if not value:
            raise ValueError("test_user.password must not be empty")
        return value

    def new_email(self) -> str:
        if not self.random_email:
            return self.email
        return f"{self.email_prefix}.{secrets.token_hex(4)}@{self.email_domain}"


class LoginEnv(BaseModel):
    email: str = "QA_USER_EMAIL"
    password: str = "QA_USER_PASSWORD"


def config_template() -> dict:
    return {
        "test_user": TestUserConfig().model_dump(),
        "captcha_keys": CaptchaKeys().model_dump(),
    }


class SiteConfig(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    name: str = Field(min_length=2, max_length=150)
    stack: Literal["laravel", "php", "wordpress", "django", "fastapi", "other"]
    env: Literal["staging", "production"] = "staging"
    base_url: str
    features: list[str] = Field(default_factory=list)
    paths: dict[str, str] = Field(default_factory=dict)
    selectors: dict[str, str] = Field(default_factory=dict)
    mail: MailConfig = Field(default_factory=MailConfig)
    captcha: CaptchaConfig | None = None
    captcha_keys: CaptchaKeys = Field(default_factory=CaptchaKeys)
    payment: PaymentConfig | None = None
    test_user: TestUserConfig = Field(default_factory=TestUserConfig)
    login_env: LoginEnv = Field(default_factory=LoginEnv)
    pointers: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def apply_defaults(cls, data):
        if not isinstance(data, dict):
            return data
        data = dict(data)
        data["paths"] = {**DEFAULT_PATHS, **(data.get("paths") or {})}
        data["selectors"] = {**DEFAULT_SELECTORS, **(data.get("selectors") or {})}
        if not data.get("login_env"):
            data["login_env"] = {}
        if data.get("mail") is None:
            data["mail"] = {}
        return data

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not re.match(r"^https?://[^/\s]+(/[^\s]*)?$", value):
            raise ValueError("base_url must be like https://example.com or https://example.com/app")
        return value

    @field_validator("pointers")
    @classmethod
    def check_pointers(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip().upper() for item in value]
        invalid = [item for item in cleaned if not is_pointer(item)]
        if invalid:
            raise ValueError(f"unknown pointer format: {', '.join(invalid)}")
        duplicates = sorted({item for item in cleaned if cleaned.count(item) > 1})
        if duplicates:
            raise ValueError(f"duplicate pointers: {', '.join(duplicates)}")
        return cleaned

    @model_validator(mode="after")
    def check_consistency(self):
        problems = []

        for feature in self.features:
            for key in FEATURE_PATHS.get(feature, []):
                if key not in self.paths:
                    problems.append(f"feature '{feature}' needs paths.{key}")
            for key in FEATURE_SELECTORS.get(feature, []):
                if key not in self.selectors:
                    problems.append(f"feature '{feature}' needs selectors.{key}")

        if "captcha" in self.features and not self.captcha:
            problems.append("feature 'captcha' needs a captcha block")
        if "payment" in self.features and not self.payment:
            problems.append("feature 'payment' needs a payment block")
        if "verify" in self.features and self.mail.provider == "none":
            problems.append("feature 'verify' needs mail.provider mailpit or imap")
        if self.payment and self.env != "staging":
            problems.append("payment is allowed only when env is staging")
        if self.env != "staging" and (
            self.captcha_keys.g_captcha_secret != GOOGLE_TEST_SECRET_KEY
            or self.captcha_keys.h_captcha_secret != HCAPTCHA_TEST_SECRET_KEY
        ):
            problems.append("captcha_keys secrets other than the official test secrets are allowed only when env is staging")

        for pointer in self.pointers:
            required = feature_for(pointer)
            if required and required not in self.features:
                problems.append(f"{pointer} needs feature '{required}'")
            if pointer in CAPTCHA_FEATURE_POINTERS and "captcha" not in self.features:
                problems.append(f"{pointer} needs feature 'captcha'")
            if pointer in MAIL_POINTERS and self.mail.provider == "none":
                problems.append(f"{pointer} needs mail.provider mailpit or imap")
            if group_of(pointer) == "REG" and pointer != "REG-01":
                for key in REGISTER_SELECTORS:
                    message = f"register pointers need selectors.{key}"
                    if key not in self.selectors and message not in problems:
                        problems.append(message)
            if self.env == "production" and pointer not in PRODUCTION_ALLOWED:
                problems.append(f"{pointer} is not allowed on production")

        if problems:
            raise ValueError("; ".join(problems))
        return self