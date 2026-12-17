import json
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class BrevoAPIEmailBackend(BaseEmailBackend):
    """
    Backend de e-mail via API HTTP/HTTPS da Brevo (porta 443),
    compatível com ambientes que bloqueiam portas SMTP (ex.: Render Free Tier).
    """

    api_url = "https://api.brevo.com/v3/smtp/email"

    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = getattr(settings, "BREVO_API_KEY", "") or ""
        self.timeout = getattr(settings, "EMAIL_TIMEOUT", 10) or 10

    def _formatar_endereco(self, valor):
        nome, email = parseaddr(valor or "")
        if not email:
            return None
        item = {"email": email}
        if nome:
            item["name"] = nome
        return item

    def _montar_payload(self, email_message):
        sender = self._formatar_endereco(email_message.from_email or settings.DEFAULT_FROM_EMAIL)
        if not sender:
            raise ValueError("Remetente de e-mail inválido ou não configurado.")

        destinatarios = [
            item
            for addr in (email_message.to or [])
            if (item := self._formatar_endereco(addr)) is not None
        ]
        if not destinatarios:
            raise ValueError("Nenhum destinatário válido informado.")

        payload = {
            "sender": sender,
            "to": destinatarios,
            "subject": email_message.subject or "",
        }

        if email_message.cc:
            cc = [item for addr in email_message.cc if (item := self._formatar_endereco(addr)) is not None]
            if cc:
                payload["cc"] = cc

        if email_message.bcc:
            bcc = [item for addr in email_message.bcc if (item := self._formatar_endereco(addr)) is not None]
            if bcc:
                payload["bcc"] = bcc

        if email_message.reply_to:
            reply_to = self._formatar_endereco(email_message.reply_to[0])
            if reply_to:
                payload["replyTo"] = reply_to

        html_body = None
        for content, mimetype in getattr(email_message, "alternatives", []) or []:
            if mimetype == "text/html":
                html_body = content
                break

        if getattr(email_message, "content_subtype", "plain") == "html":
            payload["htmlContent"] = email_message.body or ""
        else:
            payload["textContent"] = email_message.body or ""
            if html_body is not None:
                payload["htmlContent"] = html_body

        return payload

    def _enviar_mensagem(self, email_message):
        if not self.api_key:
            raise ValueError("BREVO_API_KEY não configurada.")

        payload = self._montar_payload(email_message)
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.api_url,
            data=body,
            method="POST",
            headers={
                "accept": "application/json",
                "content-type": "application/json",
                "api-key": self.api_key,
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            if resp.status < 200 or resp.status >= 300:
                raise RuntimeError(f"Erro na API Brevo: status {resp.status}")

    def send_messages(self, email_messages):
        if not email_messages:
            return 0

        enviados = 0
        for message in email_messages:
            try:
                self._enviar_mensagem(message)
                enviados += 1
            except (urllib.error.URLError, urllib.error.HTTPError, ValueError, RuntimeError):
                if not self.fail_silently:
                    raise
        return enviados
