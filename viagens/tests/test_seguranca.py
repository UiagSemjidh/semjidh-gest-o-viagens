from datetime import time, timedelta

from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from viagens.forms import CarroForm
from viagens.models import Carro, Motorista, PerfilUsuario, Viagem


class SegurancaEstabilidadeTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.cliente = self._criar_usuario("cliente_sec", "cli_sec@semjidh.rn.gov.br")
        self.gestor = self._criar_usuario("gestor_sec", "gestor_sec@semjidh.rn.gov.br")

        ct = ContentType.objects.get_for_model(PerfilUsuario)
        perm_viagens = Permission.objects.get(content_type=ct, codename="pode_gerenciar_viagens")
        self.gestor.user_permissions.add(perm_viagens)

        self.motorista = Motorista.objects.create(
            nome="Motorista Seguro",
            email="motorista_sec@semjidh.rn.gov.br",
            telefone="84999990000",
        )
        self.carro = Carro.objects.create(marca="VW", modelo="Gol", placa="XYZ1A23")

        hoje = timezone.localdate()
        self.viagem = Viagem.objects.create(
            usuario_solicitante=self.cliente,
            setor="Gabinete",
            destino="=cmd|'/C calc'!A0",
            motivo="Teste CSV e controle de acesso",
            data_ida=hoje + timedelta(days=5),
            horario_ida=time(8, 0),
            data_volta=hoje + timedelta(days=5),
            horario_volta=time(16, 0),
            servidores="Servidor 1",
            solicitante="+malicioso",
            processo="@proc",
            veiculo="Carro (4 lugares)",
            motorista=self.motorista,
            carro=self.carro,
            status="Atribuída",
        )

    def _criar_usuario(self, username, email):
        user = User.objects.create_user(username=username, email=email, password="Password123!")
        perfil = user.perfil
        perfil.email_confirmado = True
        perfil.aprovado = True
        perfil.status_aprovacao = "aprovado"
        perfil.save()
        return user

    def test_rotas_operacionais_exigem_login_e_permissao(self):
        rotas_get = [
            reverse("listar_viagens"),
            reverse("designar_motorista", args=[self.viagem.id]),
            reverse("designar_carro", args=[self.viagem.id]),
            reverse("exportar_viagens"),
            reverse("cadastrar_motorista"),
            reverse("listar_motoristas"),
            reverse("editar_motorista", args=[self.motorista.id]),
            reverse("cadastrar_carro"),
            reverse("listar_carros"),
        ]

        # Usuário anônimo -> redireciona para login (302)
        for url in rotas_get:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f"Esperava 302 em {url} para anônimo")
            self.assertIn("/accounts/login/", resp.url)

        # Cliente autenticado sem permissão -> 403 Forbidden
        self.client.force_login(self.cliente)
        for url in rotas_get:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 403, f"Esperava 403 em {url} para cliente")

        # Solicitar viagem exige login (anônimo -> 302 login; cliente autenticado -> 200)
        self.client.logout()
        url_solicitar = reverse("solicitar_viagem")
        resp_anon_get = self.client.get(url_solicitar)
        self.assertEqual(resp_anon_get.status_code, 302)
        self.assertIn("/accounts/login/", resp_anon_get.url)

        total_antes = Viagem.objects.count()
        resp_anon_post = self.client.post(url_solicitar, {"destino": "Bloqueada"})
        self.assertEqual(resp_anon_post.status_code, 302)
        self.assertIn("/accounts/login/", resp_anon_post.url)
        self.assertEqual(Viagem.objects.count(), total_antes)

        self.client.force_login(self.cliente)
        self.assertEqual(self.client.get(url_solicitar).status_code, 200)

        # POST em editar_motorista e atualizar_volta_real sem permissão -> 403
        self.assertEqual(
            self.client.post(reverse("editar_motorista", args=[self.motorista.id]), {"nome": "Hack"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("atualizar_volta_real", args=[self.viagem.id]), {}).status_code,
            403,
        )

    def test_rotas_destrutivas_rejeitam_get_com_405(self):
        self.client.force_login(self.gestor)
        rotas_post_only = [
            reverse("apagar_viagem", args=[self.viagem.id]),
            reverse("apagar_motorista", args=[self.motorista.id]),
            reverse("apagar_carro", args=[self.carro.id]),
            reverse("atualizar_volta_real", args=[self.viagem.id]),
        ]
        for url in rotas_post_only:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 405, f"Esperava 405 em GET {url}")

        self.client.force_login(self.cliente)
        resp_cli = self.client.get(reverse("cancelar_minha_viagem", args=[self.viagem.id]))
        self.assertEqual(resp_cli.status_code, 405)

    def test_ids_invalidos_nao_geram_erro_500(self):
        self.client.force_login(self.gestor)

        # Filtro motorista não numérico em listar_viagens
        resp = self.client.get(reverse("listar_viagens"), {"motorista": "abc"})
        self.assertEqual(resp.status_code, 200)

        # Ação em massa e individual com IDs inválidos
        resp_massa = self.client.post(
            reverse("listar_viagens"),
            {"tipo_post": "acao_massa", "acao": "status_Cancelada", "viagens_ids": ["abc", ""]},
        )
        self.assertEqual(resp_massa.status_code, 302)

        resp_ind = self.client.post(
            reverse("listar_viagens"),
            {"tipo_post": "alterar_status_individual", "viagem_id": "abc", "status": "Concluída"},
        )
        self.assertEqual(resp_ind.status_code, 302)

        # designar_motorista e designar_carro com ID inválido -> 400
        self.assertEqual(
            self.client.post(
                reverse("designar_motorista", args=[self.viagem.id]),
                {"motorista": "abc", "carro": ""},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(reverse("designar_carro", args=[self.viagem.id]), {"carro": ""}).status_code,
            400,
        )

    def test_exportar_csv_sanitiza_formulas(self):
        self.client.force_login(self.gestor)
        resp = self.client.get(reverse("exportar_viagens"))
        self.assertEqual(resp.status_code, 200)
        conteudo = resp.content.decode("utf-8-sig")

        self.assertIn("'=cmd|'/C calc'!A0", conteudo)
        self.assertIn("'+malicioso", conteudo)
        self.assertIn("'@proc", conteudo)

    def test_carro_form_normaliza_placa_com_hifen(self):
        form = CarroForm(data={"marca": "Fiat", "modelo": "Uno", "placa": "abc-1d23"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["placa"], "ABC1D23")

        form_invalido = CarroForm(data={"marca": "Fiat", "modelo": "Uno", "placa": "ABC12"})
        self.assertFalse(form_invalido.is_valid())
        self.assertIn("placa", form_invalido.errors)
