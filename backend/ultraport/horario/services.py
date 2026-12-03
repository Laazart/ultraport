from django.db import IntegrityError, models, transaction
from django.utils import timezone
from django.conf import settings
from rest_framework.exceptions import ValidationError
from auditoria.acciones import Acciones, Entidades
from auditoria.services import registrar
from usuarios.models import Usuario
from .models import Malla, Turno, Asignacion, ESTADOS_ACTIVOS, Area, BloqueTurno, Faena, NotificacionInasistencia
from .reglas import validar_asignacion, candidatos_para_turno
from .plantillas import PLANTILLA_BASE, BLOQUES_PLANTILLA
from usuarios.models import Puesto, Maquinaria

# Cada servicio público recibe `actor` (obligatorio, keyword) y registra la
# acción en auditoría dentro de su propia transacción: si la acción falla, no
# queda registro.


def _validar_no_publicada(malla):
    if malla.estado == Malla.Estados.PUBLICADA:
        raise ValidationError('La malla ya está publicada.')


def _esta_publicada(malla):
    return malla.estado == Malla.Estados.PUBLICADA


def _estado_inicial(malla):
    """En una malla publicada las asignaciones nuevas nacen confirmadas."""
    if _esta_publicada(malla):
        return Asignacion.Estados.CONFIRMADO
    return Asignacion.Estados.BORRADOR


def _cupos_ocupados(turno):
    return turno.asignaciones.filter(estado__in=ESTADOS_ACTIVOS).count()


def _detalle_asignacion(asignacion):
    return {
        'usuario': asignacion.id_usuario_id,
        'turno': asignacion.id_turno_id,
        'malla': asignacion.id_turno.id_malla_id,
    }


SIN_AREA = 'Sin área'
ORDEN_SIN_AREA = 99
CUPOS_MIN, CUPOS_MAX = 1, 999


def _validar_fecha_nueva(fecha):
    if fecha <= timezone.localdate():
        raise ValidationError('La planificación debe ser para una fecha futura.')
    if Malla.objects.filter(fecha=fecha).exists():
        raise ValidationError('Ya existe una malla para esa fecha.')


@transaction.atomic
def iniciar_planificacion(fecha, requerimientos, creado_por, plantilla=False):
    """
    Crea la malla con los puestos indicados. Cada requerimiento trae su bloque
    y, opcionalmente, su área general: se crea una faena por (bloque, área) con
    el nombre del área, como en la plantilla.
    """
    _validar_fecha_nueva(fecha)
    malla = Malla.objects.create(fecha=fecha, creado_por=creado_por)

    faenas = {}
    turnos = []
    vistos = set()
    for req in requerimientos:
        req = dict(req)
        area = req.pop('id_area', None)
        bloque = req['id_bloque']
        clave = (bloque.pk, area.pk if area else None)
        if clave not in faenas:
            faenas[clave] = Faena.objects.create(
                id_malla=malla, id_bloque=bloque, id_area=area,
                nombre=area.nombre_area if area else SIN_AREA,
                orden=area.pk if area else ORDEN_SIN_AREA,
            )
        faena = faenas[clave]
        if (faena.pk, req['id_puesto'].pk) in vistos:
            raise ValidationError(
                f'El puesto {req["id_puesto"].nombre_puesto} está repetido en la faena {faena.nombre}.'
            )
        vistos.add((faena.pk, req['id_puesto'].pk))
        # bulk_create no pasa por Turno.save(): malla y bloque van explícitos.
        turnos.append(Turno(id_malla=malla, id_faena=faena, **req))
    Turno.objects.bulk_create(turnos)

    detalle = {'fecha': fecha, 'turnos': len(turnos), 'plantilla': plantilla}
    if plantilla:
        detalle['origen'] = 'plantilla'
    registrar(creado_por, Acciones.MALLA_INICIAR, Entidades.MALLA, malla.pk, detalle)
    return malla


def malla_origen_para(fecha):
    """Malla más reciente anterior a `fecha` que tenga faenas (la que se copia)."""
    return (
        Malla.objects
        .filter(fecha__lt=fecha, faenas__isnull=False)
        .order_by('-fecha')
        .distinct()
        .first()
    )


