from django.contrib import admin
from viagens.models import Viagem, Motorista, Carro, PerfilUsuario, LogAuditoria

admin.site.register(Viagem)
admin.site.register(Motorista)
admin.site.register(Carro)


@admin.register(PerfilUsuario)
class PerfilUsuarioAdmin(admin.ModelAdmin):
    list_display = ("user", "nome_completo", "setor", "email_confirmado", "status_aprovacao", "aprovado")
    list_filter = ("status_aprovacao", "email_confirmado", "aprovado", "setor")
    search_fields = ("user__username", "user__email", "nome_completo", "matricula")


@admin.register(LogAuditoria)
class LogAuditoriaAdmin(admin.ModelAdmin):
    """Exibe logs de auditoria em modo estritamente somente leitura."""

    list_display = ("data_hora", "usuario", "acao", "tipo_objeto", "objeto_id", "ip_address")
    list_filter = ("acao", "tipo_objeto", "data_hora")
    search_fields = ("usuario__username", "usuario__email", "descricao", "ip_address", "objeto_id")
    date_hierarchy = "data_hora"
    ordering = ("-data_hora",)

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in LogAuditoria._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
