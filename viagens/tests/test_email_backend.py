import json
from unittest.mock import MagicMock, patch

from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.test import SimpleTestCase, override_settings

from viagens.email_backends import BrevoAPIEmailBackend


class BrevoAPIEmailBackendTest(SimpleTestCase):
    @override_settings(
        BREVO_API_KEY="xkeysib-teste-123",
        DEFAULT_FROM_EMAIL="SEMJIDH Viagens <noreply.viagens.semjidh@gmail.com>",
        EMAIL_TIMEOUT=10,
    )
    @patch("viagens.email_backends.urllib.request.urlopen")
    def test_envia_email_texto_e_html_via_api_brevo(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 201
        mock_resp.__enter__.return_value = mock_resp
        mock_urlopen.return_value = mock_resp

        msg = EmailMultiAlternatives(
            subject="Confirmação",
            body="Texto simples",
            to=["destino@example.com"],
        )
        msg.attach_alternative("<p>Texto HTML</p>", "text/html")

        backend = BrevoAPIEmailBackend()
        enviados = backend.send_messages([msg])

        self.assertEqual(enviados, 1)
        self.assertTrue(mock_urlopen.called)

        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(req.headers.get("Api-key"), "xkeysib-teste-123")

        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(
            payload["sender"],
            {"email": "noreply.viagens.semjidh@gmail.com", "name": "SEMJIDH Viagens"},
        )
        self.assertEqual(payload["to"], [{"email": "destino@example.com"}])
        self.assertEqual(payload["subject"], "Confirmação")
        self.assertEqual(payload["textContent"], "Texto simples")
        self.assertEqual(payload["htmlContent"], "<p>Texto HTML</p>")

    @override_settings(BREVO_API_KEY="")
    def test_sem_api_key_respeita_fail_silently(self):
        msg = EmailMessage(
            subject="Teste",
            body="Corpo",
            from_email="noreply@example.com",
            to=["destino@example.com"],
        )
        with self.assertRaises(ValueError):
            BrevoAPIEmailBackend(fail_silently=False).send_messages([msg])

        enviados = BrevoAPIEmailBackend(fail_silently=True).send_messages([msg])
        self.assertEqual(enviados, 0)
