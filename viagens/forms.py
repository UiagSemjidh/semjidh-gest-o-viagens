from datetime import datetime, time, timedelta
from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, SetPasswordForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .audit import registrar_auditoria
from .backends import buscar_usuario_por_identificador
from .models import Carro, Motorista, PerfilUsuario, Viagem

User = get_user_model()


class ViagemForm(forms.ModelForm):
    horario_ida = forms.TimeField(
        required=True,
        input_formats=['%H:%M', '%H:%M:%S'],
        error_messages={'required': 'O horário de saída é obrigatório.'},
        widget=forms.TimeInput(
            format='%H:%M',
            attrs={'placeholder': 'HH:MM', 'type': 'time', 'class': 'form-control', 'required': 'required'}
        )
    )
    horario_volta = forms.TimeField(
        required=True,
        input_formats=['%H:%M', '%H:%M:%S'],
        error_messages={'required': 'O horário de retorno é obrigatório.'},
        widget=forms.TimeInput(
            format='%H:%M',
            attrs={'placeholder': 'HH:MM', 'type': 'time', 'class': 'form-control', 'required': 'required'}
        )
    )
    data_ida = forms.DateField(
        required=True,
        input_formats=['%Y-%m-%d', '%d/%m/%Y'],
        error_messages={'required': 'A data de saída é obrigatória.'},
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'type': 'date', 'class': 'form-control', 'required': 'required'}
        )
    )
    data_volta = forms.DateField(
        required=True,
        input_formats=['%Y-%m-%d', '%d/%m/%Y'],
        error_messages={'required': 'A data de retorno é obrigatória.'},
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'type': 'date', 'class': 'form-control', 'required': 'required'}
        )
    )
    processo = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Digite o número de processo, se houver',
            'class': 'form-control'
        })
    )
    solicitante_email = forms.EmailField(
        required=False,
        label='E-mail do solicitante',
        widget=forms.EmailInput(attrs={
            'placeholder': 'E-mail de contato',
            'class': 'form-control',
        })
    )
    solicitante_telefone = forms.CharField(
        required=False,
        label='Telefone do solicitante',
        widget=forms.TextInput(attrs={
            'placeholder': '(84) 99999-9999',
            'class': 'form-control',
            'inputmode': 'tel',
        })
    )
    solicitante_cargo = forms.CharField(
        required=False,
        label='Cargo',
        widget=forms.TextInput(attrs={
            'placeholder': 'Cargo ou função',
            'class': 'form-control',
        })
    )
    solicitante_matricula = forms.CharField(
        required=False,
        label='Matrícula',
        widget=forms.TextInput(attrs={
            'placeholder': 'Número de matrícula',
            'class': 'form-control',
        })
    )

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        initial = dict(kwargs.get('initial') or {})

        if user is not None and getattr(user, 'is_authenticated', False):
            perfil = getattr(user, 'perfil', None)
            nome_padrao = (
                (perfil.nome_completo if perfil else '')
                or user.get_full_name()
                or user.username
            )
            initial.setdefault('solicitante', nome_padrao)
            if user.email:
                initial.setdefault('solicitante_email', user.email)
            if perfil:
                if perfil.telefone:
                    initial.setdefault('solicitante_telefone', perfil.telefone)
                if perfil.setor and perfil.setor in dict(Viagem.SETOR_CHOICES):
                    initial.setdefault('setor', perfil.setor)
                if perfil.cargo:
                    initial.setdefault('solicitante_cargo', perfil.cargo)
                if perfil.matricula:
                    initial.setdefault('solicitante_matricula', perfil.matricula)

        kwargs['initial'] = initial
        super().__init__(*args, **kwargs)
        self.fields['data_ida'].required = True
        self.fields['horario_ida'].required = True
        self.fields['data_volta'].required = True
        self.fields['horario_volta'].required = True

    class Meta:
        model = Viagem
        fields = [
            'destino', 'excepcional', 'motivo', 'veiculo', 'data_ida', 'local_partida',
            'horario_ida', 'data_volta', 'horario_volta', 'servidores',
            'setor', 'solicitante', 'solicitante_email', 'solicitante_telefone',
            'solicitante_cargo', 'solicitante_matricula', 'processo'
        ]
        widgets = {
            'destino': forms.TextInput(attrs={
                'placeholder': 'Digite para onde será a viagem',
                'type': 'text',
                'class': 'form-control'
            }),
            'excepcional': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'motivo': forms.Textarea(attrs={
                'placeholder': 'Descreva detalhadamente a justificativa e o motivo da viagem',
                'rows': 3,
                'class': 'form-control'
            }),
            'veiculo': forms.Select(attrs={
                'class': 'form-select'
            }),
            'local_partida': forms.TextInput(attrs={
                'placeholder': 'Qual ponto inicial da viagem?',
                'type': 'text',
                'class': 'form-control'
            }),
            'horario_ida': forms.TimeInput(format='%H:%M', attrs={
                'placeholder': 'HH:MM',
                'type': 'time',
                'class': 'form-control'
            }),
            'horario_volta': forms.TimeInput(format='%H:%M', attrs={
                'placeholder': 'HH:MM',
                'type': 'time',
                'class': 'form-control'
            }),
            'servidores': forms.TextInput(attrs={
                'placeholder': 'Digite os nomes dos servidores separados por vírgula',
                'class': 'form-control'
            }),
            'setor': forms.Select(attrs={
                'class': 'form-select'
            }),
            'solicitante': forms.TextInput(attrs={
                'placeholder': 'Digite o nome do solicitante',
                'class': 'form-control'
            }),
        }

    def clean(self):
        cleaned_data = super().clean()
        data_ida = cleaned_data.get('data_ida')
        horario_ida = cleaned_data.get('horario_ida')
        data_volta = cleaned_data.get('data_volta')
        horario_volta = cleaned_data.get('horario_volta')
        excepcional = cleaned_data.get('excepcional', False)

        agora = timezone.localtime(timezone.now())
        tz = timezone.get_current_timezone()

        if data_ida:
            hora_saida = horario_ida or time.min
            dt_saida = timezone.make_aware(
                datetime.combine(data_ida, hora_saida),
                tz,
            )

            if excepcional:
                # Viagem excepcional libera o prazo de 48h, mas não permite agendar no passado
                if horario_ida and dt_saida < agora:
                    self.add_error(
                        'horario_ida',
                        'O horário de saída não pode estar no passado.'
                    )
                elif not horario_ida and data_ida < agora.date():
                    self.add_error(
                        'data_ida',
                        'A data de saída não pode estar no passado.'
                    )
            else:
                limite_minimo = agora + timedelta(hours=48)
                if dt_saida < limite_minimo:
                    data_sugerida = limite_minimo.strftime('%d/%m/%Y às %H:%M')
                    self.add_error(
                        'data_ida',
                        f'A solicitação deve ser feita com pelo menos 48 horas de antecedência '
                        f'(a partir de {data_sugerida}). Caso seja urgente, marque a opção "Viagem excepcional".'
                    )

        if data_ida and data_volta:
            if data_volta < data_ida:
                self.add_error(
                    'data_volta',
                    'A data de retorno não pode ser anterior à data de saída.'
                )
            elif data_volta == data_ida and horario_ida and horario_volta:
                if horario_volta <= horario_ida:
                    self.add_error(
                        'horario_volta',
                        'No mesmo dia, o horário de retorno deve ser posterior ao horário de saída.'
                    )

        return cleaned_data


