"""Settings, read from the environment (prefix ``GLASSBOWL_``) or a local ``.env`` file."""

from datetime import timedelta
from typing import Annotated, Self

from pydantic import PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from glassbowl_draw.drand import PERIOD_SECONDS
from glassbowl_server.email import DEFAULT_SENDER
from glassbowl_server.plans import FREE_EVENTS_PER_MONTH
from glassbowl_server.rate_limits import Rate, RateSetting

RateEnv = Annotated[RateSetting, NoDecode]
"""Read from the environment as written (``5/15m``), not as JSON."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GLASSBOWL_", env_file=".env", extra="ignore")

    database_url: PostgresDsn
    """Async SQLAlchemy URL the app connects with (required). Its login is a member of the
    ``glassbowl_app`` role, which can't change the audit log. Locally it comes from ``.env``."""

    migration_database_url: PostgresDsn | None = None
    """URL for migrations, as the schema owner; defaults to ``database_url``."""

    listen_database_url: PostgresDsn | None = None
    """URL for the live stream's ``LISTEN`` connection; defaults to ``database_url``. ``LISTEN``
    needs a session-level connection, so with Neon this is the direct endpoint, not the pooler."""

    app_url: str = "http://localhost:5173"
    """Where the web app runs: sign-in links point at ``{app_url}/sign-in?token=...``, and its
    origin is the one CORS lets call the API with the session cookie."""

    extra_cors_origins: list[str] = []
    """More origins allowed to call the API with credentials, beyond ``app_url``'s. Empty in
    production: ``www.glassbowl.app`` redirects to the app, and preview deployments on
    ``pages.dev`` are cross-site, so the session cookie wouldn't reach the API from them."""

    sign_in_link_lifetime: timedelta = timedelta(minutes=15)
    session_lifetime: timedelta = timedelta(days=30)

    beacon_lead: timedelta = timedelta(seconds=10)
    """How far ahead a commitment's drand round is: enough to log and publish the commitment
    before anyone can know the randomness."""

    beacon_min_lead: timedelta = timedelta(seconds=3)
    """The least lead a commitment may have when it's logged. Below it (a slow replay or
    database), the draw is refused and can be retried."""

    beacon_unavailable_after: timedelta = timedelta(minutes=2)
    """How long after its round is due a batch waits for drand before it is voided."""

    resolver_interval: timedelta = timedelta(seconds=1)
    """How often the resolver retries while a due batch is waiting for its beacon. With nothing
    pending it doesn't poll at all (see ``draws/resolver.py``)."""

    version_cache_ttl: timedelta = timedelta(seconds=1)
    """How long each event's public version is held in memory between database reads."""

    resolver_enabled: bool = True
    """Run the in-process task that resolves due batches. Tests turn it off and call it."""

    retention_sweep_every: timedelta = timedelta(hours=1)
    """How often, at most, the retention sweep looks for private columns due for deletion. It
    runs only when a request uses the database, never on a timer (``services/retention.py``)."""

    retention_enabled: bool = True
    """Run the retention sweep when requests come in. Tests turn it off and call it."""

    fixture_beacons: bool = False
    """Draw against stand-in beacons this server makes up on drand's schedule, instead of drand
    (``draws/beacons.py``). Local development only: anyone can predict those beacons."""

    secure_cookies: bool = True
    """Send the session cookie over HTTPS only. Turn off only for local HTTP."""

    log_emails: bool = False
    """Write outgoing email, sign-in links included, to the log instead of sending it. Local
    development only: anyone who can read the log could sign in as anyone."""

    resend_api_key: SecretStr | None = None
    """A Resend API key with sending access only (``re_…``): sign-in links and other email go
    through Resend's HTTPS API. Required wherever the app is deployed."""

    email_sender: str = DEFAULT_SENDER
    """The From address, on the domain verified in Resend."""

    stripe_api_key: SecretStr | None = None
    """Stripe key for creating Checkout Sessions: a restricted key (``rk_…``) that may write
    Checkout Sessions. Without it, "Upgrade this event" answers that payments aren't set up."""

    stripe_webhook_secret: SecretStr | None = None
    """The webhook endpoint's signing secret (``whsec_…``). Without it, the webhook refuses
    every delivery."""

    stripe_event_pass_price: str | None = None
    """The Event Pass's one-time Price ID (``price_…``)."""

    # Free-tier abuse limits. Each is an environment variable, so changing one needs a restart
    # with the new value, not a new build. Rates are written like 5/15m or 30/h.

    free_events_per_month: RateEnv = FREE_EVENTS_PER_MONTH
    """How many events still on the free plan one account may have started in any 30 days. Every
    new event starts free, so this caps creating events too; one since put on a paid plan stops
    counting."""

    sign_in_rate_per_email: RateEnv = Rate(5, timedelta(minutes=15))
    """Sign-in links emailed to one inbox (``+tags`` ignored), so nobody can flood it. Over it,
    the request is answered as usual but nothing more is sent: the recent links are there."""

    sign_in_rate_per_ip: RateEnv = Rate(30, timedelta(hours=1))
    """Sign-in links asked for from one IP address (an IPv6 /64), against bulk sign-ups."""

    sign_in_rate_overall: RateEnv = Rate(90, timedelta(days=1))
    """Sign-in links sent in all, kept under the email provider's daily quota (Resend's free
    plan sends 100 a day) so other email still goes out. Raise it with the plan."""

    import_rate_per_account: RateEnv = Rate(60, timedelta(hours=1))
    """List uploads (inspect, import and paste) by one account. Counted once the upload has
    arrived, so it limits the parsing, not the bandwidth (``body_limit.py`` caps that)."""

    trust_forwarded_for: bool = False
    """Take the client's address from the last ``X-Forwarded-For`` entry, the one the hosting
    platform's own proxy adds (Render's). Off locally, where nothing adds it."""

    client_ip_header: str | None = None
    """A header with the client's address set by a proxy in front of the platform, such as
    ``CF-Connecting-IP`` for Cloudflare. Trusted only with ``edge_secret``."""

    edge_secret: SecretStr | None = None
    """A secret the proxy in front sends as ``X-Glassbowl-Edge`` (a Cloudflare Transform Rule).
    ``client_ip_header`` is trusted only on requests that carry it, since anyone can reach the
    platform's own address directly and send any header they like."""

    @model_validator(mode="after")
    def _fixture_beacons_local_only(self) -> Self:
        # Draws against predictable beacons go into an append-only log for good: refuse them
        # wherever the app looks deployed (HTTPS cookies or an HTTPS app).
        if self.fixture_beacons and (self.secure_cookies or self.app_url.startswith("https://")):
            raise ValueError(
                "fixture_beacons is for local development only: turn off secure_cookies and"
                " serve the app over plain HTTP to use it"
            )
        return self

    @model_validator(mode="after")
    def _log_emails_local_only(self) -> Self:
        # A sign-in link in a log signs in whoever reads it: never where the app looks deployed.
        if self.log_emails and (self.secure_cookies or self.app_url.startswith("https://")):
            raise ValueError(
                "log_emails is for local development only: set GLASSBOWL_RESEND_API_KEY to send"
                " email, or turn off secure_cookies and serve the app over plain HTTP"
            )
        return self

    @model_validator(mode="after")
    def _min_lead_fits(self) -> Self:
        # A commitment's lead starts up to a period short of beacon_lead; below the minimum,
        # every draw would be refused.
        period = timedelta(seconds=PERIOD_SECONDS)
        if self.beacon_min_lead > self.beacon_lead - 2 * period:
            raise ValueError(
                "beacon_min_lead must be at least two drand periods (6 s) below beacon_lead"
            )
        return self
