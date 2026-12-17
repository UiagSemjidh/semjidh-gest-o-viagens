from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

User = get_user_model()


def buscar_usuario_por_identificador(identificador):
    """Localiza usuário por username exato/case-insensitive ou e-mail."""
    identificador = (identificador or "").strip()
    if not identificador:
        return None
    user = User.objects.filter(username=identificador).first()
    if user:
        return user
    return User.objects.filter(Q(username__iexact=identificador) | Q(email__iexact=identificador)).first()


class AprovacaoModelBackend(ModelBackend):
    """
    Backend de autenticação que exige e-mail confirmado e aprovação administrativa
    para contas comuns (não superusuários).
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None

        user = buscar_usuario_por_identificador(username)
        if user is None:
            # Executa hash padrão para mitigar timing attack
            User().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

    def user_can_authenticate(self, user):
        if not super().user_can_authenticate(user):
            return False
        if user.is_superuser:
            return True
        perfil = getattr(user, "perfil", None)
        return bool(perfil and perfil.pode_fazer_login)