@transaction.atomic
def iniciar_malla_del_dia(fecha, *, actor):
    """
    Crea la malla del día copiando las faenas, puestos y cupos (bloque por
    bloque, sin asignaciones) de la malla anterior más reciente. Si no hay,
    usa la plantilla: una faena por área en cada bloque.
    Devuelve (malla, malla_origen | None).
    """
    origen = malla_origen_para(fecha)
    if origen is None:
        return iniciar_planificacion(fecha, requerimientos_desde_plantilla(), actor, plantilla=True), None

    _validar_fecha_nueva(fecha)
    malla = Malla.objects.create(fecha=fecha, creado_por=actor)
    turnos = []
    for faena in origen.faenas.prefetch_related('turnos'):
        nueva = Faena.objects.create(
            id_malla=malla, id_bloque_id=faena.id_bloque_id, nombre=faena.nombre,
            id_area_id=faena.id_area_id, orden=faena.orden,
        )
        turnos.extend(
            Turno(
                id_malla=malla, id_faena=nueva, id_bloque_id=faena.id_bloque_id,
                id_puesto_id=t.id_puesto_id, id_maquinaria_req_id=t.id_maquinaria_req_id,
                id_tipo_licencia_req_id=t.id_tipo_licencia_req_id, cupos=t.cupos,
            )
            for t in faena.turnos.all()
        )
    Turno.objects.bulk_create(turnos)

    registrar(actor, Acciones.MALLA_INICIAR, Entidades.MALLA, malla.pk, {
        'fecha': fecha, 'turnos': len(turnos), 'plantilla': False,
        'origen': 'copia', 'malla_origen': origen.pk, 'fecha_origen': origen.fecha,
    })
    return malla, origen


# --- Faenas y sus puestos (también en mallas publicadas) ---

def _nombre_faena(nombre):
    nombre = ' '.join((nombre or '').split())
    if not nombre:
        raise ValidationError({'nombre': ['El nombre de la faena es obligatorio.']})
    if len(nombre) > 100:
        raise ValidationError({'nombre': ['El nombre de la faena no puede superar 100 caracteres.']})
    return nombre


def _validar_nombre_unico(id_malla, id_bloque, nombre, excluir=None):
    # Se compara en Python: en SQLite LOWER()/iexact solo convierten ASCII y
    # "BUQUE MARÍA" no chocaría con "Buque María". Son pocas faenas por turno.
    nombres = (
        Faena.objects.filter(id_malla_id=id_malla, id_bloque_id=id_bloque)
        .exclude(pk=excluir)
        .values_list('nombre', flat=True)
    )
    if nombre.casefold() in {n.casefold() for n in nombres}:
        raise ValidationError({'nombre': [f'Ya existe la faena "{nombre}" en este turno de la malla.']})


def _validar_cupos(cupos):
    if not isinstance(cupos, int) or not CUPOS_MIN <= cupos <= CUPOS_MAX:
        raise ValidationError({'cupos': [f'Los cupos deben estar entre {CUPOS_MIN} y {CUPOS_MAX}.']})


def _guardar_unico(obj, campo, mensaje):
    """Guarda y traduce una carrera contra la restricción única en un 400."""
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError:
        raise ValidationError({campo: [mensaje]})


def _datos_faena(faena):
    return {
        'malla': faena.id_malla_id, 'bloque': faena.id_bloque_id,
        'nombre': faena.nombre, 'area': faena.id_area_id,
    }


@transaction.atomic
def crear_faena(malla, bloque, nombre, area=None, *, actor):
    nombre = _nombre_faena(nombre)
    _validar_nombre_unico(malla.pk, bloque.pk, nombre)
    ultimo = (
        Faena.objects.filter(id_malla=malla, id_bloque=bloque)
        .aggregate(m=models.Max('orden'))['m']
    )
    faena = Faena(id_malla=malla, id_bloque=bloque, nombre=nombre, id_area=area,
                  orden=(ultimo or 0) + 1)
    _guardar_unico(faena, 'nombre', f'Ya existe la faena "{nombre}" en este turno de la malla.')
    registrar(actor, Acciones.FAENA_CREAR, Entidades.FAENA, faena.pk, _datos_faena(faena))
    return faena


