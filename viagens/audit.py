import ipaddress
from .models import LogAuditoria


def obter_ip_cliente(request):
    """Extrai o IP do cliente considerando cabeçalhos de proxy reverso."""
    if not request:
        return None

    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        candidato = x_forwarded_for.split(",")[0].strip()
        try:
            ipaddress.ip_address(candidato)
            return candidato
        except ValueError:
            pass

    remote_addr = (request.META.get("REMOTE_ADDR") or "").strip()
    if remote_addr:
        try:
            ipaddress.ip_address(remote_addr)
            return remote_addr
        except ValueError:
            return None
    return None


def registrar_auditoria(
    acao,
    descricao,
    usuario=None,
    request=None,
    objeto=None,
    tipo_objeto="",
    objeto_id="",
):
    """Registra um evento persistente no LogAuditoria."""
    if usuario is None and request is not None:
        req_user = getattr(request, "user", None)
        if req_user is not None and getattr(req_user, "is_authenticated", False):
            usuario = req_user

    if objeto is not None:
        if not tipo_objeto:
            tipo_objeto = objeto.__class__.__name__
        if not objeto_id and getattr(objeto, "pk", None) is not None:
            objeto_id = str(objeto.pk)

    return LogAuditoria.objects.create(
        usuario=usuario,
        acao=acao,
        tipo_objeto=tipo_objeto[:60],
        objeto_id=str(objeto_id)[:50] if objeto_id else "",
        descricao=descricao,
        ip_address=obter_ip_cliente(request),
    )
