from django.contrib.auth.tokens import PasswordResetTokenGenerator


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    """Token de uso único invalidado assim que o e-mail for confirmado."""

    def _make_hash_value(self, user, timestamp):
        perfil = getattr(user, "perfil", None)
        email_confirmado = perfil.email_confirmado if perfil else False
        return f"{user.pk}{timestamp}{user.email}{email_confirmado}"


email_verification_token = EmailVerificationTokenGenerator()
