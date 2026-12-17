from datetime import datetime, time, timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from viagens.models import LogAuditoria, Viagem


def atualizar_status_automaticos_viagens():
    """
    1. Cancela viagens 'Pendente' após 30 min do horário de partida (ou 2h se for excepcional).
    2. Conclui viagens 'Atribuída' após o horário de retorno (real ou previsto).
    """
    agora = timezone.localtime(timezone.now())
    tz = timezone.get_current_timezone()

    # --- 1. CANCELAMENTO AUTOMÁTICO (Pendente) ---
    limite_cancelamento = agora - timedelta(minutes=30)
    pendentes = Viagem.objects.filter(
        status="Pendente",
        data_ida__lte=agora.date(),
    ).only("id", "destino", "data_ida", "horario_ida", "excepcional")

    viagens_cancelar = []
    for viagem in pendentes:
        hora_partida = viagem.horario_ida or time(23, 59)
        dt_partida = timezone.make_aware(
            datetime.combine(viagem.data_ida, hora_partida),
            tz,
        )

        if viagem.excepcional:
            if agora >= dt_partida + timedelta(hours=2):
                viagens_cancelar.append(viagem)
        else:
            if dt_partida <= limite_cancelamento:
                viagens_cancelar.append(viagem)

    canceladas_count = 0
    if viagens_cancelar:
        ids_cancelar = [v.id for v in viagens_cancelar]
        canceladas_count = Viagem.objects.filter(id__in=ids_cancelar).update(status="Cancelada")
        LogAuditoria.objects.bulk_create(
            [
                LogAuditoria(
                    usuario=None,
                    acao="CANCELAMENTO_AUTOMATICO",
                    tipo_objeto="Viagem",
                    objeto_id=str(v.id),
                    descricao=(
                        f"Viagem para {v.destino} ({v.data_ida:%d/%m/%Y}) "
                        f"cancelada automaticamente pelo sistema: status 'Pendente' -> 'Cancelada'."
                    ),
                )
                for v in viagens_cancelar
            ],
            batch_size=200,
        )

    # --- 2. CONCLUSÃO AUTOMÁTICA (Atribuída) ---
    atribuidas = Viagem.objects.filter(
        status="Atribuída",
        data_volta__lte=agora.date(),
    ).only("id", "destino", "data_volta", "horario_volta", "horario_volta_real", "status")

    viagens_concluir = []
    for viagem in atribuidas:
        if viagem.horario_volta_real:
            if isinstance(viagem.horario_volta_real, datetime):
                dt_retorno = (
                    timezone.localtime(viagem.horario_volta_real, tz)
                    if timezone.is_aware(viagem.horario_volta_real)
                    else timezone.make_aware(viagem.horario_volta_real, tz)
                )
            else:
                dt_retorno = timezone.make_aware(
                    datetime.combine(viagem.data_volta, viagem.horario_volta_real),
                    tz,
                )
        else:
            hora_retorno = viagem.horario_volta or time(23, 59)
            dt_retorno = timezone.make_aware(
                datetime.combine(viagem.data_volta, hora_retorno),
                tz,
            )

        if agora >= dt_retorno:
            viagem.status = "Concluída"
            if not viagem.horario_volta_real:
                viagem.horario_volta_real = dt_retorno
            viagens_concluir.append(viagem)

    if viagens_concluir:
        Viagem.objects.bulk_update(
            viagens_concluir,
            ["status", "horario_volta_real"],
            batch_size=200,
        )
        LogAuditoria.objects.bulk_create(
            [
                LogAuditoria(
                    usuario=None,
                    acao="CONCLUSAO_AUTOMATICA",
                    tipo_objeto="Viagem",
                    objeto_id=str(v.id),
                    descricao=(
                        f"Viagem para {v.destino} ({v.data_volta:%d/%m/%Y}) "
                        f"concluída automaticamente pelo sistema: status 'Atribuída' -> 'Concluída'."
                    ),
                )
                for v in viagens_concluir
            ],
            batch_size=200,
        )

    return canceladas_count, len(viagens_concluir)


def cancelar_viagens_expiradas():
    """Mantido para compatibilidade com chamadas ou testes legados."""
    canceladas, _ = atualizar_status_automaticos_viagens()
    return canceladas


class Command(BaseCommand):
    help = "Atualiza automaticamente os status das viagens (cancela pendentes expiradas e conclui atribuídas)."

    def handle(self, *args, **options):
        canceladas, concluidas = atualizar_status_automaticos_viagens()

        if options.get("verbosity", 1) >= 1:
            self.stdout.write(
                self.style.SUCCESS(
                    f"{canceladas} viagem(ns) cancelada(s) e {concluidas} concluída(s) automaticamente."
                )
            )
