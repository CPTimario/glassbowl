"""The app's emails, each rendered to HTML and plain text from the same inputs so the two can't
drift apart. The design is the Penpot file "Glassbowl", page Emails (1.1 to 1.4).

The HTML follows the usual rules for mail clients: one column at most 600 wide, tables and inline
styles, light mode only, and live text everywhere but the logo, so it still reads with images
blocked. Everything that comes from users (addresses, event names) is escaped."""

from dataclasses import dataclass
from html import escape

from glassbowl_server.integrations.email import EmailMessage

CONTACT = "hello@glassbowl.app"
TAGLINE = "Random draws anyone can check"

# The brand's light tokens. Gold appears only in the logo's ball, so it isn't here.
TEXT = "#0b1d2a"
MUTED = "#4a5d6b"
BORDER = "#d5dee5"
SURFACE = "#f4f7f9"
PRIMARY = "#0a6f6a"
WHITE = "#ffffff"

PREVIEW_FILLER = "&#847;&zwnj;&nbsp;" * 60
"""After the preheader, so inbox previews don't run on into the email's first lines."""

SANS = "Inter, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', SFMono-Regular, Menlo, Consolas, monospace"


@dataclass(frozen=True)
class SignInLink:
    to: str
    link: str
    minutes: int


@dataclass(frozen=True)
class OperatorInvite:
    to: str
    inviter: str
    event_name: str


def sign_in_link(email: SignInLink, app_url: str) -> EmailMessage:
    minutes = f"{email.minutes} minutes"
    to = _bold(email.to)
    card = "".join(
        [
            _heading("Sign in to Glassbowl"),
            _paragraph(f"Use the button below to sign in as {to}."),
            _button("Sign in to Glassbowl", email.link),
            _note(f"The link works once, for {minutes}.", bottom=24),
            _fallback("Button not working? Paste this link into your browser:", email.link),
            _divider(),
            _note(
                "Didn't ask to sign in? You can ignore this email. Nobody can get in without the"
                f" link, and it stops working in {minutes}."
            ),
        ]
    )
    text = _text(
        app_url,
        "Sign in to Glassbowl",
        f"Use this link to sign in as {email.to}:",
        email.link,
        f"The link works once, for {minutes}.",
        "Didn't ask to sign in? You can ignore this email.\nNobody can get in without the link.",
    )
    preheader = f"Sign in as {email.to}. The link works once, for {minutes}."
    return EmailMessage(
        to=email.to,
        subject="Your Glassbowl sign-in link",
        body=text,
        html=_page(preheader, card, app_url),
    )


def operator_invite(email: OperatorInvite, app_url: str) -> EmailMessage:
    """Links to the ordinary sign-in page, not a one-time link: the invite stands even if this
    email is lost."""
    sign_in = f"{app_url}/sign-in"
    note = (
        "Don't know who this is? You can ignore this email, and the event's owner can remove"
        " you. Nobody can sign in as you without a link sent to this address."
    )
    card = "".join(
        [
            _heading(f"You're an operator on {escape(email.event_name)}"),
            _paragraph(
                f"{_bold(email.inviter)} added you as an operator of {_bold(email.event_name)}."
                f" Sign in with this email address, {_bold(email.to)}, to help run its draws."
            ),
            _button("Sign in to Glassbowl", sign_in),
            _fallback("Button not working? Go to:", sign_in),
            _divider(),
            _note(note),
        ]
    )
    text = _text(
        app_url,
        f"You're an operator on {email.event_name}",
        f"{email.inviter} added you as an operator of {email.event_name}. Sign in with this"
        f" email address, {email.to}, to help run its draws:",
        sign_in,
        note,
    )
    preheader = f"{email.inviter} added you to {email.event_name}. Sign in to help run its draws."
    return EmailMessage(
        to=email.to,
        subject="You're an operator on Glassbowl",
        body=text,
        html=_page(preheader, card, app_url),
    )


def _text(app_url: str, *paragraphs: str) -> str:
    """The plain-text version: the same words, each link on a line of its own."""
    footer = f"--\nGlassbowl · {TAGLINE}\n{app_url} · {CONTACT}"
    return "\n\n".join([*paragraphs, footer]) + "\n"