_SIN_CAMBIO = object()


@transaction.atomic
def editar_faena(faena, *, nombre=_SIN_CAMBIO, area=_SIN_CAMBIO, actor):
    """Renombra y/o cambia el área general (None = sin área)."""
    antes = _datos_faena(faena)
    if nombre is not _SIN_CAMBIO:
        faena.nombre = _nombre_faena(nombre)
        _validar_nombre_unico(faena.id_malla_id, faena.id_bloque_id, faena.nombre, excluir=faena.pk)
    if area is not _SIN_CAMBIO:
        faena.id_area = area
    _guardar_unico(faena, 'nombre', f'Ya existe la faena "{faena.nombre}" en este turno de la malla.')
    despues = _datos_faena(faena)
    if despues != antes:
        registrar(actor, Acciones.FAENA_RENOMBRAR, Entidades.FAENA, faena.pk, {
            'malla': faena.id_malla_id, 'bloque': faena.id_bloque_id,
            'de': {'nombre': antes['nombre'], 'area': antes['area']},
            'a': {'nombre': despues['nombre'], 'area': despues['area']},
        })
    return faena


@transaction.atomic
def mover_faena(faena, sentido, *, actor):
    """Sube (-1) o baja (+1) la faena entre las de su bloque. Devuelve el bloque ordenado."""
    if sentido not in (-1, 1):
        raise ValidationError({'sentido': ['Debe ser -1 (subir) o 1 (bajar).']})
    hermanas = list(
        Faena.objects.select_for_update()
        .filter(id_malla_id=faena.id_malla_id, id_bloque_id=faena.id_bloque_id)
        .order_by('orden', 'id_faena')
    )
    i = next(n for n, f in enumerate(hermanas) if f.pk == faena.pk)
    j = i + sentido
    if not 0 <= j < len(hermanas):
        raise ValidationError('La faena ya está al ' + ('inicio.' if sentido < 0 else 'final.'))
    hermanas[i], hermanas[j] = hermanas[j], hermanas[i]
    # Se renumera todo el bloque para que el orden quede sin empates.
    for orden, f in enumerate(hermanas, start=1):
        f.orden = orden
    Faena.objects.bulk_update(hermanas, ['orden'])
    registrar(actor, Acciones.FAENA_REORDENAR, Entidades.FAENA, faena.pk, {
        'malla': faena.id_malla_id, 'bloque': faena.id_bloque_id,
        'nombre': faena.nombre, 'posicion': j + 1,
    })
    return hermanas


def _bloquear_si_tiene_asignaciones(asignaciones, que, eliminar):
    """No se elimina nada con asignaciones: activas (hay que quitarlas) ni historial."""
    activas = asignaciones.filter(estado__in=ESTADOS_ACTIVOS).count()
    if activas:
        raise ValidationError(
            f'{que} tiene {activas} asignación(es) activa(s). Quítalas antes de {eliminar}.'
        )
    historial = asignaciones.count()
    if historial:
        raise ValidationError(
            f'{que} tiene {historial} asignación(es) en el historial de reemplazos; '
            'no se puede eliminar para conservar el historial.'
        )


@transaction.atomic
def eliminar_faena(faena, *, actor):
    faena = Faena.objects.select_for_update().get(pk=faena.pk)
    _bloquear_si_tiene_asignaciones(
        Asignacion.objects.filter(id_turno__id_faena=faena), f'La faena "{faena.nombre}"', 'eliminarla',
    )
    puestos = [
        {'puesto': t.id_puesto_id, 'cupos': t.cupos}
        for t in faena.turnos.order_by('id_puesto_id')
    ]
    detalle = {**_datos_faena(faena), 'puestos': puestos}
    id_faena = faena.pk
    faena.turnos.all().delete()
    faena.delete()
    registrar(actor, Acciones.FAENA_ELIMINAR, Entidades.FAENA, id_faena, detalle)


