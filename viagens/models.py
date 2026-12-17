from datetime import datetime, timedelta
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

class Carro(models.Model):
    marca = models.CharField(max_length=20)
    modelo = models.CharField(max_length=30)
    placa = models.CharField(max_length=7)

    def __str__(self):
        return f"{self.marca} {self.modelo} - {self.placa}"

class Motorista(models.Model):
    nome = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    telefone = models.CharField("Telefone",max_length=20, blank=True, default="")

    def __str__(self):
        return self.nome

class Viagem(models.Model):

    SETOR_CHOICES = [
        ('Gabinete',   'Gabinete'),
        ('Comunicação','Comunicação'),
        ('Adjunto',    'Adjunto'),
        ('Ouvidoria',  'Ouvidoria'),
        ('Procon',     'Procon'),
        ('CODIS',      'CODIS'),
        ('COEPPIR',    'COEPPIR'),
        ('SEJUV',      'SEJUV'),
        ('SPM',        'SPM'),
        ('CPDH',       'CPDH'),
        ('CORDE',      'CORDE'),
        ('ASJUR',      'ASJUR'),
        ('UIAG',       'UIAG'),
        ('UIFP',       'UIFP'),
    ]

    VEICULOS_CHOICES = [
        ('Carro (4 lugares)', 'Carro (4 lugares)'),
        ('Carro (6 lugares)', 'Carro (6 lugares)'),
        ('Ônibus', 'Ônibus'),
    ]

    setor = models.CharField(
        max_length=12,
        choices=SETOR_CHOICES,
        verbose_name='Setor'
    )
    destino = models.CharField(max_length=100)
    
    data_ida = models.DateField()
    
    local_partida = models.TextField(default='SEMJIDH')
    horario_ida = models.TimeField(verbose_name='Horário de ida')
    data_volta = models.DateField()
    horario_volta = models.TimeField(verbose_name='Previsão de retorno')
    servidores = models.TextField()
    motorista = models.ForeignKey(Motorista, null=True, blank=True, on_delete=models.SET_NULL)
    usuario_solicitante = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='viagens_solicitadas',
        verbose_name='Usuário solicitante'
    )
    solicitante = models.CharField(null=False, blank=False, max_length=150)
    solicitante_email = models.EmailField(blank=True, default='', verbose_name='E-mail do solicitante')
    solicitante_telefone = models.CharField(max_length=20, blank=True, default='', verbose_name='Telefone do solicitante')
    solicitante_cargo = models.CharField(max_length=100, blank=True, default='', verbose_name='Cargo do solicitante')
    solicitante_matricula = models.CharField(max_length=30, blank=True, default='', verbose_name='Matrícula do solicitante')
    motivo = models.TextField(verbose_name='Motivo da viagem', default='', blank=False)
    excepcional = models.BooleanField(default=False, verbose_name="Viagem excepcional")
    processo = models.CharField(blank=True, null=True, max_length=23)
    
    STATUS_CHOICES = [
        ('Pendente', 'Pendente'),
        ('Atribuída', 'Atribuída'),
        ('Concluída', 'Concluída'),
        ('Cancelada', 'Cancelada'),
    ]

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Pendente'
    )
    
    criada_em = models.DateTimeField(auto_now_add=True)
    veiculo = models.CharField(
        max_length=20,
        choices=VEICULOS_CHOICES,
        verbose_name='Veículo'
    )
    carro = models.ForeignKey(Carro, null=True, blank=True, max_length=200, on_delete=models.SET_NULL)

    horario_volta_real = models.DateTimeField(null=True, blank=True, verbose_name="Volta")

    @property
    def servidores_lista(self):
        return [s.strip() for s in self.servidores.split(',') if s.strip()]

    def pode_ser_cancelada_pelo_cliente(self, agora=None):
        """Retorna True se faltarem 24h ou mais para a saída e a viagem não estiver concluída/cancelada."""
        if self.status in ('Cancelada', 'Concluída'):
            return False
        if not self.data_ida or not self.horario_ida:
            return False
        agora = agora or timezone.localtime(timezone.now())
        tz = timezone.get_current_timezone()
        dt_saida = timezone.make_aware(
            datetime.combine(self.data_ida, self.horario_ida),
            tz,
        )
        return (dt_saida - agora) >= timedelta(hours=24)

    def __str__(self):
        return f"{self.destino} - {self.data_ida}"