class CadastroForm(UserCreationForm):
    nome_completo = forms.CharField(
        label='Nome completo',
        max_length=150,
        required=True,
        widget=forms.TextInput(attrs={
            'placeholder': 'Seu nome completo',
            'class': 'form-control',
        }),
    )
    email = forms.EmailField(
        label='E-mail institucional ou pessoal',
        required=True,
        widget=forms.EmailInput(attrs={
            'placeholder': 'seu.email@semjidh.rn.gov.br',
            'class': 'form-control',
        }),
    )
    telefone = forms.CharField(
        label='Telefone',
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': '(84) 99999-9999',
            'class': 'form-control',
            'inputmode': 'tel',
        }),
    )
    setor = forms.ChoiceField(
        label='Setor',
        required=False,
        choices=[('', 'Selecione o setor')] + Viagem.SETOR_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    cargo = forms.CharField(
        label='Cargo',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Ex.: Assessor técnico',
            'class': 'form-control',
        }),
    )
    matricula = forms.CharField(
        label='Matrícula',
        max_length=30,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Número da matrícula',
            'class': 'form-control',
        }),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            'username',
            'nome_completo',
            'email',
            'telefone',
            'setor',
            'cargo',
            'matricula',
            'password1',
            'password2',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Nome de usuário'
        self.fields['username'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Escolha um usuário para login',
        })
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Crie uma senha segura',
        })
        self.fields['password2'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Repita a senha',
        })

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('Já existe uma conta cadastrada com este e-mail.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        nome_completo = self.cleaned_data['nome_completo'].strip()
        user.email = self.cleaned_data['email']
        user.first_name = nome_completo[:150]
        user.is_active = True

        if commit:
            user.save()
            perfil, _ = PerfilUsuario.objects.get_or_create(user=user)
            perfil.nome_completo = nome_completo
            perfil.telefone = (self.cleaned_data.get('telefone') or '').strip()
            perfil.setor = self.cleaned_data.get('setor') or ''
            perfil.cargo = (self.cleaned_data.get('cargo') or '').strip()
            perfil.matricula = (self.cleaned_data.get('matricula') or '').strip()
            perfil.email_confirmado = False
            perfil.aprovado = False
            perfil.status_aprovacao = 'pendente'
            perfil.save()
        return user


class CustomAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label='Usuário ou E-mail',
        widget=forms.TextInput(attrs={
            'autofocus': True,
            'class': 'form-control',
            'placeholder': 'Digite seu usuário ou e-mail',
        }),
    )
    password = forms.CharField(
        label='Senha',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'current-password',
            'class': 'form-control',
            'placeholder': 'Digite sua senha',
        }),
    )

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')

        if username is not None and password:
            self.user_cache = authenticate(
                self.request,
                username=username,
                password=password,
            )
            if self.user_cache is None:
                candidato = buscar_usuario_por_identificador(username)
                if candidato is not None and candidato.check_password(password):
                    if not candidato.is_active:
                        raise ValidationError(
                            'Esta conta está desativada. Entre em contato com a administração.',
                            code='inactive',
                        )
                    perfil = getattr(candidato, 'perfil', None)
                    if not candidato.is_superuser and perfil is not None:
                        if perfil.status_aprovacao == 'rejeitado':
                            registrar_auditoria(
                                acao='LOGIN_BLOQUEADO',
                                descricao=f"Tentativa de login bloqueada para '{candidato.username}': cadastro rejeitado.",
                                usuario=candidato,
                                request=self.request,
                                objeto=candidato,
                            )
                            motivo = f" Motivo: {perfil.motivo_rejeicao}" if perfil.motivo_rejeicao else ""
                            raise ValidationError(
                                f'Seu cadastro não foi aprovado.{motivo}',
                                code='rejected',
                            )
                        if not perfil.email_confirmado:
                            registrar_auditoria(
                                acao='LOGIN_BLOQUEADO',
                                descricao=f"Tentativa de login bloqueada para '{candidato.username}': e-mail ainda não confirmado.",
                                usuario=candidato,
                                request=self.request,
                                objeto=candidato,
                            )
                            raise ValidationError(
                                'Você precisa confirmar seu e-mail antes de acessar o sistema. '
                                'Verifique sua caixa de entrada ou solicite o reenvio da confirmação.',
                                code='email_unconfirmed',
                            )
                        if not perfil.aprovado or perfil.status_aprovacao != 'aprovado':
                            registrar_auditoria(
                                acao='LOGIN_BLOQUEADO',
                                descricao=f"Tentativa de login bloqueada para '{candidato.username}': cadastro aguardando aprovação administrativa.",
                                usuario=candidato,
                                request=self.request,
                                objeto=candidato,
                            )
                            raise ValidationError(
                                'Seu e-mail já foi confirmado, mas seu cadastro está em análise '
                                'aguardando aprovação de um administrador.',
                                code='pending_approval',
                            )

                raise self.get_invalid_login_error()
            else:
                self.confirm_login_allowed(self.user_cache)

        return self.cleaned_data