def _datos_turno(turno):
    return {
        'malla': turno.id_malla_id, 'bloque': turno.id_bloque_id, 'faena': turno.id_faena_id,
        'puesto': turno.id_puesto_id, 'cupos': turno.cupos,
    }


@transaction.atomic
def agregar_puesto(faena, puesto, cupos, maquinaria=None, licencia=None, *, actor):
    _validar_cupos(cupos)
    mensaje = f'El puesto {puesto.nombre_puesto} ya está en la faena "{faena.nombre}".'
    if faena.turnos.filter(id_puesto=puesto).exists():
        raise ValidationError({'id_puesto': [mensaje]})
    turno = Turno(
        id_faena=faena, id_puesto=puesto, cupos=cupos,
        id_maquinaria_req=maquinaria, id_tipo_licencia_req=licencia,
    )
    _guardar_unico(turno, 'id_puesto', mensaje)
    registrar(actor, Acciones.TURNO_AGREGAR, Entidades.TURNO, turno.pk, _datos_turno(turno))
    return turno


@transaction.atomic
def cambiar_cupos(turno, cupos, *, actor):
    _validar_cupos(cupos)
    anterior = turno.cupos
    if cupos == anterior:
        return turno
    turno.cupos = cupos
    turno.save(update_fields=['cupos', 'fecha_actualizacion'])
    registrar(actor, Acciones.TURNO_CUPOS, Entidades.TURNO, turno.pk, {
        **_datos_turno(turno), 'de': anterior, 'a': cupos,
    })
    return turno


@transaction.atomic
def quitar_puesto(turno, *, actor):
    turno = Turno.objects.select_for_update().get(pk=turno.pk)
    _bloquear_si_tiene_asignaciones(
        turno.asignaciones.all(), f'El puesto {turno.id_puesto.nombre_puesto}', 'quitarlo',
    )
    detalle = _datos_turno(turno)
    id_turno = turno.pk
    turno.delete()
    registrar(actor, Acciones.TURNO_QUITAR, Entidades.TURNO, id_turno, detalle)


def _crear_asignacion(turno, usuario, automatica=False):
    """Valida y crea la asignación, sin auditar (lo hace el servicio que la usa)."""
    # Los cupos son solo referencia: la asignación nunca se bloquea por cupo.
    Usuario.objects.select_for_update().get(pk=usuario.pk)

    errores = validar_asignacion(usuario, turno)
    if errores:
        raise ValidationError(errores)

    return Asignacion.objects.create(
        id_turno=turno,
        id_usuario=usuario,
        estado=_estado_inicial(turno.id_malla),
        asignado_automaticamente=automatica,
    )


@transaction.atomic
def asignar_usuario(turno, usuario, *, actor):
    asignacion = _crear_asignacion(turno, usuario)
    registrar(actor, Acciones.ASIGNACION_ASIGNAR, Entidades.ASIGNACION, asignacion.pk,
              _detalle_asignacion(asignacion))
    return asignacion


def _marcar_reemplazada(asignacion):
    asignacion.estado = Asignacion.Estados.REEMPLAZADO
    asignacion.save(update_fields=['estado', 'fecha_actualizacion'])


@transaction.atomic
def quitar_asignacion(asignacion, *, actor):
    """En borrador se elimina; en una malla publicada queda como historial (reemplazado)."""
    id_asignacion = asignacion.pk
    detalle = _detalle_asignacion(asignacion)
    if _esta_publicada(asignacion.id_turno.id_malla):
        _marcar_reemplazada(asignacion)
        detalle['modo'] = 'reemplazada'
    else:
        asignacion.delete()
        detalle['modo'] = 'eliminada'
    registrar(actor, Acciones.ASIGNACION_QUITAR, Entidades.ASIGNACION, id_asignacion, detalle)