class PerfilUsuario(models.Model):
    """Perfil complementar do usuário com dados funcionais, confirmação de e-mail e aprovação."""

    STATUS_APROVACAO_CHOICES = [
        ('pendente', 'Em análise'),
        ('aprovado', 'Aprovado'),
        ('rejeitado', 'Rejeitado'),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='perfil',
        verbose_name='Usuário',
    )
    nome_completo = models.CharField(max_length=150, blank=True, default='', verbose_name='Nome completo')
    telefone = models.CharField(max_length=20, blank=True, default='', verbose_name='Telefone')
    setor = models.CharField(
        max_length=20,
        choices=Viagem.SETOR_CHOICES,
        blank=True,
        default='',
        verbose_name='Setor',
    )
    cargo = models.CharField(max_length=100, blank=True, default='', verbose_name='Cargo')
    matricula = models.CharField(max_length=30, blank=True, default='', verbose_name='Matrícula')

    email_confirmado = models.BooleanField(default=False, verbose_name='E-mail confirmado')
    aprovado = models.BooleanField(default=False, verbose_name='Cadastro aprovado')
    status_aprovacao = models.CharField(
        max_length=20,
        choices=STATUS_APROVACAO_CHOICES,
        default='pendente',
        verbose_name='Status da aprovação',
    )
    data_aprovacao = models.DateTimeField(null=True, blank=True, verbose_name='Data da aprovação')
    aprovado_por = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='cadastros_aprovados',
        verbose_name='Aprovado por',
    )
    motivo_rejeicao = models.TextField(blank=True, default='', verbose_name='Motivo da rejeição')

    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Perfil de Usuário'
        verbose_name_plural = 'Perfis de Usuários'
        permissions = [
            ('pode_aprovar_cadastros', 'Pode aprovar ou rejeitar novos cadastros de usuários'),
            ('pode_gerenciar_viagens', 'Pode gerenciar viagens (alterar status e designar motoristas e veículos)'),
        ]

    @property
    def nome_exibicao(self):
        return self.nome_completo or self.user.get_full_name() or self.user.username

    @property
    def pode_fazer_login(self):
        if self.user.is_superuser:
            return True
        return self.email_confirmado and self.aprovado and self.status_aprovacao == 'aprovado'

    def __str__(self):
        return f"{self.nome_exibicao} ({self.user.username})"


class LogAuditoria(models.Model):
    """Registro persistente e imutável das ações realizadas por usuários ou pelo sistema."""

    ACAO_CHOICES = [
        ('LOGIN', 'Login'),
        ('LOGOUT', 'Logout'),
        ('LOGIN_BLOQUEADO', 'Tentativa de login bloqueada'),
        ('SOLICITACAO_CADASTRO', 'Solicitação de cadastro'),
        ('CONFIRMACAO_EMAIL', 'Confirmação de e-mail'),
        ('REDEFINICAO_SENHA', 'Redefinição de senha'),
        ('APROVACAO_USUARIO', 'Aprovação de usuário'),
        ('REJEICAO_USUARIO', 'Rejeição de usuário'),
        ('ALTERACAO_PERMISSOES', 'Alteração de permissões'),
        ('EDICAO_PERFIL', 'Edição de perfil'),
        ('CRIACAO_VIAGEM', 'Criação de viagem'),
        ('ALTERACAO_STATUS_VIAGEM', 'Alteração de status de viagem'),
        ('DESIGNACAO_VIAGEM', 'Designação de motorista/veículo'),
        ('CANCELAMENTO_VIAGEM', 'Cancelamento de viagem'),
        ('CANCELAMENTO_AUTOMATICO', 'Cancelamento automático de viagem'),
        ('CONCLUSAO_AUTOMATICA', 'Conclusão automática de viagem'),
        ('EXCLUSAO_VIAGEM', 'Exclusão de viagem'),
        ('REGISTRO_VOLTA_REAL', 'Registro de volta real'),
        ('CADASTRO_MOTORISTA', 'Cadastro de motorista'),
        ('EDICAO_MOTORISTA', 'Edição de motorista'),
        ('EXCLUSAO_MOTORISTA', 'Exclusão de motorista'),
        ('CADASTRO_CARRO', 'Cadastro de veículo'),
        ('EXCLUSAO_CARRO', 'Exclusão de veículo'),
    ]

    usuario = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='logs_auditoria',
        verbose_name='Usuário responsável',
    )
    acao = models.CharField(
        max_length=50,
        choices=ACAO_CHOICES,
        db_index=True,
        verbose_name='Tipo de ação',
    )
    tipo_objeto = models.CharField(max_length=60, blank=True, default='', verbose_name='Tipo do objeto')
    objeto_id = models.CharField(max_length=50, blank=True, default='', verbose_name='ID do objeto')
    descricao = models.TextField(verbose_name='Descrição da alteração')
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='Endereço IP')
    data_hora = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='Data e hora')

    class Meta:
        ordering = ['-data_hora']
        verbose_name = 'Log de Auditoria'
        verbose_name_plural = 'Logs de Auditoria'

    def __str__(self):
        ator = self.usuario.username if self.usuario else 'Sistema'
        return f"[{self.data_hora:%d/%m/%Y %H:%M}] {ator} - {self.get_acao_display()}"
