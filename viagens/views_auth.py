from datetime import datetime, time
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST

from .audit import registrar_auditoria
from .forms import (
    CadastroForm,
    CustomAuthenticationForm,
    CustomPasswordResetForm,
    CustomSetPasswordForm,
    PerfilForm,
    ReenviarConfirmacaoForm,
)
from .models import LogAuditoria, PerfilUsuario
from .tokens import email_verification_token

User = get_user_model()


def usuario_pode_aprovar_cadastros(user):
    return user.is_authenticated and (
        user.is_superuser or user.has_perm("viagens.pode_aprovar_cadastros")
    )


def usuario_pode_gerenciar_viagens(user):
    return user.is_authenticated and (
        user.is_superuser or user.has_perm("viagens.pode_gerenciar_viagens")
    )


def superuser_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            return HttpResponseForbidden("Acesso restrito ao superusuário.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def aprovar_cadastros_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not usuario_pode_aprovar_cadastros(request.user):
            return HttpResponseForbidden(
                "Você não tem permissão para aprovar cadastros de usuários."
            )
        return view_func(request, *args, **kwargs)

    return _wrapped


def gerenciar_viagens_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not usuario_pode_gerenciar_viagens(request.user):
            return HttpResponseForbidden(
                "Você não tem permissão para gerenciar viagens, motoristas ou veículos."
            )
        return view_func(request, *args, **kwargs)

    return _wrapped


def _enviar_email_confirmacao(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    link = request.build_absolute_uri(
        reverse("confirmar_email", kwargs={"uidb64": uid, "token": token})
    )
    nome = user.first_name or user.username
    assunto = "Confirme seu cadastro - Sistema de Gestão de Viagens SEMJIDH"
    mensagem = (
        f"Olá, {nome}!\n\n"
        f"Recebemos sua solicitação de cadastro no Sistema de Gestão de Viagens da SEMJIDH.\n\n"
        f"Para confirmar seu e-mail, acesse o link abaixo:\n{link}\n\n"
        f"Importante: após confirmar o e-mail, seu cadastro ainda passará pela aprovação de um "
        f"administrador antes de o acesso ser liberado.\n\n"
        f"Caso você não tenha solicitado este cadastro, ignore esta mensagem."
    )
    send_mail(
        assunto,
        mensagem,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )


def _enviar_email_aprovacao(user):
    nome = user.first_name or user.username
    perfil = getattr(user, "perfil", None)
    confirmado = perfil.email_confirmado if perfil else False
    aviso_email = (
        "Seu e-mail já está confirmado e você já pode acessar o sistema normalmente."
        if confirmado
        else "Para concluir o acesso, lembre-se também de confirmar seu e-mail pelo link enviado no cadastro."
    )
    assunto = "Cadastro aprovado - Sistema de Gestão de Viagens SEMJIDH"
    mensagem = (
        f"Olá, {nome}!\n\n"
        f"Seu cadastro no Sistema de Gestão de Viagens da SEMJIDH foi aprovado por um administrador.\n\n"
        f"{aviso_email}\n"
    )
    send_mail(
        assunto,
        mensagem,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=True,
    )


class CustomLoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    authentication_form = CustomAuthenticationForm
    redirect_authenticated_user = True


class CustomPasswordResetView(auth_views.PasswordResetView):
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.html"
    subject_template_name = "registration/password_reset_subject.txt"
    form_class = CustomPasswordResetForm
    success_url = reverse_lazy("password_reset_done")


class CustomPasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    form_class = CustomSetPasswordForm
    success_url = reverse_lazy("password_reset_complete")

    def form_valid(self, form):
        response = super().form_valid(form)
        registrar_auditoria(
            acao="REDEFINICAO_SENHA",
            descricao=f"Usuário '{form.user.username}' concluiu a redefinição de senha por e-mail.",
            usuario=form.user,
            request=self.request,
            objeto=form.user,
        )
        return response


def cadastro_usuario(request):
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        form = CadastroForm(request.POST)
        if form.is_valid():
            user = form.save()
            registrar_auditoria(
                acao="SOLICITACAO_CADASTRO",
                descricao=(
                    f"Nova solicitação de cadastro para '{user.username}' ({user.email}), "
                    f"setor '{user.perfil.setor or 'não informado'}'."
                ),
                usuario=user,
                request=request,
                objeto=user,
            )
            try:
                _enviar_email_confirmacao(request, user)
                messages.success(
                    request,
                    "Cadastro solicitado com sucesso! Enviamos um link de confirmação para o seu e-mail. "
                    "Após confirmar o e-mail, aguarde a aprovação do administrador para entrar.",
                )
            except Exception:
                messages.warning(
                    request,
                    "Seu cadastro foi registrado, mas houve uma falha ao enviar o e-mail de confirmação. "
                    "Tente reenviar a confirmação ou contate o administrador.",
                )
            return redirect("login")
    else:
        form = CadastroForm()

    return render(request, "registration/cadastro.html", {"form": form})


def confirmar_email(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is not None and email_verification_token.check_token(user, token):
        perfil, _ = PerfilUsuario.objects.get_or_create(user=user)
        if not perfil.email_confirmado:
            perfil.email_confirmado = True
            perfil.save(update_fields=["email_confirmado"])
            registrar_auditoria(
                acao="CONFIRMACAO_EMAIL",
                descricao=f"E-mail '{user.email}' confirmado pelo usuário '{user.username}'.",
                usuario=user,
                request=request,
                objeto=user,
            )
        if perfil.aprovado and perfil.status_aprovacao == "aprovado":
            messages.success(request, "E-mail confirmado! Sua conta já está aprovada e pronta para login.")
        else:
            messages.success(
                request,
                "E-mail confirmado com sucesso! Agora seu cadastro aguarda aprovação de um administrador.",
            )
        return redirect("login")

    messages.error(
        request,
        "O link de confirmação é inválido ou expirou. Solicite um novo link abaixo.",
    )
    return redirect("reenviar_confirmacao")


def reenviar_confirmacao(request):
    if request.method == "POST":
        form = ReenviarConfirmacaoForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"].strip().lower()
            user = User.objects.filter(email__iexact=email).first()
            if user is not None:
                perfil = getattr(user, "perfil", None)
                if perfil and not perfil.email_confirmado and perfil.status_aprovacao != "rejeitado":
                    try:
                        _enviar_email_confirmacao(request, user)
                    except Exception:
                        pass
            messages.info(
                request,
                "Se existir um cadastro pendente de confirmação com este e-mail, "
                "enviaremos um novo link de verificação.",
            )
            return redirect("login")
    else:
        form = ReenviarConfirmacaoForm()

    return render(request, "registration/reenviar_confirmacao.html", {"form": form})


@login_required
def perfil_usuario(request):
    perfil, _ = PerfilUsuario.objects.get_or_create(
        user=request.user,
        defaults={
            "nome_completo": request.user.get_full_name() or request.user.username,
        },
    )

    if request.method == "POST":
        form = PerfilForm(request.POST, instance=perfil, user=request.user)
        if form.is_valid():
            perfil = form.save()
            alteracoes = getattr(form, "alteracoes", [])
            if alteracoes:
                registrar_auditoria(
                    acao="EDICAO_PERFIL",
                    descricao=f"Perfil atualizado por '{request.user.username}': {'; '.join(alteracoes)}.",
                    usuario=request.user,
                    request=request,
                    objeto=perfil,
                )
            messages.success(request, "Seus dados de perfil foram atualizados com sucesso.")
            return redirect("perfil_usuario")
    else:
        form = PerfilForm(instance=perfil, user=request.user)

    return render(
        request,
        "viagens/perfil.html",
        {
            "form": form,
            "perfil": perfil,
            "pode_aprovar": usuario_pode_aprovar_cadastros(request.user),
            "pode_gerenciar": usuario_pode_gerenciar_viagens(request.user),
        },
    )


@aprovar_cadastros_required
def aprovar_cadastros(request):
    if request.method == "POST":
        perfil_id_raw = str(request.POST.get("perfil_id") or "").strip()
        if not perfil_id_raw.isdigit():
            return HttpResponseBadRequest("Identificador de perfil inválido.")
        acao = (request.POST.get("acao") or "").strip()
        motivo = (request.POST.get("motivo_rejeicao") or "").strip()

        perfil = get_object_or_404(PerfilUsuario.objects.select_related("user"), id=int(perfil_id_raw))
        if perfil.user.is_superuser:
            return HttpResponseForbidden("Não é possível alterar a aprovação de um superusuário.")

        status_anterior = perfil.status_aprovacao
        if acao == "aprovar":
            perfil.aprovado = True
            perfil.status_aprovacao = "aprovado"
            perfil.data_aprovacao = timezone.now()
            perfil.aprovado_por = request.user
            perfil.motivo_rejeicao = ""
            perfil.save()

            if perfil.user.email:
                _enviar_email_aprovacao(perfil.user)

            registrar_auditoria(
                acao="APROVACAO_USUARIO",
                descricao=(
                    f"Cadastro de '{perfil.user.username}' ({perfil.nome_exibicao}) aprovado: "
                    f"status '{status_anterior}' -> 'aprovado'."
                ),
                usuario=request.user,
                request=request,
                objeto=perfil.user,
            )
            messages.success(
                request,
                f"Cadastro de {perfil.nome_exibicao} aprovado e notificação enviada por e-mail.",
            )
        elif acao == "rejeitar":
            perfil.aprovado = False
            perfil.status_aprovacao = "rejeitado"
            perfil.motivo_rejeicao = motivo
            perfil.save()

            registrar_auditoria(
                acao="REJEICAO_USUARIO",
                descricao=(
                    f"Cadastro de '{perfil.user.username}' ({perfil.nome_exibicao}) rejeitado: "
                    f"status '{status_anterior}' -> 'rejeitado'."
                    + (f" Motivo: {motivo}" if motivo else "")
                ),
                usuario=request.user,
                request=request,
                objeto=perfil.user,
            )
            messages.warning(request, f"Cadastro de {perfil.nome_exibicao} marcado como rejeitado.")
        else:
            messages.error(request, "Ação inválida.")

        return redirect("aprovar_cadastros")

    status_filtro = request.GET.get("status", "pendente")
    busca = request.GET.get("busca", "").strip()

    perfis = PerfilUsuario.objects.select_related("user", "aprovado_por").filter(
        user__is_superuser=False
    ).order_by("-criado_em")

    if status_filtro in ("pendente", "aprovado", "rejeitado"):
        perfis = perfis.filter(status_aprovacao=status_filtro)

    if busca:
        perfis = perfis.filter(
            Q(nome_completo__icontains=busca)
            | Q(user__username__icontains=busca)
            | Q(user__email__icontains=busca)
            | Q(setor__icontains=busca)
            | Q(matricula__icontains=busca)
        )

    contadores = {
        "pendente": PerfilUsuario.objects.filter(user__is_superuser=False, status_aprovacao="pendente").count(),
        "aprovado": PerfilUsuario.objects.filter(user__is_superuser=False, status_aprovacao="aprovado").count(),
        "rejeitado": PerfilUsuario.objects.filter(user__is_superuser=False, status_aprovacao="rejeitado").count(),
    }

    return render(
        request,
        "viagens/aprovar_cadastros.html",
        {
            "perfis": perfis,
            "status_filtro": status_filtro,
            "busca": busca,
            "contadores": contadores,
        },
    )


@superuser_required
def gerenciar_permissoes(request):
    ct = ContentType.objects.get_for_model(PerfilUsuario)
    perm_aprovar, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename="pode_aprovar_cadastros",
        defaults={"name": "Pode aprovar ou rejeitar novos cadastros de usuários"},
    )
    perm_viagens, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename="pode_gerenciar_viagens",
        defaults={"name": "Pode gerenciar viagens (alterar status e designar motoristas e veículos)"},
    )

    if request.method == "POST":
        user_id_raw = str(request.POST.get("user_id") or "").strip()
        if not user_id_raw.isdigit():
            return HttpResponseBadRequest("Identificador de usuário inválido.")
        alvo = get_object_or_404(User, id=int(user_id_raw))
        if alvo.is_superuser:
            return HttpResponseForbidden("Superusuários já possuem acesso irrestrito.")

        novo_aprovar = request.POST.get("pode_aprovar_cadastros") == "on"
        novo_viagens = request.POST.get("pode_gerenciar_viagens") == "on"

        antigo_aprovar = alvo.user_permissions.filter(pk=perm_aprovar.pk).exists()
        antigo_viagens = alvo.user_permissions.filter(pk=perm_viagens.pk).exists()

        mudancas = []
        if antigo_aprovar != novo_aprovar:
            if novo_aprovar:
                alvo.user_permissions.add(perm_aprovar)
                mudancas.append("Aprovar cadastros: concedida")
            else:
                alvo.user_permissions.remove(perm_aprovar)
                mudancas.append("Aprovar cadastros: revogada")

        if antigo_viagens != novo_viagens:
            if novo_viagens:
                alvo.user_permissions.add(perm_viagens)
                mudancas.append("Gerenciar viagens: concedida")
            else:
                alvo.user_permissions.remove(perm_viagens)
                mudancas.append("Gerenciar viagens: revogada")

        if mudancas:
            registrar_auditoria(
                acao="ALTERACAO_PERMISSOES",
                descricao=(
                    f"Permissões de '{alvo.username}' atualizadas por '{request.user.username}': "
                    f"{'; '.join(mudancas)}."
                ),
                usuario=request.user,
                request=request,
                objeto=alvo,
            )
            messages.success(request, f"Permissões de {alvo.username} atualizadas.")
        else:
            messages.info(request, f"Nenhuma alteração de permissão foi feita para {alvo.username}.")

        return redirect("gerenciar_permissoes")

    busca = request.GET.get("busca", "").strip()
    usuarios = (
        User.objects.filter(is_superuser=False)
        .select_related("perfil")
        .prefetch_related("user_permissions")
        .order_by("first_name", "username")
    )
    if busca:
        usuarios = usuarios.filter(
            Q(username__icontains=busca)
            | Q(email__icontains=busca)
            | Q(first_name__icontains=busca)
            | Q(perfil__nome_completo__icontains=busca)
            | Q(perfil__setor__icontains=busca)
        )

    lista_usuarios = []
    for u in usuarios:
        perms_codenames = {p.codename for p in u.user_permissions.all()}
        lista_usuarios.append(
            {
                "user": u,
                "perfil": getattr(u, "perfil", None),
                "pode_aprovar_cadastros": "pode_aprovar_cadastros" in perms_codenames,
                "pode_gerenciar_viagens": "pode_gerenciar_viagens" in perms_codenames,
            }
        )

    return render(
        request,
        "viagens/gerenciar_permissoes.html",
        {
            "lista_usuarios": lista_usuarios,
            "busca": busca,
        },
    )


@superuser_required
def auditoria_logs(request):
    usuario_filtro = request.GET.get("usuario", "").strip()
    acao_filtro = request.GET.get("acao", "").strip()
    data_de = request.GET.get("data_de", "").strip()
    data_ate = request.GET.get("data_ate", "").strip()
    busca = request.GET.get("busca", "").strip()

    logs = LogAuditoria.objects.select_related("usuario").order_by("-data_hora")

    if usuario_filtro == "sistema":
        logs = logs.filter(usuario__isnull=True)
    elif usuario_filtro.isdigit():
        logs = logs.filter(usuario_id=int(usuario_filtro))

    if acao_filtro:
        logs = logs.filter(acao=acao_filtro)

    if data_de:
        try:
            d_ini = datetime.strptime(data_de, "%Y-%m-%d").date()
            logs = logs.filter(data_hora__gte=timezone.make_aware(datetime.combine(d_ini, time.min)))
        except ValueError:
            pass

    if data_ate:
        try:
            d_fim = datetime.strptime(data_ate, "%Y-%m-%d").date()
            logs = logs.filter(data_hora__lte=timezone.make_aware(datetime.combine(d_fim, time.max)))
        except ValueError:
            pass

    if busca:
        logs = logs.filter(
            Q(descricao__icontains=busca)
            | Q(tipo_objeto__icontains=busca)
            | Q(objeto_id__icontains=busca)
            | Q(ip_address__icontains=busca)
            | Q(usuario__username__icontains=busca)
        )

    paginator = Paginator(logs, 30)
    page_obj = paginator.get_page(request.GET.get("page") or 1)

    filtros = request.GET.copy()
    filtros.pop("page", None)

    return render(
        request,
        "viagens/auditoria_logs.html",
        {
            "page_obj": page_obj,
            "paginator": paginator,
            "usuarios": User.objects.order_by("username"),
            "acoes": LogAuditoria.ACAO_CHOICES,
            "usuario_selecionado": usuario_filtro,
            "acao_selecionada": acao_filtro,
            "data_de": data_de,
            "data_ate": data_ate,
            "busca": busca,
            "filtros_query": filtros.urlencode(),
        },
    )
