"""Alerts in Slack or Discord, through an "incoming webhook": a secret address that posts
whatever is sent to it into one channel.

Like the checker, this makes our server call an address that a user typed. Here we know who
should be called, so the rule can be stricter: only Slack and Discord, nobody else.
"""

from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings

SERVICES = {  # host -> (name, start of the path)
    "hooks.slack.com": ("Slack", "/services/"),
    "discord.com": ("Discord", "/api/webhooks/"),
    "discordapp.com": ("Discord", "/api/webhooks/"),
}
TEST_CHAT = "Test chat"  # the demo service, see demo/target.py


class ChatError(Exception):
    """`final` means that trying again cannot help."""

    def __init__(self, final: bool):
        super().__init__("final" if final else "temporary")
        self.final = final


def service_name(url: str) -> str | None:
    """Whose webhook this is, or None when it is not one we accept."""
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return None
    if parts.username or parts.password:
        return None
    if parts.scheme in ("http", "https") and host in get_settings().allowed_private_hosts:
        return TEST_CHAT
    name, path = SERVICES.get(host, (None, ""))
    safe = parts.scheme == "https" and port in (None, 443) and parts.path.startswith(path)
    return name if safe else None


def send(url: str, text: str) -> None:
    name = service_name(url)
    if name is None:
        raise ChatError(final=True)
    if name == "Discord":
        # allowed_mentions: a service named "@everyone" must not wake everyone up.
        payload = {"content": text[:1900], "allowed_mentions": {"parse": []}}
    else:  # Slack reads <!channel> as a mention, so these three characters are escaped
        safe = text[:3000].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        payload = {"text": safe}
    try:
        with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
            status = client.post(url, json=payload).status_code
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise ChatError(final=False) from exc
    if not 200 <= status < 300:
        # 429 and 5xx pass. Other answers, such as 404, mean that the webhook was removed.
        raise ChatError(final=status != 429 and status < 500)
