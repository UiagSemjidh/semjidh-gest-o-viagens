from django.utils import timezone

from .models import PerfilUsuario, Viagem


def notificacoes_solicitacoes(request):
    total_viagens = 0
    total_cadastros = 0

    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        if user.is_superuser or user.has_perm("viagens.pode_gerenciar_viagens"):
            hoje = timezone.localdate()
            total_viagens = Viagem.objects.filter(
                status="Pendente",
                data_volta__gte=hoje,
            ).count()

        if user.is_superuser or user.has_perm("viagens.pode_aprovar_cadastros"):
            total_cadastros = PerfilUsuario.objects.filter(
                status_aprovacao="pendente",
                user__is_superuser=False,
            ).count()

    return {
        "total_solicitacoes_pendentes": total_viagens,
        "total_cadastros_pendentes": total_cadastros,
    }