from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCALES = ("fa", "en")


class Settings(BaseSettings):
    """All configuration comes from HK_* environment variables. Development, test and production stay separate:
    `env` selects the behaviour, and production refuses the development defaults."""

    model_config = SettingsConfigDict(env_prefix="HK_", env_file=".env", extra="ignore")

    env: str = "dev"  # dev | test | prod
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/hamkhuneh"
    redis_url: str = "redis://localhost:6379/0"

    # Public URL of the web app (email links) and the origins allowed to send writes.
    app_url: str = "http://localhost:3000"
    allowed_origins: list[str] = ["http://localhost:3000"]
    # X-Forwarded-For is only believed from these networks (the Next.js server proxies /api).
    trusted_proxies: list[str] = ["127.0.0.1/32", "::1/128"]

    # Keys hashes of internet addresses kept for abuse detection (never the addresses themselves). Set in production.
    secret_key: str = "dev-only-secret-change-me"

    session_cookie: str = "hk_session"
    session_ttl_hours: int = 24 * 30
    session_cookie_secure: bool = False

    verify_token_ttl_hours: int = 24
    reset_token_ttl_minutes: int = 60
    email_change_ttl_hours: int = 24

    # Email: "smtp" (Mailpit in development), "console" or "memory" (tests and end-to-end runs).
    email_backend: str = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_tls: bool = False
    email_from: str = "Hamkhuneh <no-reply@hamkhuneh.local>"
    # Marketing mail (newsletter, promotions) is sent from its own address so it never shares reputation with account
    # and ticket mail. Empty: the address above.
    marketing_email_from: str = ""

    # Rate limits: "<count>/<seconds>"
    rl_login: str = "10/60"
    rl_register: str = "5/600"
    rl_email: str = "3/600"
    rl_upload: str = "30/600"
    rl_report: str = "20/600"
    rl_search: str = "120/60"
    rl_locate: str = "20/600"
    rl_review: str = "10/3600"
    rl_claim: str = "5/86400"
    rl_sms: str = "3/3600"
    rl_track: str = "60/60"
    rl_business: str = "10/86400"
    rl_organizer: str = "5/86400"
    rl_event: str = "60/86400"
    rl_follow: str = "60/600"
    rl_mfa: str = "5/900"  # administrator sign-in and step-up codes per account
    # Community (Phase 8): group posts and comments, group proposals, referral and group invitations, history beacons.
    rl_post: str = "10/3600"
    rl_comment: str = "40/3600"
    rl_group: str = "3/86400"
    rl_invite: str = "10/86400"
    rl_history: str = "120/600"
    # Analytics (Phase 9): report exports per account; search result clicks and offer beacons per address.
    rl_export: str = "10/600"
    login_max_failures: int = 5
    login_lockout_seconds: int = 900

    # The first super administrator, created by `python -m app.seed` when both are set. Nothing else is seeded.
    admin_email: str | None = None
    admin_password: str | None = None

    # Uploaded files: a private folder outside the web root, served only through the API (see app/services/storage).
    storage_backend: str = "local"
    media_root: str = "var/media"

    # Optional: a MaxMind-format database (e.g. GeoLite2 City) for "find my city from my internet address".
    # Its licence is the operator's to accept; leave empty to switch the option off.
    geoip_db: str = ""

    # Text messages (phone codes for claiming a listing): "none" (off), "console", "memory" (tests and end-to-end
    # runs) or "twilio" with the three TWILIO settings. The phone method is offered only when this isn't "none".
    sms_backend: str = "none"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from: str = ""  # a Twilio number in E.164 form, or a Messaging Service SID (MG…)

    # Optional: keep the GeoLite2 file up to date with a weekly worker job (MaxMind account and licence key).
    maxmind_account_id: str = ""
    maxmind_license_key: str = ""
    maxmind_edition: str = "GeoLite2-City"

    # Payments (Phase 6): "none" (nothing can be bought), "stripe" (with the two keys below, from the environment only)
    # or "fake" (development and end-to-end runs: a local checkout page and signed fake events; refused in production).
    payment_backend: str = "none"
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    # Native ticketing (Phase 7): organizers are paid through Stripe Connect (Express accounts). Events about their
    # accounts and payouts come to a second webhook endpoint ("Connect" events) signed with this secret.
    stripe_connect_webhook_secret: str = ""

    # Browser push notifications (Phase 8, Web Push with VAPID). The key pair is generated once by the operator
    # (`npx web-push generate-vapid-keys`) and set in the environment; the subject is a mailto: or https: contact.
    # Until all three are set, push is "not available".
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""

    # Background jobs: "saq" (Redis queue, `python -m app.worker`) or "inline" (tests: run immediately).
    queue: str = "saq"

    @property
    def is_dev(self) -> bool:
        return self.env in ("dev", "test")

    @model_validator(mode="after")
    def _production_safety(self) -> "Settings":
        if self.env == "prod":
            if not self.session_cookie_secure:
                raise ValueError("HK_SESSION_COOKIE_SECURE must be true in production.")
            if self.email_backend in ("memory", "console"):
                raise ValueError("HK_EMAIL_BACKEND must be smtp in production.")
            if self.secret_key == "dev-only-secret-change-me" or len(self.secret_key) < 32:
                raise ValueError("HK_SECRET_KEY must be set to a random value of at least 32 characters in production.")
            if self.queue != "saq":
                raise ValueError("HK_QUEUE must be saq in production.")
            if self.sms_backend in ("memory", "console"):
                raise ValueError("HK_SMS_BACKEND must be none or twilio in production.")
            if self.sms_backend == "twilio" and not (self.twilio_account_sid and self.twilio_auth_token and self.twilio_from):
                raise ValueError("HK_SMS_BACKEND=twilio needs HK_TWILIO_ACCOUNT_SID, HK_TWILIO_AUTH_TOKEN and HK_TWILIO_FROM.")
            if self.payment_backend == "fake":
                raise ValueError("HK_PAYMENT_BACKEND must be none or stripe in production.")
            if self.payment_backend == "stripe" and not (self.stripe_secret_key and self.stripe_webhook_secret):
                raise ValueError("HK_PAYMENT_BACKEND=stripe needs HK_STRIPE_SECRET_KEY and HK_STRIPE_WEBHOOK_SECRET.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
