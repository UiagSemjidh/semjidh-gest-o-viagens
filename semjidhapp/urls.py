from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from viagens import views, views_auth

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('viagens/', include('viagens.urls')),
    path('accounts/login/', views_auth.CustomLoginView.as_view(), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('accounts/cadastro/', views_auth.cadastro_usuario, name='cadastro'),
    path('accounts/confirmar-email/<uidb64>/<token>/', views_auth.confirmar_email, name='confirmar_email'),
    path('accounts/reenviar-confirmacao/', views_auth.reenviar_confirmacao, name='reenviar_confirmacao'),
    path('accounts/perfil/', views_auth.perfil_usuario, name='perfil_usuario'),
    path('accounts/senha/redefinir/', views_auth.CustomPasswordResetView.as_view(), name='password_reset'),
    path(
        'accounts/senha/redefinir/enviado/',
        auth_views.PasswordResetDoneView.as_view(template_name='registration/password_reset_done.html'),
        name='password_reset_done',
    ),
    path(
        'accounts/senha/confirmar/<uidb64>/<token>/',
        views_auth.CustomPasswordResetConfirmView.as_view(),
        name='password_reset_confirm',
    ),
    path(
        'accounts/senha/concluido/',
        auth_views.PasswordResetCompleteView.as_view(template_name='registration/password_reset_complete.html'),
        name='password_reset_complete',
    ),
]
