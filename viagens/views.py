import csv
from datetime import datetime, time

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from viagens.management.commands.auto_cancelar_viagens import cancelar_viagens_expiradas

from .audit import registrar_auditoria
from .forms import CarroForm, MotoristaForm, ViagemForm
from .models import Carro, Motorista, Viagem
from .views_auth import (
    gerenciar_viagens_required,
    usuario_pode_aprovar_cadastros,
    usuario_pode_gerenciar_viagens,
)


def _parse_int(valor):
    """Converte string para inteiro positivo ou retorna None."""
    valor_str = str(valor or "").strip()
    return int(valor_str) if valor_str.isdigit() else None


def _sanitizar_celula_csv(valor):
    """Previne CSV Formula Injection em planilhas (Excel/LibreOffice)."""
    texto = "" if valor is None else str(valor)
    if texto and texto[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + texto
    return texto


def _filtrar_viagens_queryset(request):
    """Aplica os filtros compartilhados entre a listagem operacional e a exportação CSV."""
    busca = request.GET.get("busca", "").strip()
    status = request.GET.get("status", "")
    setor = request.GET.get("setor", "")
    motorista_id = request.GET.get("motorista", "")
    ordem = request.GET.get("ordem", "desc")

    cadastro_de = request.GET.get("cadastro_de", "")
    cadastro_ate = request.GET.get("cadastro_ate", "")
    saida_de = request.GET.get("saida_de", "")
    saida_ate = request.GET.get("saida_ate", "")

    order_field = "data_ida" if ordem == "asc" else "-data_ida"
    viagens = Viagem.objects.select_related("motorista", "carro").order_by(order_field)

    if busca:
        viagens = viagens.filter(
            Q(destino__icontains=busca)
            | Q(processo__icontains=busca)
            | Q(setor__icontains=busca)
            | Q(solicitante__icontains=busca)
            | Q(servidores__icontains=busca)
            | Q(veiculo__icontains=busca)
            | Q(motorista__nome__icontains=busca)
        )

    if status:
        viagens = viagens.filter(status=status)

    if setor:
        viagens = viagens.filter(setor=setor)

    motorista_int = _parse_int(motorista_id)
    if motorista_int is not None:
        viagens = viagens.filter(motorista_id=motorista_int)

    if cadastro_de:
        try:
            data_inicial = datetime.strptime(cadastro_de, "%Y-%m-%d").date()
            inicio = timezone.make_aware(datetime.combine(data_inicial, time.min))
            viagens = viagens.filter(criada_em__gte=inicio)
        except ValueError:
            pass

    if cadastro_ate:
        try:
            data_final = datetime.strptime(cadastro_ate, "%Y-%m-%d").date()
            fim = timezone.make_aware(datetime.combine(data_final, time.max))
            viagens = viagens.filter(criada_em__lte=fim)
        except ValueError:
            pass

    if saida_de:
        try:
            viagens = viagens.filter(data_ida__gte=saida_de)
        except ValueError:
            pass

    if saida_ate:
        try:
            viagens = viagens.filter(data_ida__lte=saida_ate)
        except ValueError:
            pass

    filtros_meta = {
        "busca": busca,
        "status": status,
        "setor": setor,
        "motorista_id": motorista_id,
        "ordem": ordem,
        "cadastro_de": cadastro_de,
        "cadastro_ate": cadastro_ate,
        "saida_de": saida_de,
        "saida_ate": saida_ate,
    }
    return viagens, filtros_meta


def _notificar_cancelamento_motorista(viagem):
    if viagem.motorista and viagem.motorista.email:
        try:
            send_mail(
                "VIAGEM CANCELADA!",
                (
                    f"Uma viagem foi cancelada.\n"
                    f"Viagem do dia {viagem.data_ida.strftime('%d/%m/%Y')} "
                    f"de destino {viagem.destino} foi cancelada."
                ),
                settings.DEFAULT_FROM_EMAIL,
                [viagem.motorista.email],
                fail_silently=True,
            )
        except Exception:
            pass


def home(request):
    return render(
        request,
        "viagens/home.html",
        {
            "pode_gerenciar_viagens": usuario_pode_gerenciar_viagens(request.user),
            "pode_aprovar_cadastros": usuario_pode_aprovar_cadastros(request.user),
        },
    )


@gerenciar_viagens_required
def listar_viagens(request):
    cancelar_viagens_expiradas()

    if request.method == "POST":
        tipo_post = request.POST.get("tipo_post", "")
        status_validos = dict(Viagem.STATUS_CHOICES).keys()

        if tipo_post == "acao_massa":
            viagens_ids = [_parse_int(v) for v in request.POST.getlist("viagens_ids")]
            viagens_ids = [v for v in viagens_ids if v is not None]
            acao = request.POST.get("acao", "").strip()

            if not viagens_ids:
                messages.warning(request, "Nenhuma viagem foi selecionada.")
            else:
                viagens_qs = Viagem.objects.select_related("motorista").filter(id__in=viagens_ids)
                viagens_lista = list(viagens_qs)
                total = len(viagens_lista)

                if total == 0:
                    messages.warning(request, "As viagens selecionadas não foram encontradas.")
                elif acao == "apagar":
                    for viagem in viagens_lista:
                        _notificar_cancelamento_motorista(viagem)
                        registrar_auditoria(
                            acao="EXCLUSAO_VIAGEM",
                            descricao=(
                                f"Viagem #{viagem.id} para {viagem.destino} ({viagem.data_ida:%d/%m/%Y}) "
                                f"excluída em massa (status anterior: '{viagem.status}')."
                            ),
                            usuario=request.user,
                            request=request,
                            tipo_objeto="Viagem",
                            objeto_id=str(viagem.id),
                        )

                    viagens_qs.delete()
                    messages.success(
                        request,
                        f"{total} viage{'m foi apagada' if total == 1 else 'ns foram apagadas'} com sucesso.",
                    )
                elif acao.startswith("status_"):
                    novo_status = acao.replace("status_", "", 1)
                    if novo_status in status_validos:
                        for viagem in viagens_lista:
                            if viagem.status != novo_status:
                                acao_log = (
                                    "CANCELAMENTO_VIAGEM"
                                    if novo_status == "Cancelada"
                                    else "ALTERACAO_STATUS_VIAGEM"
                                )
                                registrar_auditoria(
                                    acao=acao_log,
                                    descricao=(
                                        f"Status da viagem #{viagem.id} ({viagem.destino}) alterado em massa: "
                                        f"'{viagem.status}' -> '{novo_status}'."
                                    ),
                                    usuario=request.user,
                                    request=request,
                                    objeto=viagem,
                                )
                        viagens_qs.update(status=novo_status)
                        messages.success(
                            request,
                            f"Status de {total} viage{'m alterado' if total == 1 else 'ns alterado'} para '{novo_status}'.",
                        )
                    else:
                        messages.error(request, "Status inválido.")
                else:
                    messages.error(request, "Ação em massa inválida.")

        elif tipo_post == "alterar_status_individual":
            viagem_id = _parse_int(request.POST.get("viagem_id"))
            novo_status = request.POST.get("status", "").strip()

            if novo_status in status_validos and viagem_id is not None:
                viagem = get_object_or_404(Viagem, id=viagem_id)
                status_anterior = viagem.status
                viagem.status = novo_status
                viagem.save(update_fields=["status"])

                if status_anterior != novo_status:
                    acao_log = (
                        "CANCELAMENTO_VIAGEM"
                        if novo_status == "Cancelada"
                        else "ALTERACAO_STATUS_VIAGEM"
                    )
                    registrar_auditoria(
                        acao=acao_log,
                        descricao=(
                            f"Status da viagem #{viagem.id} ({viagem.destino}) alterado: "
                            f"'{status_anterior}' -> '{novo_status}'."
                        ),
                        usuario=request.user,
                        request=request,
                        objeto=viagem,
                    )

                messages.success(
                    request,
                    f"Status da viagem para {viagem.destino} alterado para '{novo_status}'.",
                )
            else:
                messages.error(request, "Não foi possível alterar o status.")

        query_string = request.GET.urlencode()
        url_destino = f"{request.path}?{query_string}" if query_string else request.path
        return redirect(url_destino)

    viagens, meta = _filtrar_viagens_queryset(request)

    paginator = Paginator(viagens, 20)
    page_obj = paginator.get_page(request.GET.get("page") or 1)

    filtros = request.GET.copy()
    filtros.pop("page", None)
    filtros_items = [(k, v) for k, v in request.GET.items() if k != "page" and v]

    context = {
        "page_obj": page_obj,
        "paginator": paginator,
        "busca": meta["busca"],
        "status_selecionado": meta["status"],
        "ordem": meta["ordem"],
        "setor_selecionado": meta["setor"],
        "motorista_selecionado": _parse_int(meta["motorista_id"]),
        "cadastro_de": meta["cadastro_de"],
        "cadastro_ate": meta["cadastro_ate"],
        "saida_de": meta["saida_de"],
        "saida_ate": meta["saida_ate"],
        "setores": Viagem.SETOR_CHOICES,
        "status_choices": Viagem.STATUS_CHOICES,
        "motoristas": Motorista.objects.order_by("nome"),
        "filtros_query": filtros.urlencode(),
        "filtros_items": filtros_items,
    }

    return render(request, "viagens/listar_viagens.html", context)


def solicitar_viagem(request):
    if request.method == "POST":
        form = ViagemForm(request.POST, user=request.user)
        if form.is_valid():
            viagem = form.save(commit=False)
            viagem.status = "Pendente"
            if request.user.is_authenticated:
                viagem.usuario_solicitante = request.user
            viagem.save()

            registrar_auditoria(
                acao="CRIACAO_VIAGEM",
                descricao=(
                    f"Viagem #{viagem.id} solicitada para {viagem.destino} "
                    f"(saída em {viagem.data_ida:%d/%m/%Y} às {viagem.horario_ida:%H:%M}, setor {viagem.setor})."
                ),
                usuario=request.user if request.user.is_authenticated else None,
                request=request,
                objeto=viagem,
            )

            messages.success(request, "Viagem solicitada com sucesso!")
            form = ViagemForm(user=request.user)
            return render(request, "viagens/solicitar_viagem.html", {"form": form})
    else:
        form = ViagemForm(user=request.user)

    return render(request, "viagens/solicitar_viagem.html", {"form": form})


@login_required
def minhas_viagens(request):
    cancelar_viagens_expiradas()

    viagens = (
        Viagem.objects.filter(usuario_solicitante=request.user)
        .select_related("motorista", "carro")
        .order_by("-criada_em")
    )

    status_filtro = request.GET.get("status", "").strip()
    busca = request.GET.get("busca", "").strip()

    if status_filtro:
        viagens = viagens.filter(status=status_filtro)
    if busca:
        viagens = viagens.filter(
            Q(destino__icontains=busca)
            | Q(motivo__icontains=busca)
            | Q(processo__icontains=busca)
        )

    paginator = Paginator(viagens, 15)
    page_obj = paginator.get_page(request.GET.get("page") or 1)

    filtros = request.GET.copy()
    filtros.pop("page", None)

    return render(
        request,
        "viagens/minhas_viagens.html",
        {
            "page_obj": page_obj,
            "paginator": paginator,
            "status_selecionado": status_filtro,
            "busca": busca,
            "status_choices": Viagem.STATUS_CHOICES,
            "filtros_query": filtros.urlencode(),
        },
    )


@login_required
@require_POST
def cancelar_minha_viagem(request, viagem_id):
    viagem = get_object_or_404(
        Viagem,
        id=viagem_id,
        usuario_solicitante=request.user,
    )

    if not viagem.pode_ser_cancelada_pelo_cliente():
        if viagem.status in ("Cancelada", "Concluída"):
            messages.error(request, f"Esta viagem já está com status '{viagem.status}'.")
        else:
            messages.error(
                request,
                "O cancelamento pelo solicitante só é permitido com pelo menos 24 horas de antecedência.",
            )
        return redirect("minhas_viagens")

    status_anterior = viagem.status
    viagem.status = "Cancelada"
    viagem.save(update_fields=["status"])

    _notificar_cancelamento_motorista(viagem)
    registrar_auditoria(
        acao="CANCELAMENTO_VIAGEM",
        descricao=(
            f"Viagem #{viagem.id} ({viagem.destino}) cancelada pelo solicitante "
            f"'{request.user.username}': status '{status_anterior}' -> 'Cancelada'."
        ),
        usuario=request.user,
        request=request,
        objeto=viagem,
    )
    messages.success(request, f"Viagem para {viagem.destino} cancelada com sucesso.")
    return redirect("minhas_viagens")


@gerenciar_viagens_required
def designar_motorista(request, viagem_id):
    viagem = get_object_or_404(Viagem, id=viagem_id)
    motoristas = Motorista.objects.all().order_by("nome")
    carros = Carro.objects.all().order_by("modelo")

    if request.method == "POST":
        motorista_anterior = str(viagem.motorista) if viagem.motorista else "Nenhum"
        carro_anterior = str(viagem.carro) if viagem.carro else "Nenhum"
        status_anterior = viagem.status

        motorista_raw = (request.POST.get("motorista") or "").strip()
        carro_raw = (request.POST.get("carro") or "").strip()

        motorista_id = _parse_int(motorista_raw) if motorista_raw else None
        carro_id = _parse_int(carro_raw) if carro_raw else None
        if (motorista_raw and motorista_id is None) or (carro_raw and carro_id is None):
            return HttpResponseBadRequest("Identificador inválido.")

        viagem.motorista = get_object_or_404(Motorista, id=motorista_id) if motorista_id is not None else None
        viagem.carro = get_object_or_404(Carro, id=carro_id) if carro_id is not None else None

        if viagem.motorista or viagem.carro:
            viagem.status = "Atribuída"
        else:
            viagem.status = "Pendente"

        viagem.save()

        motorista_novo = str(viagem.motorista) if viagem.motorista else "Nenhum"
        carro_novo = str(viagem.carro) if viagem.carro else "Nenhum"
        registrar_auditoria(
            acao="DESIGNACAO_VIAGEM",
            descricao=(
                f"Designação da viagem #{viagem.id} ({viagem.destino}): "
                f"Motorista '{motorista_anterior}' -> '{motorista_novo}'; "
                f"Veículo '{carro_anterior}' -> '{carro_novo}'; "
                f"Status '{status_anterior}' -> '{viagem.status}'."
            ),
            usuario=request.user,
            request=request,
            objeto=viagem,
        )

        messages.success(request, "Motorista e Veículo atualizados com sucesso!")
        return redirect("listar_viagens")

    return render(
        request,
        "viagens/designar_motorista.html",
        {
            "viagem": viagem,
            "motoristas": motoristas,
            "carros": carros,
        },
    )


@gerenciar_viagens_required
def editar_motorista(request, motorista_id):
    motorista = get_object_or_404(Motorista, id=motorista_id)

    if request.method == "POST":
        dados_antes = (motorista.nome, motorista.email, motorista.telefone)
        form = MotoristaForm(request.POST, instance=motorista)

        if form.is_valid():
            motorista_salvo = form.save()
            dados_depois = (motorista_salvo.nome, motorista_salvo.email, motorista_salvo.telefone)
            if dados_antes != dados_depois:
                registrar_auditoria(
                    acao="EDICAO_MOTORISTA",
                    descricao=(
                        f"Motorista #{motorista_salvo.id} atualizado: "
                        f"({dados_antes[0]}, {dados_antes[1]}, {dados_antes[2]}) -> "
                        f"({dados_depois[0]}, {dados_depois[1]}, {dados_depois[2]})."
                    ),
                    usuario=request.user,
                    request=request,
                    objeto=motorista_salvo,
                )
            messages.success(request, "Dados do motorista atualizados com sucesso.")
            return redirect("listar_motoristas")
    else:
        form = MotoristaForm(instance=motorista)

    return render(
        request,
        "viagens/editar_motorista.html",
        {
            "form": form,
            "motorista": motorista,
        },
    )


@gerenciar_viagens_required
def cadastrar_motorista(request):
    if request.method == "POST":
        form = MotoristaForm(request.POST)
        if form.is_valid():
            motorista = form.save()
            registrar_auditoria(
                acao="CADASTRO_MOTORISTA",
                descricao=f"Motorista '{motorista.nome}' ({motorista.email}) cadastrado.",
                usuario=request.user,
                request=request,
                objeto=motorista,
            )
            messages.success(request, "Motorista cadastrado com sucesso!")
            return redirect("listar_motoristas")
    else:
        form = MotoristaForm()

    return render(request, "viagens/cadastrar_motorista.html", {"form": form})


@gerenciar_viagens_required
def listar_motoristas(request):
    motoristas = Motorista.objects.all()
    return render(request, "viagens/listar_motorista.html", {"motoristas": motoristas})


@gerenciar_viagens_required
@require_POST
def apagar_viagem(request, id):
    viagem = get_object_or_404(Viagem, id=id)
    viagem_id = viagem.id
    data_ida_str = viagem.data_ida.strftime("%d/%m/%Y")
    destino = viagem.destino
    status_anterior = viagem.status

    _notificar_cancelamento_motorista(viagem)
    viagem.delete()

    registrar_auditoria(
        acao="EXCLUSAO_VIAGEM",
        descricao=(
            f"Viagem #{viagem_id} para {destino} ({data_ida_str}) "
            f"excluída (status anterior: '{status_anterior}')."
        ),
        usuario=request.user,
        request=request,
        tipo_objeto="Viagem",
        objeto_id=str(viagem_id),
    )
    messages.success(request, "Viagem apagada com sucesso.")
    return redirect("listar_viagens")


@gerenciar_viagens_required
@require_POST
def apagar_motorista(request, id):
    motorista = get_object_or_404(Motorista, id=id)
    motorista_id = motorista.id
    nome = motorista.nome
    motorista.delete()

    registrar_auditoria(
        acao="EXCLUSAO_MOTORISTA",
        descricao=f"Motorista #{motorista_id} '{nome}' excluído.",
        usuario=request.user,
        request=request,
        tipo_objeto="Motorista",
        objeto_id=str(motorista_id),
    )
    messages.success(request, "Motorista removido com sucesso.")
    return redirect("listar_motoristas")


@gerenciar_viagens_required
def exportar_viagens(request):
    viagens, _ = _filtrar_viagens_queryset(request)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="viagens_semjidh.csv"'
    response.write("\ufeff")

    writer = csv.writer(response)
    writer.writerow(
        [
            "ID",
            "Destino",
            "Setor",
            "Status",
            "Data de Ida",
            "Horário de Ida",
            "Data de Volta",
            "Horário de Volta",
            "Solicitante",
            "Motorista",
            "Veículo",
            "Processo",
        ]
    )

    for viagem in viagens:
        writer.writerow(
            [
                viagem.id,
                _sanitizar_celula_csv(viagem.destino),
                _sanitizar_celula_csv(viagem.setor),
                _sanitizar_celula_csv(viagem.status),
                viagem.data_ida.strftime("%d/%m/%Y"),
                viagem.horario_ida.strftime("%H:%M") if viagem.horario_ida else "",
                viagem.data_volta.strftime("%d/%m/%Y"),
                viagem.horario_volta.strftime("%H:%M") if viagem.horario_volta else "",
                _sanitizar_celula_csv(viagem.solicitante),
                _sanitizar_celula_csv(viagem.motorista.nome if viagem.motorista else "Sem motorista"),
                _sanitizar_celula_csv(str(viagem.carro) if viagem.carro else "Sem veículo"),
                _sanitizar_celula_csv(viagem.processo or ""),
            ]
        )

    return response


@gerenciar_viagens_required
def cadastrar_carro(request):
    if request.method == "POST":
        form = CarroForm(request.POST)
        if form.is_valid():
            carro = form.save()
            registrar_auditoria(
                acao="CADASTRO_CARRO",
                descricao=f"Veículo '{carro}' cadastrado.",
                usuario=request.user,
                request=request,
                objeto=carro,
            )
            messages.success(request, "Carro cadastrado com sucesso!")
            return redirect("listar_carros")
    else:
        form = CarroForm()

    return render(request, "viagens/cadastrar_carro.html", {"form": form})


@gerenciar_viagens_required
def listar_carros(request):
    carros = Carro.objects.all()
    return render(request, "viagens/listar_carro.html", {"carros": carros})


@gerenciar_viagens_required
@require_POST
def apagar_carro(request, id):
    carro = get_object_or_404(Carro, id=id)
    carro_id = carro.id
    descricao_carro = str(carro)
    carro.delete()

    registrar_auditoria(
        acao="EXCLUSAO_CARRO",
        descricao=f"Veículo #{carro_id} '{descricao_carro}' excluído.",
        usuario=request.user,
        request=request,
        tipo_objeto="Carro",
        objeto_id=str(carro_id),
    )
    messages.success(request, "Veículo removido com sucesso.")
    return redirect("listar_carros")


@gerenciar_viagens_required
def designar_carro(request, viagem_id):
    viagem = get_object_or_404(Viagem, id=viagem_id)
    carros = Carro.objects.all()
    if request.method == "POST":
        carro_id = _parse_int(request.POST.get("carro"))
        if carro_id is None:
            return HttpResponseBadRequest("Selecione um veículo válido.")
        carro = get_object_or_404(Carro, id=carro_id)
        carro_anterior = str(viagem.carro) if viagem.carro else "Nenhum"
        status_anterior = viagem.status
        viagem.carro = carro
        viagem.status = "Atribuída"
        viagem.save()

        registrar_auditoria(
            acao="DESIGNACAO_VIAGEM",
            descricao=(
                f"Veículo da viagem #{viagem.id} ({viagem.destino}) alterado: "
                f"'{carro_anterior}' -> '{carro}'; Status '{status_anterior}' -> 'Atribuída'."
            ),
            usuario=request.user,
            request=request,
            objeto=viagem,
        )
        messages.success(request, "Carro designado com sucesso!")
        return redirect("listar_viagens")
    return render(request, "viagens/designar_carro.html", {"viagem": viagem, "carros": carros})


@gerenciar_viagens_required
@require_POST
def atualizar_volta_real(request, viagem_id):
    viagem = get_object_or_404(Viagem, id=viagem_id)
    valor = request.POST.get("horario_volta_real")

    if valor:
        try:
            data_hora = forms.DateTimeField(
                input_formats=[
                    "%Y-%m-%dT%H:%M",
                    "%Y-%m-%dT%H:%M:%S",
                ]
            ).clean(valor)
        except ValidationError:
            return HttpResponseBadRequest("Informe uma data e um horário válidos.")

        volta_anterior = (
            timezone.localtime(viagem.horario_volta_real).strftime("%d/%m/%Y %H:%M")
            if viagem.horario_volta_real
            else "Não informada"
        )
        viagem.horario_volta_real = data_hora
        viagem.save(update_fields=["horario_volta_real"])

        registrar_auditoria(
            acao="REGISTRO_VOLTA_REAL",
            descricao=(
                f"Retorno real da viagem #{viagem.id} ({viagem.destino}) registrado: "
                f"'{volta_anterior}' -> '{timezone.localtime(data_hora):%d/%m/%Y %H:%M}'."
            ),
            usuario=request.user,
            request=request,
            objeto=viagem,
        )

    return redirect("listar_viagens")