@transaction.atomic
def mover_asignacion(asignacion, turno_destino, *, actor):
    origen = asignacion.id_turno
    if turno_destino.id_malla_id != origen.id_malla_id:
        raise ValidationError('Solo se puede mover a un turno de la misma malla.')
    if turno_destino.pk == origen.pk:
        raise ValidationError('El trabajador ya está en ese turno.')

    usuario = asignacion.id_usuario
    Usuario.objects.select_for_update().get(pk=usuario.pk)

    # El turno de origen no cuenta para traslape, descanso, horas ni noches.
    errores = validar_asignacion(usuario, turno_destino, excluir_id=asignacion.pk)
    if errores:
        raise ValidationError(errores)

    if _esta_publicada(origen.id_malla):
        _marcar_reemplazada(asignacion)
        resultado = Asignacion.objects.create(
            id_turno=turno_destino,
            id_usuario=usuario,
            estado=Asignacion.Estados.CONFIRMADO,
        )
    else:
        asignacion.id_turno = turno_destino
        asignacion.save(update_fields=['id_turno', 'fecha_actualizacion'])
        resultado = asignacion

    registrar(actor, Acciones.ASIGNACION_MOVER, Entidades.ASIGNACION, resultado.pk, {
        'usuario': usuario.pk, 'malla': origen.id_malla_id,
        'turno_origen': origen.pk, 'turno_destino': turno_destino.pk,
        'asignacion_anterior': asignacion.pk if resultado.pk != asignacion.pk else None,
    })
    return resultado


@transaction.atomic
def reemplazar_asignacion(asignacion, nuevo_usuario, *, actor):
    turno = asignacion.id_turno

    if nuevo_usuario.pk == asignacion.id_usuario_id:
        raise ValidationError('El trabajador ya está asignado a este turno.')

    _marcar_reemplazada(asignacion)
    nueva = _crear_asignacion(turno, nuevo_usuario)
    registrar(actor, Acciones.ASIGNACION_REEMPLAZAR, Entidades.ASIGNACION, nueva.pk, {
        'turno': turno.pk, 'malla': turno.id_malla_id,
        'usuario_anterior': asignacion.id_usuario_id, 'usuario_nuevo': nuevo_usuario.pk,
        'asignacion_anterior': asignacion.pk,
    })
    return nueva


@transaction.atomic
def autocompletar_malla(malla, *, actor):
    """
    Reparte por rondas: en cada pasada asigna a lo más un trabajador por turno,
    así el pool de cada puesto se distribuye entre los tres bloques. Los cupos
    son el objetivo. Nunca asigna dos turnos el mismo día a un trabajador; si el
    pool no alcanza, deja cupos pendientes (doblar turno solo es manual).
    """
    turnos = list(
        malla.turnos
        .select_related('id_bloque', 'id_puesto', 'id_maquinaria_req', 'id_tipo_licencia_req', 'id_malla')
        .order_by('id_bloque__orden_secuencia', 'id_faena__orden', 'id_faena_id', 'id_puesto_id', 'id_turno')
    )
    pendientes = {t.pk: t.cupos - _cupos_ocupados(t) for t in turnos}
    ocupados_hoy = set(
        Asignacion.objects
        .filter(id_turno__id_malla=malla, estado__in=ESTADOS_ACTIVOS)
        .values_list('id_usuario_id', flat=True)
    )

    creadas = []
    hubo_avance = True
    while hubo_avance:
        hubo_avance = False
        for turno in turnos:
            if pendientes[turno.pk] <= 0:
                continue
            elegido = next(
                (u for _horas, u in candidatos_para_turno(turno) if u.pk not in ocupados_hoy),
                None,
            )
            if elegido is None:
                pendientes[turno.pk] = 0
                continue
            creadas.append(_crear_asignacion(turno, elegido, automatica=True))
            ocupados_hoy.add(elegido.pk)
            pendientes[turno.pk] -= 1
            hubo_avance = True

    # Un solo registro con el resumen, no uno por asignación.
    registrar(actor, Acciones.MALLA_AUTOCOMPLETAR, Entidades.MALLA, malla.pk, {
        'fecha': malla.fecha, 'asignados': len(creadas),
    })
    return creadas


