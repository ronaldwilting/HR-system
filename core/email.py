"""
Email through Microsoft Graph, sent from a shared Microsoft 365 mailbox.

Needs an Entra ID app registration with the application permission Mail.Send,
ideally limited to the shared mailbox with an application access policy.
Set EMAIL_BACKEND=core.email.GraphEmailBackend and the ENTRA_* and
GRAPH_MAIL_SENDER settings. See docs/deployment-azure.md.
"""

import logging
import os

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

GRAPH_URL = "https://graph.microsoft.com/v1.0"


class GraphEmailBackend(BaseEmailBackend):
    def _token(self):
        tenant = os.environ["ENTRA_TENANT_ID"]
        response = requests.post(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            data={
                "client_id": os.environ.get("GRAPH_CLIENT_ID") or os.environ["ENTRA_CLIENT_ID"],
                "client_secret": os.environ.get("GRAPH_CLIENT_SECRET") or os.environ["ENTRA_CLIENT_SECRET"],
                "scope": "https://graph.microsoft.com/.default",
                "grant_type": "client_credentials",
            },
            timeout=20,
        )
        response.raise_for_status()
        return response.json()["access_token"]

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        try:
            token = self._token()
        except Exception:
            logger.exception("Could not get a Microsoft Graph token for email")
            if not self.fail_silently:
                raise
            return 0
        sent = 0
        sender = settings.GRAPH_MAIL_SENDER
        for message in email_messages:
            payload = {
                "message": {
                    "subject": message.subject,
                    "body": {"contentType": "Text", "content": message.body},
                    "toRecipients": [{"emailAddress": {"address": a}} for a in message.to],
                    "ccRecipients": [{"emailAddress": {"address": a}} for a in message.cc],
                    "bccRecipients": [{"emailAddress": {"address": a}} for a in message.bcc],
                },
                "saveToSentItems": True,
            }
            try:
                response = requests.post(
                    f"{GRAPH_URL}/users/{sender}/sendMail",
                    json=payload,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=20,
                )
                response.raise_for_status()
                sent += 1
            except Exception:
                logger.exception("Sending email through Microsoft Graph failed")
                if not self.fail_silently:
                    raise
        return sent
