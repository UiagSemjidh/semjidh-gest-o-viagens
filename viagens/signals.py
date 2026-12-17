from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.db.models.signals import post_save
from django.dispatch import receiver

from .audit import registrar_auditoria
from .models import PerfilUsuario

User = get_user_model()


@receiver(post_save, sender=User)
def garantir_perfil_usuario(sender, instance, created, **kwargs):
    """Garante que todo User possua PerfilUsuario vinculado."""
    if created:
        if instance.is_superuser:
            PerfilUsuario.objects.get_or_create(
                user=instance,
                defaults={
                    "nome_completo": instance.get_full_name() or instance.username,
                    "email_confirmado": True,
                    "aprovado": True,
                    "status_aprovacao": "aprovado",
                },
            )
        else:
            PerfilUsuario.objects.get_or_create(
                user=instance,
                defaults={
                    "nome_completo": instance.get_full_name() or "",
                    "email_confirmado": False,
                    "aprovado": False,
                    "status_aprovacao": "pendente",
                },
            )
    elif instance.is_superuser:
        perfil, _ = PerfilUsuario.objects.get_or_create(user=instance)
        if not perfil.email_confirmado or not perfil.aprovado or perfil.status_aprovacao != "aprovado":
            perfil.email_confirmado = True
            perfil.aprovado = True
            perfil.status_aprovacao = "aprovado"
            perfil.save(update_fields=["email_confirmado", "aprovado", "status_aprovacao"])


@receiver(user_logged_in)
def auditar_login(sender, request, user, **kwargs):
    registrar_auditoria(
        acao="LOGIN",
        descricao=f"Usuário '{user.username}' realizou login no sistema.",
        usuario=user,
        request=request,
        objeto=user,
    )


@receiver(user_logged_out)
def auditar_logout(sender, request, user, **kwargs):
    if user is None:
        return
    registrar_auditoria(
        acao="LOGOUT",
        descricao=f"Usuário '{user.username}' encerrou a sessão (logout).",
        usuario=user,
        request=request,
        objeto=user,
    )
