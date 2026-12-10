"""Catálogo de acciones auditadas (valor guardado en BD -> etiqueta legible)."""


class Acciones:
    USUARIO_CREAR = 'usuario.crear'
    USUARIO_EDITAR = 'usuario.editar'
    USUARIO_DESACTIVAR = 'usuario.desactivar'
    USUARIO_REACTIVAR = 'usuario.reactivar'
    USUARIO_CONTRATO = 'usuario.contrato'
    USUARIO_COMPETENCIAS = 'usuario.competencias'
    USUARIO_PASSWORD = 'usuario.password'

    MALLA_INICIAR = 'malla.iniciar'
    MALLA_AUTOCOMPLETAR = 'malla.autocompletar'
    MALLA_PUBLICAR = 'malla.publicar'
    MALLA_COPIAR_FAENAS = 'malla.copiar_faenas'

    FAENA_CREAR = 'faena.crear'
    FAENA_RENOMBRAR = 'faena.renombrar'
    FAENA_REORDENAR = 'faena.reordenar'
    FAENA_ELIMINAR = 'faena.eliminar'

    TURNO_AGREGAR = 'turno.agregar'
    TURNO_CUPOS = 'turno.cupos'
    TURNO_QUITAR = 'turno.quitar'

    ASIGNACION_ASIGNAR = 'asignacion.asignar'
    ASIGNACION_QUITAR = 'asignacion.quitar'
    ASIGNACION_MOVER = 'asignacion.mover'
    ASIGNACION_REEMPLAZAR = 'asignacion.reemplazar'

    INASISTENCIA_CREAR = 'inasistencia.crear'
    INASISTENCIA_ESTADO = 'inasistencia.estado'


ACCIONES = [
    (Acciones.USUARIO_CREAR, 'Crear usuario'),
    (Acciones.USUARIO_EDITAR, 'Editar usuario'),
    (Acciones.USUARIO_DESACTIVAR, 'Desactivar usuario'),
    (Acciones.USUARIO_REACTIVAR, 'Reactivar usuario'),
    (Acciones.USUARIO_CONTRATO, 'Cambiar contrato'),
    (Acciones.USUARIO_COMPETENCIAS, 'Editar competencias'),
    (Acciones.USUARIO_PASSWORD, 'Cambiar contraseña'),
    (Acciones.MALLA_INICIAR, 'Iniciar malla'),
    (Acciones.MALLA_AUTOCOMPLETAR, 'Autocompletar malla'),
    (Acciones.MALLA_PUBLICAR, 'Publicar malla'),
    (Acciones.MALLA_COPIAR_FAENAS, 'Copiar faenas de otro día'),
    (Acciones.FAENA_CREAR, 'Crear faena'),
    (Acciones.FAENA_RENOMBRAR, 'Editar faena'),
    (Acciones.FAENA_REORDENAR, 'Reordenar faena'),
    (Acciones.FAENA_ELIMINAR, 'Eliminar faena'),
    (Acciones.TURNO_AGREGAR, 'Agregar puesto a faena'),
    (Acciones.TURNO_CUPOS, 'Cambiar cupos'),
    (Acciones.TURNO_QUITAR, 'Quitar puesto de faena'),
    (Acciones.ASIGNACION_ASIGNAR, 'Asignar trabajador'),
    (Acciones.ASIGNACION_QUITAR, 'Quitar asignación'),
    (Acciones.ASIGNACION_MOVER, 'Mover asignación'),
    (Acciones.ASIGNACION_REEMPLAZAR, 'Reemplazar trabajador'),
    (Acciones.INASISTENCIA_CREAR, 'Enviar aviso de inasistencia'),
    (Acciones.INASISTENCIA_ESTADO, 'Cambiar estado de inasistencia'),
]


class Entidades:
    USUARIO = 'usuario'
    MALLA = 'malla'
    FAENA = 'faena'
    TURNO = 'turno'
    ASIGNACION = 'asignacion'
    INASISTENCIA = 'inasistencia'


ENTIDADES = [
    (Entidades.USUARIO, 'Usuario'),
    (Entidades.MALLA, 'Malla'),
    (Entidades.FAENA, 'Faena'),
    (Entidades.TURNO, 'Puesto de faena'),
    (Entidades.ASIGNACION, 'Asignación'),
    (Entidades.INASISTENCIA, 'Inasistencia'),
]
