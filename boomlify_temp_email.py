"""boomlify_temp_email.py
=================================
Utility module that wraps the **Boomlify 临时邮箱 API** (v1).

Features provided:
* Create a temporary email address (optionally with a custom username,
  expiration time and custom verified domain).
* Poll the mailbox for incoming messages and return the most recent one.
* Simple command‑line interface for quick manual testing.

The implementation follows the public API documented at
https://boomlify.com/zh/temp-mail-api-docs (Base URL: ``https://v1.boomlify.com``).

Usage example (as a library)::

    from boomlify_temp_email import BoomlifyClient
    client = BoomlifyClient(api_key="api_01c30f74666e8ad5fa0b36ae0672dffa645f22957134681766d262f64518fd8d")
    mailbox = client.create_email(custom_username="demo", time="1hour",
                                 domain="mail.yourdomain.com")
    print("Temporary address:", mailbox["email"])
    # send an email to mailbox["email"] using any SMTP service
    msg = client.wait_for_message(mailbox["id"], timeout=60)
    print("Received subject:", msg["subject"])

Running the module directly provides a tiny demo::

    python boomlify_temp_email.py YOUR_API_KEY

Replace ``YOUR_API_KEY`` with the key you obtained from the Boomlify dashboard.
"""

from __future__ import annotations

import sys
import time
from typing import Any, Dict, List, Optional

import requests

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_URL = "https://v1.boomlify.com"


class BoomlifyError(RuntimeError):
    """Custom exception for Boomlify API errors."""


class BoomlifyClient:
    """Thin wrapper around the Boomlify temporary‑mail HTTP API.

    Parameters
    ----------
    api_key: str
        The ``X-API-Key`` value obtained from the Boomlify dashboard.
    timeout: float, optional
        Global request timeout (seconds). Default is 10 s.
    """

    def __init__(self, api_key: str, timeout: float = 10.0) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "X-API-Key": self.api_key,
            "Content-Type": "application/json",
        })

    # ---------------------------------------------------------------------
    # Helper methods
    # ---------------------------------------------------------------------
    def _handle_response(self, resp: requests.Response) -> Dict[str, Any]:
        """Raise on HTTP error and return JSON payload.

        The Boomlify API returns JSON on success and also on most error
        responses.  When ``resp.ok`` is ``False`` we raise a ``BoomlifyError``
        containing the status code and the server‑provided message.
        """
        if resp.ok:
            # ``resp.json()`` may raise if body is empty – treat as empty dict
            try:
                return resp.json()
            except ValueError:
                return {}
        try:
            err = resp.json()
        except ValueError:
            err = resp.text
        raise BoomlifyError(f"Boomlify API error {resp.status_code}: {err}")

    # ---------------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------------
    def create_email(
        self,
        custom_username: Optional[str] = None,
        time_: Optional[str] = None,
        domain: Optional[str] = None,
        create_as_dashboard: bool = False,
    ) -> Dict[str, Any]:
        """Create a new temporary email address.

        Parameters
        ----------
        custom_username: str, optional
            Desired mailbox prefix (e.g. ``john.doe``). Must satisfy API rules.
        time_: str, optional
            Expiration period – one of ``10min``, ``1hour``, ``1day`` or
            ``permanent``. ``None`` defaults to the service default.
        domain: str, optional
            A verified custom domain from your Boomlify account. If omitted a
            random public domain will be used.
        create_as_dashboard: bool, default ``False``
            When ``True`` a *dashboard* mailbox (fixed 2‑month expiry) is
            created. This consumes 15 credits and requires a paid tier.
        """
        params: Dict[str, str] = {}
        if custom_username:
            params["custom_username"] = custom_username
        if time_:
            params["time"] = time_
        if domain:
            params["domain"] = domain
        if create_as_dashboard:
            params["create_as_dashboard"] = "true"

        url = f"{BASE_URL}/api/v1/emails/create"
        resp = self.session.post(url, params=params, timeout=self.timeout)
        return self._handle_response(resp)

    def list_messages(self, mailbox_id: str) -> List[Dict[str, Any]]:
        """Return all messages currently stored for a mailbox.

        ``mailbox_id`` is the ``id`` field returned from :meth:`create_email`.
        """
        url = f"{BASE_URL}/api/v1/emails/{mailbox_id}/messages"
        resp = self.session.get(url, timeout=self.timeout)
        data = self._handle_response(resp)
        # API returns ``{"messages": [...]}``
        return data.get("messages", [])

    def wait_for_message(
        self,
        mailbox_id: str,
        timeout: int = 60,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """Poll the mailbox until at least one message arrives.

        Parameters
        ----------
        mailbox_id: str
            Identifier of the mailbox (returned by ``create_email``).
        timeout: int, default ``60`` seconds
            Maximum time to wait before raising ``TimeoutError``.
        poll_interval: float, default ``2.0`` seconds
            How often to query the API.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            msgs = self.list_messages(mailbox_id)
            if msgs:
                return msgs[0]  # return the newest message
            time.sleep(poll_interval)
        raise TimeoutError(
            f"No message received for mailbox {mailbox_id} within {timeout}s"
        )


# ---------------------------------------------------------------------------
# Simple command‑line entry point for ad‑hoc testing
# ---------------------------------------------------------------------------
def _cli() -> None:
    if len(sys.argv) < 2:
        print("Usage: python boomlify_temp_email.py <API_KEY> [username] [domain]")
        sys.exit(1)

    api_key = sys.argv[1]
    username = sys.argv[2] if len(sys.argv) > 2 else None
    domain = sys.argv[3] if len(sys.argv) > 3 else None

    client = BoomlifyClient(api_key)
    print("Creating temporary mailbox …")
    try:
        mailbox = client.create_email(custom_username=username, time_="10min", domain=domain)
    except BoomlifyError as e:
        print("Failed to create mailbox:", e)
        sys.exit(1)

    print("Temporary address:", mailbox["email"], "(expires:", mailbox["expires_at"], ")")
    print("Now you can send an email to this address. Waiting for the first message …")
    try:
        msg = client.wait_for_message(mailbox["id"], timeout=120)
        print("--- Received message -------------------------------------------------")
        print("From   :", msg.get("from"))
        print("Subject:", msg.get("subject"))
        print("Text   :", msg.get("text"))
        print("--------------------------------------------------------------------")
    except Exception as exc:
        print("No message received or error while polling:", exc)


if __name__ == "__main__":
    _cli()
