import re
from datetime import timedelta

from django.contrib.admin.sites import site as admin_site
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.core.management import call_command
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from viagens.models import LogAuditoria, PerfilUsuario, Viagem


class AuthPerfisPermissoesAuditoriaTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.superuser = User.objects.create_superuser(
            username="super",
            email="super@semjidh.rn.gov.br",
            password="Password123!",
        )

    def _criar_usuario_aprovado(self, username, email, **perfil_kwargs):
        user = User.objects.create_user(
            username=username,
            email=email,
            password="Password123!",
            first_name=perfil_kwargs.get("nome_completo", username),
        )
        perfil = user.perfil
        perfil.email_confirmado = True
        perfil.aprovado = True
        perfil.status_aprovacao = "aprovado"
        for k, v in perfil_kwargs.items():
            setattr(perfil, k, v)
        perfil.save()
        return user

    def test_fluxo_cadastro_confirmacao_email_aprovacao_e_login(self):
        resp = self.client.post(
            reverse("cadastro"),
            {
                "username": "maria.silva",
                "nome_completo": "Maria Silva",
                "email": "maria@semjidh.rn.gov.br",
                "telefone": "84999991111",
                "setor": "SEJUV",
                "cargo": "Assessora",
                "matricula": "12345-6",
                "password1": "SenhaForte@2026",
                "password2": "SenhaForte@2026",
            },
        )
        self.assertEqual(resp.status_code, 302)

        user = User.objects.get(username="maria.silva")
        perfil = user.perfil
        self.assertFalse(perfil.email_confirmado)
        self.assertFalse(perfil.aprovado)
        self.assertEqual(perfil.status_aprovacao, "pendente")
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(LogAuditoria.objects.filter(acao="SOLICITACAO_CADASTRO", usuario=user).exists())

        # Bloqueado antes de confirmar e-mail
        login_resp = self.client.post(
            reverse("login"),
            {"username": "maria.silva", "password": "SenhaForte@2026"},
        )
        self.assertEqual(login_resp.status_code, 200)
        self.assertContains(login_resp, "confirmar seu e-mail")
        self.assertTrue(LogAuditoria.objects.filter(acao="LOGIN_BLOQUEADO", usuario=user).exists())

        # Extrai o link de confirmação do e-mail e confirma
        match = re.search(r"https?://[^/\s]+(/accounts/confirmar-email/[^\s]+)", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirm_resp = self.client.get(match.group(1))
        self.assertEqual(confirm_resp.status_code, 302)

        perfil.refresh_from_db()
        self.assertTrue(perfil.email_confirmado)
        self.assertFalse(perfil.aprovado)
        self.assertTrue(LogAuditoria.objects.filter(acao="CONFIRMACAO_EMAIL", usuario=user).exists())

        # Ainda bloqueado aguardando aprovação do admin
        login_resp2 = self.client.post(
            reverse("login"),
            {"username": "maria@semjidh.rn.gov.br", "password": "SenhaForte@2026"},
        )
        self.assertEqual(login_resp2.status_code, 200)
        self.assertContains(login_resp2, "aguardando aprovação")

        # Superusuário aprova cadastro e e-mail é enviado
        mail.outbox.clear()
        self.client.force_login(self.superuser)
        aprov_resp = self.client.post(
            reverse("aprovar_cadastros"),
            {"perfil_id": perfil.id, "acao": "aprovar"},
        )
        self.assertEqual(aprov_resp.status_code, 302)
        perfil.refresh_from_db()
        self.assertTrue(perfil.aprovado)
        self.assertEqual(perfil.status_aprovacao, "aprovado")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("aprovado", mail.outbox[0].body.lower())
        self.assertTrue(LogAuditoria.objects.filter(acao="APROVACAO_USUARIO", objeto_id=str(user.id)).exists())

        # Agora Maria consegue fazer login e logout com auditoria
        self.client.logout()
        ok_login = self.client.post(
            reverse("login"),
            {"username": "maria.silva", "password": "SenhaForte@2026"},
        )
        self.assertEqual(ok_login.status_code, 302)
        self.assertTrue(LogAuditoria.objects.filter(acao="LOGIN", usuario=user).exists())

        self.client.post(reverse("logout"))
        self.assertTrue(LogAuditoria.objects.filter(acao="LOGOUT", usuario=user).exists())

    def test_redefinicao_de_senha_por_email(self):
        user = self._criar_usuario_aprovado("joao", "joao@semjidh.rn.gov.br")
        resp = self.client.post(reverse("password_reset"), {"email": "joao@semjidh.rn.gov.br"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"https?://[^/\s]+(/accounts/senha/confirmar/[^\s]+)", mail.outbox[0].body)
        self.assertIsNotNone(match)
        token_resp = self.client.get(match.group(1), follow=True)
        self.assertEqual(token_resp.status_code, 200)

        confirm_url = token_resp.request["PATH_INFO"]
        done = self.client.post(
            confirm_url,
            {"new_password1": "NovaSenha@2026", "new_password2": "NovaSenha@2026"},
        )
        self.assertEqual(done.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.check_password("NovaSenha@2026"))
        self.assertTrue(LogAuditoria.objects.filter(acao="REDEFINICAO_SENHA", usuario=user).exists())

    def test_perfil_edicao_e_autopreenchimento_solicitacao(self):
        user = self._criar_usuario_aprovado(
            "ana",
            "ana@semjidh.rn.gov.br",
            nome_completo="Ana Paula",
            telefone="84988881111",
            setor="Procon",
            cargo="Fiscal",
            matricula="998877",
        )
        self.client.force_login(user)

        # Editar perfil e verificar log
        resp_edit = self.client.post(
            reverse("perfil_usuario"),
            {
                "nome_completo": "Ana Paula Souza",
                "email": "ana.souza@semjidh.rn.gov.br",
                "telefone": "84988882222",
                "setor": "Ouvidoria",
                "cargo": "Coordenadora",
                "matricula": "998877",
            },
        )
        self.assertEqual(resp_edit.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.email, "ana.souza@semjidh.rn.gov.br")
        self.assertEqual(user.perfil.setor, "Ouvidoria")
        log = LogAuditoria.objects.filter(acao="EDICAO_PERFIL", usuario=user).first()
        self.assertIsNotNone(log)
        self.assertIn("Setor", log.descricao)

        # Abrir solicitação de viagem deve vir pré-preenchida
        get_form = self.client.get(reverse("solicitar_viagem"))
        self.assertEqual(get_form.status_code, 200)
        form = get_form.context["form"]
        self.assertEqual(form.initial["solicitante"], "Ana Paula Souza")
        self.assertEqual(form.initial["solicitante_email"], "ana.souza@semjidh.rn.gov.br")
        self.assertEqual(form.initial["solicitante_telefone"], "84988882222")
        self.assertEqual(form.initial["setor"], "Ouvidoria")
        self.assertEqual(form.initial["solicitante_cargo"], "Coordenadora")
        self.assertEqual(form.initial["solicitante_matricula"], "998877")

    def test_area_cliente_minhas_viagens_e_regra_cancelamento_24h(self):
        cliente1 = self._criar_usuario_aprovado("cli1", "cli1@semjidh.rn.gov.br")
        cliente2 = self._criar_usuario_aprovado("cli2", "cli2@semjidh.rn.gov.br")

        agora = timezone.localtime(timezone.now())
        saida_longe = agora + timedelta(hours=36)
        saida_perto = agora + timedelta(hours=10)

        v_longe = Viagem.objects.create(
            usuario_solicitante=cliente1,
            setor="Gabinete",
            destino="Mossoró",
            motivo="Audiência",
            data_ida=saida_longe.date(),
            horario_ida=saida_longe.time().replace(second=0, microsecond=0),
            data_volta=(saida_longe + timedelta(hours=4)).date(),
            horario_volta=(saida_longe + timedelta(hours=4)).time().replace(second=0, microsecond=0),
            servidores="Cli 1",
            solicitante="Cli 1",
            veiculo="Carro (4 lugares)",
            status="Pendente",
        )
        v_perto = Viagem.objects.create(
            usuario_solicitante=cliente1,
            setor="Gabinete",
            destino="Caicó",
            motivo="Reunião urgente",
            data_ida=saida_perto.date(),
            horario_ida=saida_perto.time().replace(second=0, microsecond=0),
            data_volta=(saida_perto + timedelta(hours=3)).date(),
            horario_volta=(saida_perto + timedelta(hours=3)).time().replace(second=0, microsecond=0),
            servidores="Cli 1",
            solicitante="Cli 1",
            veiculo="Carro (4 lugares)",
            status="Pendente",
        )
        v_outro = Viagem.objects.create(
            usuario_solicitante=cliente2,
            setor="SPM",
            destino="Assú",
            motivo="Visita de outro usuário",
            data_ida=saida_longe.date(),
            horario_ida=saida_longe.time().replace(second=0, microsecond=0),
            data_volta=(saida_longe + timedelta(hours=4)).date(),
            horario_volta=(saida_longe + timedelta(hours=4)).time().replace(second=0, microsecond=0),
            servidores="Cli 2",
            solicitante="Cli 2",
            veiculo="Carro (4 lugares)",
            status="Pendente",
        )

        self.client.force_login(cliente1)
        resp = self.client.get(reverse("minhas_viagens"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Mossoró")
        self.assertContains(resp, "Caicó")
        self.assertNotContains(resp, "Assú")

        # Cliente comum não acessa painel operacional nem altera status
        self.assertEqual(self.client.get(reverse("listar_viagens")).status_code, 403)

        # Não pode cancelar viagem de outro usuário (404)
        self.assertEqual(
            self.client.post(reverse("cancelar_minha_viagem", args=[v_outro.id])).status_code,
            404,
        )

        # Não pode cancelar viagem com menos de 24h
        self.client.post(reverse("cancelar_minha_viagem", args=[v_perto.id]))
        v_perto.refresh_from_db()
        self.assertEqual(v_perto.status, "Pendente")

        # Pode cancelar viagem com >= 24h
        self.client.post(reverse("cancelar_minha_viagem", args=[v_longe.id]))
        v_longe.refresh_from_db()
        self.assertEqual(v_longe.status, "Cancelada")
        self.assertTrue(
            LogAuditoria.objects.filter(
                acao="CANCELAMENTO_VIAGEM",
                usuario=cliente1,
                objeto_id=str(v_longe.id),
            ).exists()
        )

    def test_painel_permissoes_exclusivo_superusuario_e_delegacao(self):
        operador = self._criar_usuario_aprovado("operador", "op@semjidh.rn.gov.br")
        pendente = User.objects.create_user(username="novouser", email="novo@semjidh.rn.gov.br", password="Password123!")

        # Operador comum não acessa painel de permissões nem auditoria nem aprovações
        self.client.force_login(operador)
        self.assertEqual(self.client.get(reverse("gerenciar_permissoes")).status_code, 403)
        self.assertEqual(self.client.get(reverse("auditoria_logs")).status_code, 403)
        self.assertEqual(self.client.get(reverse("aprovar_cadastros")).status_code, 403)

        # Superusuário delega ambas as permissões ao operador
        self.client.force_login(self.superuser)
        resp = self.client.post(
            reverse("gerenciar_permissoes"),
            {
                "user_id": operador.id,
                "pode_aprovar_cadastros": "on",
                "pode_gerenciar_viagens": "on",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            LogAuditoria.objects.filter(acao="ALTERACAO_PERMISSOES", objeto_id=str(operador.id)).exists()
        )

        # Agora operador pode aprovar cadastros e gerenciar viagens, mas segue bloqueado em permissões/auditoria
        self.client.force_login(operador)
        self.assertEqual(self.client.get(reverse("aprovar_cadastros")).status_code, 200)
        self.assertEqual(self.client.get(reverse("listar_viagens")).status_code, 200)
        self.assertEqual(self.client.get(reverse("gerenciar_permissoes")).status_code, 403)
        self.assertEqual(self.client.get(reverse("auditoria_logs")).status_code, 403)

        # Operador aprova novo usuário
        self.client.post(
            reverse("aprovar_cadastros"),
            {"perfil_id": pendente.perfil.id, "acao": "aprovar"},
        )
        pendente.perfil.refresh_from_db()
        self.assertTrue(pendente.perfil.aprovado)

    def test_auditoria_automatica_filtros_e_admin_somente_leitura(self):
        agora = timezone.localtime(timezone.now())
        partida_exp = agora - timedelta(minutes=40)
        viagem = Viagem.objects.create(
            setor="Gabinete",
            destino="Natal",
            motivo="Teste auto",
            data_ida=partida_exp.date(),
            horario_ida=partida_exp.time().replace(second=0, microsecond=0),
            data_volta=partida_exp.date(),
            horario_volta=(partida_exp + timedelta(hours=1)).time().replace(second=0, microsecond=0),
            servidores="Servidor",
            solicitante="Chefe",
            veiculo="Carro (4 lugares)",
            status="Pendente",
        )
        call_command("auto_cancelar_viagens", verbosity=0)

        auto_log = LogAuditoria.objects.filter(
            acao="CANCELAMENTO_AUTOMATICO",
            usuario__isnull=True,
            objeto_id=str(viagem.id),
        ).first()
        self.assertIsNotNone(auto_log)

        # Filtros na tela de auditoria do superusuário
        self.client.force_login(self.superuser)
        resp = self.client.get(
            reverse("auditoria_logs"),
            {"usuario": "sistema", "acao": "CANCELAMENTO_AUTOMATICO"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Natal")

        # Django Admin somente leitura para LogAuditoria
        model_admin = admin_site._registry[LogAuditoria]
        req = RequestFactory().get("/admin/")
        req.user = self.superuser
        self.assertFalse(model_admin.has_add_permission(req))
        self.assertFalse(model_admin.has_change_permission(req, auto_log))
        self.assertFalse(model_admin.has_delete_permission(req, auto_log))
