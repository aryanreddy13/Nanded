"""Mail through a Gmail account, for an office without a domain of its own: Resend writes to strangers only from a verified
domain. It stands in for Resend's web address and takes the same messages, so whoever sends mail does not know the way."""
import base64
import json
import mimetypes
import smtplib
from email.message import EmailMessage
from email.utils import formataddr

import httpx

from app.config import Settings


class GmailTransport(httpx.BaseTransport):
    def __init__(self, address: str, password: str):
        self.address, self._password = address, password.replace(" ", "")  # Google shows an app password in groups of four

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        mail, m = json.loads(request.read()), EmailMessage()
        m["From"], m["To"], m["Subject"] = formataddr(("Nyaya Setu", self.address)), ", ".join(mail["to"]), mail["subject"]
        m.set_content(mail["text"])
        if mail.get("html"):
            m.add_alternative(mail["html"], subtype="html")
        for a in mail.get("attachments") or []:
            kind, data = (mimetypes.guess_type(a["filename"])[0] or "application/octet-stream").split("/"), base64.b64decode(a["content"])
            if a.get("content_id") and mail.get("html"):  # shown inside the letter
                m.get_body(("html",)).add_related(data, maintype=kind[0], subtype=kind[1], cid=f"<{a['content_id']}>", filename=a["filename"], disposition="inline")
            else:
                m.add_attachment(data, maintype=kind[0], subtype=kind[1], filename=a["filename"])
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
                server.login(self.address, self._password)
                server.send_message(m)
        except smtplib.SMTPAuthenticationError:
            return httpx.Response(401, request=request)
        except smtplib.SMTPException:
            return httpx.Response(422, request=request)
        except OSError as e:
            raise httpx.ConnectError(type(e).__name__, request=request) from None
        return httpx.Response(200, request=request)


def way(settings: Settings) -> tuple[str, str, httpx.BaseTransport | None] | None:
    """(key, sender, transport) for a mailer: Gmail when it is set up, else Resend, else none."""
    address, password = (settings.gmail_address or "").strip(), (settings.gmail_app_password or "").strip()
    if address and password:
        return "gmail", address, GmailTransport(address, password)
    return (settings.resend_api_key, settings.emergency_from, None) if settings.resend_api_key else None


def why(status: int) -> str:
    """What to do about a refusal, for the log."""
    return {401: " (Gmail did not accept the address or the app password)",
            403: " (Resend writes to addresses other than your own only from a domain verified at resend.com/domains; or set GMAIL_ADDRESS and GMAIL_APP_PASSWORD)"}.get(status, "")
