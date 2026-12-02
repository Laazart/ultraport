from datetime import timedelta

from django.conf import settings
from django.db.models import Q

from usuarios.models import Usuario, UsuarioPuesto, UsuarioLicencia, UsuarioMaquinaria
from usuarios.permissions import Roles
from .models import Asignacion, ESTADOS_ACTIVOS, NotificacionInasistencia

VENTANA_RACHA_DIAS = 14
MSG_AVISO_APROBADO = 'Tiene una inasistencia aprobada para este turno.'
MSG_AVISO_PENDIENTE = 'Tiene un aviso pendiente para este turno.'


def avisos_que_cubren(fecha, bloque, estados, usuarios=None):
    """
    Avisos (en esos estados) que cubren el turno `bloque` de la malla del día `fecha`.

    El turno pertenece al día en que empieza: el 3° turno del día X lo cubre un
    aviso para X aunque termine en X+1. Un aviso sin turnos cubre todo el día.
    Sin fecha_fin, el aviso es solo por fecha_inicio. `usuarios`: uno o varios.
    """
    qs = avisos_del_dia(fecha, estados).filter(Q(bloques__isnull=True) | Q(bloques=bloque))
    if usuarios is not None:
        if isinstance(usuarios, Usuario):
            qs = qs.filter(id_usuario=usuarios)
        else:
            qs = qs.filter(id_usuario__in=usuarios)
    return qs.distinct()


def avisos_del_dia(fecha, estados):
    """Avisos (en esos estados) cuyo rango de fechas incluye `fecha`."""
    return (
        NotificacionInasistencia.objects
        .filter(estado__in=estados, fecha_inicio__lte=fecha)
        .filter(Q(fecha_fin__gte=fecha) | Q(fecha_fin__isnull=True, fecha_inicio=fecha))
    )


def coberturas_por_estado(fecha, estados):
    """
    {estado: {id_usuario: None | {id_bloque, ...}}} de los avisos del día, por
    estado (None = todo el día). Una sola consulta (más el prefetch de turnos)
    sin importar cuántos estados, avisos o asignaciones haya: sirve para marcar
    una malla completa. Misma regla que avisos_que_cubren (rango de
    avisos_del_dia, sin turnos = todo el día, el turno es del día de su malla).
    """
    coberturas = {estado: {} for estado in estados}
    for aviso in avisos_del_dia(fecha, estados).prefetch_related('bloques'):
        ids = {b.pk for b in aviso.bloques.all()}
        cobertura = coberturas[aviso.estado]
        actual = cobertura.get(aviso.id_usuario_id, set())
        cobertura[aviso.id_usuario_id] = None if not ids or actual is None else actual | ids
    return coberturas


def cubre(cobertura, id_usuario, id_bloque):
    """True si la cobertura (una de coberturas_por_estado) incluye ese turno."""
    if id_usuario not in cobertura:
        return False
    bloques = cobertura[id_usuario]
    return bloques is None or id_bloque in bloques
def asignaciones_activas(usuario, desde, hasta, excluir_id=None):
    qs = (
        Asignacion.objects
        .filter(
            id_usuario=usuario,
            estado__in=ESTADOS_ACTIVOS,
            id_turno__id_malla__fecha__range=(desde, hasta),
        )
        .select_related('id_turno__id_malla', 'id_turno__id_bloque')
    )
    if excluir_id is not None:
        qs = qs.exclude(pk=excluir_id)
    return qs


def asignaciones_de_la_semana(usuario, fecha, excluir_id=None):
    lunes = fecha - timedelta(days=fecha.weekday())
    domingo = lunes + timedelta(days=6)
    return list(asignaciones_activas(usuario, lunes, domingo, excluir_id))


def horas_de_la_semana(usuario, fecha, excluir_id=None):
    return sum(
        a.id_turno.id_bloque.duracion_horas()
        for a in asignaciones_de_la_semana(usuario, fecha, excluir_id)
    )
def _largo_racha_nocturna(usuario, fecha, excluir_id=None):
    desde = fecha - timedelta(days=VENTANA_RACHA_DIAS)
    hasta = fecha + timedelta(days=VENTANA_RACHA_DIAS)
    noches = {
        a.id_turno.id_malla.fecha
        for a in asignaciones_activas(usuario, desde, hasta, excluir_id)
        if a.id_turno.id_bloque.es_nocturno
    }
    noches.add(fecha)

    racha = 1
    d = fecha - timedelta(days=1)
    while d in noches:
        racha += 1
        d -= timedelta(days=1)
    d = fecha + timedelta(days=1)
    while d in noches:
        racha += 1
        d += timedelta(days=1)
    return racha