class PerfilForm(forms.ModelForm):
    email = forms.EmailField(
        label='E-mail',
        required=True,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'seu.email@semjidh.rn.gov.br',
        }),
    )

    class Meta:
        model = PerfilUsuario
        fields = ['nome_completo', 'telefone', 'setor', 'cargo', 'matricula']
        widgets = {
            'nome_completo': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nome completo',
            }),
            'telefone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '(84) 99999-9999',
                'inputmode': 'tel',
            }),
            'setor': forms.Select(attrs={
                'class': 'form-select',
            }),
            'cargo': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Cargo ou função',
            }),
            'matricula': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Matrícula funcional',
            }),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user')
        super().__init__(*args, **kwargs)
        self.fields['email'].initial = self.user.email
        self.fields['nome_completo'].required = True
        self.fields['setor'].choices = [('', 'Selecione o setor')] + Viagem.SETOR_CHOICES

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.user.pk).exists():
            raise ValidationError('Este e-mail já está em uso por outro usuário.')
        return email

    def save(self, commit=True):
        perfil = super().save(commit=False)
        alteracoes = []

        campos_perfil = [
            ('nome_completo', 'Nome'),
            ('telefone', 'Telefone'),
            ('setor', 'Setor'),
            ('cargo', 'Cargo'),
            ('matricula', 'Matrícula'),
        ]
        instancia_db = PerfilUsuario.objects.filter(pk=perfil.pk).first()
        for campo, rotulo in campos_perfil:
            valor_antigo = getattr(instancia_db, campo, '') if instancia_db else ''
            valor_novo = (getattr(perfil, campo) or '').strip()
            setattr(perfil, campo, valor_novo)
            if valor_antigo != valor_novo:
                alteracoes.append(f"{rotulo}: '{valor_antigo or 'vazio'}' -> '{valor_novo or 'vazio'}'")

        email_antigo = self.user.email or ''
        email_novo = self.cleaned_data['email']
        if email_antigo != email_novo:
            alteracoes.append(f"E-mail: '{email_antigo or 'vazio'}' -> '{email_novo}'")

        if commit:
            self.user.email = email_novo
            self.user.first_name = perfil.nome_completo[:150]
            self.user.save(update_fields=['email', 'first_name'])
            perfil.save()

        self.alteracoes = alteracoes
        return perfil


