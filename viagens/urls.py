from django.urls import path
from . import views, views_auth

urlpatterns = [
    path('listar_viagens/', views.listar_viagens, name='listar_viagens'),
    path('solicitar_viagem/', views.solicitar_viagem, name='solicitar_viagem'),
    path('minhas-viagens/', views.minhas_viagens, name='minhas_viagens'),
    path('minhas-viagens/<int:viagem_id>/cancelar/', views.cancelar_minha_viagem, name='cancelar_minha_viagem'),
    path('designar_motorista/<int:viagem_id>/', views.designar_motorista, name='designar_motorista'),
    path('cadastrar_motorista/', views.cadastrar_motorista, name='cadastrar_motorista'),
    path('listar_motoristas/', views.listar_motoristas, name='listar_motoristas'),
    path('<int:id>/apagar/', views.apagar_viagem, name='apagar_viagem'),
    path('motorista/<int:id>/apagar/', views.apagar_motorista, name='apagar_motorista'),
    path('exportar_viagens/', views.exportar_viagens, name='exportar_viagens'),
    path('listar_carros/', views.listar_carros, name='listar_carros'),
    path('carro/<int:id>/apagar/', views.apagar_carro, name='apagar_carro'),
    path('cadastrar_carro/', views.cadastrar_carro, name='cadastrar_carro'),
    path('designar_carro/<int:viagem_id>/', views.designar_carro, name='designar_carro'),
    path('viagem/<int:viagem_id>/volta-real/', views.atualizar_volta_real, name='atualizar_volta_real'),
    path('motoristas/<int:motorista_id>/editar/', views.editar_motorista, name='editar_motorista'),
    path('cadastros-pendentes/', views_auth.aprovar_cadastros, name='aprovar_cadastros'),
    path('permissoes/', views_auth.gerenciar_permissoes, name='gerenciar_permissoes'),
    path('auditoria/', views_auth.auditoria_logs, name='auditoria_logs'),
]
