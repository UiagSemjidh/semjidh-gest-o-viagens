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
    horario_ida = models.TimeField(null=True, blank=True, verbose_name='Horário de ida')
    data_volta = models.DateField()
    horario_volta = models.TimeField(null=True, blank=True, verbose_name='Previsão de retorno')
    servidores = models.TextField()
    motorista = models.ForeignKey(Motorista, null=True, blank=True, on_delete=models.SET_NULL)
    solicitante = models.CharField(null=False, blank=False, max_length=30)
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
        return self.servidores.split(',')

    def __str__(self):
        return f"{self.destino} - {self.data_ida}"