class ReenviarConfirmacaoForm(forms.Form):
    email = forms.EmailField(
        label='E-mail cadastrado',
        required=True,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'Digite o e-mail informado no cadastro',
        }),
    )


class CustomPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        label='E-mail',
        max_length=254,
        widget=forms.EmailInput(attrs={
            'autocomplete': 'email',
            'class': 'form-control',
            'placeholder': 'Digite o e-mail cadastrado na conta',
        }),
    )


class CustomSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_password1'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Digite a nova senha',
        })
        self.fields['new_password2'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Confirme a nova senha',
        })


class MotoristaForm(forms.ModelForm):
    class Meta:
        model = Motorista
        fields = ['nome', 'email', 'telefone']
        widgets = {
            'nome': forms.TextInput(attrs={
                'placeholder': 'Nome do Motorista',
                'class': 'form-control'
            }),
            'email': forms.EmailInput(attrs={
                'placeholder': 'Email do Motorista',
                'class': 'form-control'
            }),
            'telefone': forms.TextInput(attrs={
                'placeholder': 'Telefone do Motorista',
                'class': 'form-control',
                'inputmode': 'tel',
            })
        }


class CarroForm(forms.ModelForm):
    placa = forms.CharField(
        label='Placa',
        max_length=10,
        widget=forms.TextInput(attrs={
            'placeholder': 'Ex.: ABC1D23',
            'class': 'form-control'
        }),
    )

    class Meta:
        model = Carro
        fields = ['marca', 'modelo', 'placa']
        widgets = {
            'marca': forms.TextInput(attrs={
                'placeholder': 'Marca do carro',
                'class': 'form-control'
            }),
            'modelo': forms.TextInput(attrs={
                'placeholder': 'Modelo do carro',
                'class': 'form-control'
            }),
        }

    def clean_placa(self):
        placa = (self.cleaned_data.get('placa') or '').strip().upper().replace('-', '').replace(' ', '')
        if len(placa) != 7 or not placa.isalnum():
            raise ValidationError('Informe uma placa válida com 7 caracteres (ex.: ABC1D23 ou ABC1234).')
        return placa