@transaction.atomic
def publicar_malla(malla, exigir_cupos=None, *, actor):
    _validar_no_publicada(malla)
    if exigir_cupos is None:
        exigir_cupos = settings.HORARIO_EXIGIR_CUPOS_COMPLETOS
    if exigir_cupos:
        incompletos = [t for t in malla.turnos.all() if _cupos_ocupados(t) < t.cupos]
        if incompletos:
            raise ValidationError(
                f'Hay {len(incompletos)} turno(s) con cupos sin cubrir. Complete la malla antes de publicar.'
            )
    confirmadas = Asignacion.objects.filter(
        id_turno__id_malla=malla,
        estado=Asignacion.Estados.BORRADOR,
    ).update(estado=Asignacion.Estados.CONFIRMADO)

    malla.estado = Malla.Estados.PUBLICADA
    malla.save(update_fields=['estado', 'fecha_actualizacion'])
    registrar(actor, Acciones.MALLA_PUBLICAR, Entidades.MALLA, malla.pk, {
        'fecha': malla.fecha, 'asignaciones_confirmadas': confirmadas,
    })
    return malla


# --- Inasistencias ---

@transaction.atomic
def crear_inasistencia(datos, *, actor):
    """Aviso de inasistencia del propio trabajador (el usuario sale de la sesión, no del body)."""
    datos = dict(datos)
    bloques = datos.pop('bloques', [])
    notificacion = NotificacionInasistencia.objects.create(id_usuario=actor, **datos)
    notificacion.bloques.set(bloques)
    # Sin motivo ni adjunto: pueden contener datos de salud.
    registrar(actor, Acciones.INASISTENCIA_CREAR, Entidades.INASISTENCIA, notificacion.pk, {
        'trabajador': actor.pk,
        'fecha_inicio': notificacion.fecha_inicio,
        'fecha_fin': notificacion.fecha_fin,
        # orden_secuencia de los turnos; [] = todo el día.
        'turnos': sorted(b.orden_secuencia for b in bloques),
    })
    return notificacion


def conflictos_de_aviso(notificacion):
    """
    Asignaciones activas del trabajador en los turnos que cubre el aviso
    (mallas publicadas o en borrador), para que el encargado lo reemplace.
    El turno pertenece al día de su malla, igual que en el validador.
    """
    qs = (
        Asignacion.objects
        .filter(
            id_usuario=notificacion.id_usuario_id,
            estado__in=ESTADOS_ACTIVOS,
            id_turno__id_malla__fecha__gte=notificacion.fecha_inicio,
            id_turno__id_malla__fecha__lte=notificacion.fecha_hasta,
        )
        .select_related(
            'id_turno__id_malla', 'id_turno__id_bloque', 'id_turno__id_faena__id_area', 'id_turno__id_puesto',
        )
        .order_by('id_turno__id_malla__fecha', 'id_turno__id_bloque__orden_secuencia', 'id_asignacion')
    )
    bloques = list(notificacion.bloques.all())
    if bloques:
        qs = qs.filter(id_turno__id_bloque__in=bloques)
    return list(qs)


@transaction.atomic
def cambiar_estado_inasistencia(notificacion, estado, *, actor):
    anterior = notificacion.estado
    notificacion.estado = estado
    notificacion.save(update_fields=['estado'])
    registrar(actor, Acciones.INASISTENCIA_ESTADO, Entidades.INASISTENCIA, notificacion.pk, {
        'trabajador': notificacion.id_usuario_id, 'de': anterior, 'a': estado,
    })
    return notificacion


def requerimientos_desde_plantilla(plantilla=PLANTILLA_BASE, bloques=BLOQUES_PLANTILLA):
    requerimientos = []
    areas = {a.nombre_area: a for a in Area.objects.all()}
    puestos = {p.nombre_puesto: p for p in Puesto.objects.all()}
    maquinas = {m.nombre_maquinaria: m for m in Maquinaria.objects.all()}
    for id_bloque in bloques:
        bloque = BloqueTurno.objects.get(pk=id_bloque)
        for area, puesto, cupos, maquina in plantilla:
            requerimientos.append({
                'id_bloque': bloque,
                'id_area': areas[area],
                'id_puesto': puestos[puesto],
                'id_maquinaria_req': maquinas[maquina] if maquina else None,
                'cupos': cupos,
            })
    return requerimientos