def validar_competencias(usuario, turno):
    errores = []
    fecha = turno.id_malla.fecha
    if not UsuarioPuesto.objects.filter(id_usuario=usuario, id_puesto=turno.id_puesto).exists():
        errores.append(f'No tiene el puesto requerido: {turno.id_puesto}.')
    maquina = turno.id_maquinaria_req
    if maquina:
        if not UsuarioMaquinaria.objects.filter(
            Q(fecha_vencimiento__isnull=True) | Q(fecha_vencimiento__gte=fecha),
            id_usuario=usuario,
            id_maquinaria=maquina,
        ).exists():
            errores.append(f'No está certificado para operar: {maquina.nombre_maquinaria}.')

    licencia_requerida = turno.id_tipo_licencia_req
    if licencia_requerida is None and maquina is not None:
        licencia_requerida = maquina.id_tipo_licencia_requerida
    if licencia_requerida and not UsuarioLicencia.objects.filter(
        id_usuario=usuario,
        id_tipo_licencia=licencia_requerida,
        fecha_vencimiento__gte=fecha,
    ).exists():
        errores.append(f'No tiene licencia vigente: {licencia_requerida.nombre_licencia}.')

    return errores


def validar_asignacion(usuario, turno, excluir_id=None):
    fecha = turno.id_malla.fecha
    bloque = turno.id_bloque

    if usuario.id_rol_id != Roles.TRABAJADOR:
        return ['Solo se pueden asignar usuarios con rol Trabajador.']
    if usuario.estado != 'activo' or not usuario.is_active:
        return ['El trabajador no está activo.']
    contrato = usuario.id_contrato
    if contrato is None:
        return ['El trabajador no tiene contrato asignado.']
    inicio, fin = bloque.intervalo(fecha)
    if avisos_que_cubren(fecha, bloque, [NotificacionInasistencia.APROBADO], usuario).exists():
        return [MSG_AVISO_APROBADO]
    errores = validar_competencias(usuario, turno)
    if errores:
        return errores

    descanso_minimo = timedelta(hours=settings.HORARIO_DESCANSO_MINIMO_HORAS)
    cercanas = asignaciones_activas(
        usuario, fecha - timedelta(days=1), fecha + timedelta(days=1), excluir_id
    )
    hay_traslape = False
    falta_descanso = False
    for otra in cercanas:
        ini_o, fin_o = otra.id_turno.id_bloque.intervalo(otra.id_turno.id_malla.fecha)
        if inicio < fin_o and ini_o < fin:
            hay_traslape = True
        elif max(ini_o - fin, inicio - fin_o) < descanso_minimo:
            falta_descanso = True
    if hay_traslape:
        errores.append('Se traslapa con otro turno asignado.')
    if falta_descanso:
        errores.append(
            f'No respeta el descanso mínimo de {settings.HORARIO_DESCANSO_MINIMO_HORAS} h entre turnos.'
        )

    semana = asignaciones_de_la_semana(usuario, fecha, excluir_id)
    horas_semana = sum(a.id_turno.id_bloque.duracion_horas() for a in semana)
    horas_nuevas = horas_semana + bloque.duracion_horas()

    # Con horas extra permitidas no hay tope semanal; sin ellas, el tope es lo pactado.
    if not contrato.permite_horas_extra and horas_nuevas > contrato.horas_semanales_pactadas:
        errores.append(
            f'Superaría las {contrato.horas_semanales_pactadas} h pactadas y el contrato no permite horas extra.'
        )

    if bloque.es_nocturno:
        if contrato.max_noches_semana is not None:
            noches_semana = sum(1 for a in semana if a.id_turno.id_bloque.es_nocturno)
            if noches_semana + 1 > contrato.max_noches_semana:
                errores.append(
                    f'Su contrato permite máximo {contrato.max_noches_semana} noches a la semana.'
                )

        if contrato.max_noches_consecutivas is not None:
            racha = _largo_racha_nocturna(usuario, fecha, excluir_id)
            if racha > contrato.max_noches_consecutivas:
                errores.append(
                    f'Su contrato permite máximo {contrato.max_noches_consecutivas} noche(s) seguida(s).'
                )

    return errores


def evaluar_candidatos(turno):
    """
    Trabajadores activos con el puesto del turno (excepto los ya asignados a él),
    con sus horas de la semana y los motivos que impiden asignarlos.

    Devuelve [(usuario, horas_semana, errores)]: primero los asignables
    (por horas y apellido) y luego los no asignables (por apellido).
    """
    fecha = turno.id_malla.fecha
    ya_asignados = Asignacion.objects.filter(
        id_turno=turno, estado__in=ESTADOS_ACTIVOS,
    ).values('id_usuario')
    usuarios = (
        Usuario.objects
        .filter(
            id_rol_id=Roles.TRABAJADOR,
            estado='activo',
            is_active=True,
            pk__in=UsuarioPuesto.objects.filter(id_puesto=turno.id_puesto_id).values('id_usuario'),
        )
        .exclude(pk__in=ya_asignados)
        .select_related('id_contrato')
    )

    evaluados = [
        (usuario, horas_de_la_semana(usuario, fecha), validar_asignacion(usuario, turno))
        for usuario in usuarios
    ]
    evaluados.sort(key=lambda e: (
        bool(e[2]),
        0 if e[2] else e[1],
        e[0].apellidos,
        e[0].nombres,
    ))
    return evaluados


def candidatos_para_turno(turno):
    """[(horas_semana, usuario)] de los trabajadores asignables, por horas y apellido."""
    return [(horas, usuario) for usuario, horas, errores in evaluar_candidatos(turno) if not errores]