def _bold(value: str) -> str:
    return f'<strong style="font-weight:600;">{escape(value)}</strong>'


def _heading(html: str) -> str:
    return (
        f'<h1 class="heading" style="margin:0 0 16px;font-family:{SANS};font-size:32px;'
        f'line-height:1.2;font-weight:700;color:{TEXT};">{html}</h1>'
    )


def _paragraph(html: str) -> str:
    return (
        f'<p style="margin:0 0 24px;font-family:{SANS};font-size:16px;line-height:1.5;'
        f'color:{TEXT};">{html}</p>'
    )


def _note(html: str, bottom: int = 0) -> str:
    return (
        f'<p style="margin:0 0 {bottom}px;font-family:{SANS};font-size:14px;line-height:1.5;'
        f'font-weight:500;color:{MUTED};">{html}</p>'
    )


def _button(label: str, href: str) -> str:
    """A padded link in a table cell: no image and no VML, at least 44 px high."""
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0"'
        ' style="margin:0 0 16px;border-collapse:separate;">'
        f'<tr><td bgcolor="{PRIMARY}" style="border-radius:8px;background:{PRIMARY};">'
        f'<a href="{escape(href)}" style="display:inline-block;padding:12px 24px;'
        f"font-family:{SANS};font-size:16px;line-height:24px;font-weight:600;color:{WHITE};"
        f'text-decoration:none;border-radius:8px;">{escape(label)}</a>'
        "</td></tr></table>"
    )


def _fallback(lead: str, href: str) -> str:
    link = (
        f'<a href="{escape(href)}" style="font-family:{MONO};font-size:13px;font-weight:500;'
        f'color:{PRIMARY};text-decoration:none;word-break:break-all;">{escape(href)}</a>'
    )
    return _note(f"{escape(lead)}<br>{link}", bottom=24)


def _divider() -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"'
        ' style="margin:0 0 24px;"><tr>'
        f'<td style="border-top:1px solid {BORDER};font-size:0;line-height:0;">&nbsp;</td>'
        "</tr></table>"
    )


def _lockup(app_url: str) -> str:
    """The symbol (the only image: a 2x PNG served by the web app) and the wordmark as text."""
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td style="padding:0 10px 0 0;vertical-align:middle;">'
        f'<img src="{escape(app_url)}/email/logo@2x.png" width="28" height="28" alt="Glassbowl"'
        ' style="display:block;border:0;outline:none;"></td>'
        f'<td style="vertical-align:middle;font-family:{SANS};font-size:19px;font-weight:600;'
        f'color:{TEXT};">glassbowl</td>'
        "</tr></table>"
    )


def _footer(app_url: str) -> str:
    style = f"margin:0;font-family:{SANS};font-size:12px;line-height:1.4;font-weight:500;"
    link = f"color:{MUTED};text-decoration:underline;"
    site = escape(app_url.removeprefix("https://").removeprefix("http://"))
    return (
        f'<p style="{style}color:{MUTED};">Glassbowl · {TAGLINE} ·'
        f' <a href="{escape(app_url)}" style="{link}">{site}</a></p>'
        f'<p style="{style}color:{MUTED};">Questions?'
        f' <a href="mailto:{CONTACT}" style="{link}">{CONTACT}</a></p>'
    )


def _page(preheader: str, card: str, app_url: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>Glassbowl</title>
<style>
:root {{ color-scheme: light; supported-color-schemes: light; }}
@media (max-width: 480px) {{
  .card {{ padding: 24px !important; }}
  .heading {{ font-size: 24px !important; }}
}}
</style>
</head>
<body style="margin:0;padding:0;background:{SURFACE};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;\
mso-hide:all;">{escape(preheader)}{PREVIEW_FILLER}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
 bgcolor="{SURFACE}" style="background:{SURFACE};">
<tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
 style="max-width:600px;">
<tr><td style="padding:0 0 24px;">{_lockup(app_url)}</td></tr>
<tr><td class="card" bgcolor="{WHITE}" style="padding:40px;background:{WHITE};\
border:1px solid {BORDER};border-radius:12px;">{card}</td></tr>
<tr><td style="padding:24px 0 0;">{_footer(app_url)}</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""
