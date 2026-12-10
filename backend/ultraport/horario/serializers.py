from rest_framework import serializers
from .models import Area, NotificacionInasistencia, BloqueTurno, Faena, Malla, Turno, Asignacion, ESTADOS_ACTIVOS
from usuarios.models import Maquinaria, Puesto, TipoLicencia
from .reglas import coberturas_por_estado, cubre

from usuarios.models import Usuario

EXTENSIONES_ADJUNTO = ('.jpg', '.jpeg', '.png', '.pdf')
TAMANO_MAX_ADJUNTO = 5 * 1024 * 1024
MENSAJE_ADJUNTO_OBLIGATORIO = 'Debes adjuntar un respaldo (JPG, PNG o PDF).'


def horario_de(bloque):
    """'08:00 – 15:30' (+1 día si cruza medianoche)."""
    texto = f'{bloque.hora_inicio:%H:%M} – {bloque.hora_termino:%H:%M}'
    return f'{texto} (+1 día)' if bloque.es_nocturno else texto


def nombre_turno(bloque):
    return f'{bloque.orden_secuencia}° turno'


def texto_turnos_aviso(aviso):
    """'1°, 3°' o 'Todo el día' (aviso sin turnos)."""
    ordenes = sorted(b.orden_secuencia for b in aviso.bloques.all())
    return ', '.join(f'{o}°' for o in ordenes) if ordenes else 'Todo el día'


class NotificacionInasistenciaSerializer(serializers.ModelSerializer):
    usuario = serializers.SerializerMethodField()
    # Escritura: id_bloque de los turnos que falta. Vacío = todo el día.
    bloques = serializers.PrimaryKeyRelatedField(
        many=True, queryset=BloqueTurno.objects.all(), required=False,
    )
    turnos = serializers.SerializerMethodField()
    todo_el_dia = serializers.SerializerMethodField()

    class Meta:
        model = NotificacionInasistencia
        fields = [
            'id_notificacion', 'id_usuario', 'usuario', 'bloques', 'turnos', 'todo_el_dia', 'motivo',
            'fecha_inicio', 'fecha_fin', 'url_adjunto', 'estado', 'fecha_registro',
        ]
        read_only_fields = ['id_notificacion', 'id_usuario', 'estado', 'fecha_registro']
        # RF-08: el respaldo es obligatorio al crear. El modelo sigue admitiendo
        # null para no invalidar avisos antiguos.
        extra_kwargs = {
            'url_adjunto': {
                'required': True,
                'allow_null': False,
                'error_messages': {
                    'required': MENSAJE_ADJUNTO_OBLIGATORIO,
                    'null': MENSAJE_ADJUNTO_OBLIGATORIO,
                    'empty': MENSAJE_ADJUNTO_OBLIGATORIO,
                },
            },
        }

    def get_usuario(self, obj):
        u = obj.id_usuario
        return {
            'rut': u.rut, 'nombres': u.nombres, 'apellidos': u.apellidos,
            'correo': u.correo, 'telefono': u.telefono,
        }

    def get_turnos(self, obj):
        bloques = sorted(obj.bloques.all(), key=lambda b: b.orden_secuencia)
        return [
            {
                'id_bloque': b.pk,
                'orden_secuencia': b.orden_secuencia,
                'nombre': nombre_turno(b),
                'horario': horario_de(b),
            }
            for b in bloques
        ]

    def get_todo_el_dia(self, obj):
        return obj.todo_el_dia

    def validate_motivo(self, value):
        if not value.strip():
            raise serializers.ValidationError('El motivo es obligatorio.')
        return value.strip()

    def validate_url_adjunto(self, archivo):
        if not archivo.name.lower().endswith(EXTENSIONES_ADJUNTO):
            raise serializers.ValidationError('Solo se permiten archivos JPG, PNG o PDF.')
        if archivo.size > TAMANO_MAX_ADJUNTO:
            raise serializers.ValidationError('El archivo no puede superar los 5 MB.')
        return archivo

    def validate(self, attrs):
        fecha_inicio = attrs.get('fecha_inicio')
        fecha_fin = attrs.get('fecha_fin')
        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            raise serializers.ValidationError(
                {'fecha_fin': 'La fecha de término no puede ser anterior a la de inicio.'}
            )
        return attrs


class CambiarEstadoSerializer(serializers.Serializer):
    estado = serializers.ChoiceField(choices=NotificacionInasistencia.ESTADOS)

class BloqueTurnoSerializer(serializers.ModelSerializer):
    class Meta:
        model = BloqueTurno
        fields = ['id_bloque', 'nombre_bloque', 'hora_inicio', 'hora_termino', 'orden_secuencia']


class AsignacionSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.SerializerMethodField()
    rut = serializers.SerializerMethodField()
    correo = serializers.SerializerMethodField()
    telefono = serializers.SerializerMethodField()
    contrato = serializers.SerializerMethodField()
    maquina = serializers.SerializerMethodField()
    especialidad = serializers.SerializerMethodField()
    # El trabajador tiene un aviso de inasistencia aprobado para este turno.
    aviso_aprobado = serializers.SerializerMethodField()
    # Tiene un aviso pendiente para este turno (y ninguno aprobado: prevalece aprobado).
    aviso_pendiente = serializers.SerializerMethodField()

    class Meta:
        model = Asignacion
        fields = [
            'id_asignacion', 'id_turno', 'id_usuario', 'usuario_nombre',
            'rut', 'correo', 'telefono', 'contrato',
            'maquina', 'especialidad',
            'estado', 'asignado_automaticamente', 'aviso_aprobado', 'aviso_pendiente',
        ]
        read_only_fields = ['estado', 'asignado_automaticamente']

    def get_aviso_aprobado(self, obj):
        return obj.id_usuario_id in self.context.get('con_aviso_aprobado', ())

    def get_aviso_pendiente(self, obj):
        return (
            obj.id_usuario_id in self.context.get('con_aviso_pendiente', ())
            and not self.get_aviso_aprobado(obj)
        )

    def get_usuario_nombre(self, obj):
        u = obj.id_usuario
        return f'{u.nombres} {u.apellidos}'

    def get_rut(self, obj):
        return obj.id_usuario.rut

    def get_correo(self, obj):
        return obj.id_usuario.correo

    def get_telefono(self, obj):
        return obj.id_usuario.telefono or None

    def get_contrato(self, obj):
        c = obj.id_usuario.id_contrato
        return c.get_tipo_display() if c else None

    def get_maquina(self, obj):
        maquinas = obj.id_usuario.maquinarias.select_related('id_maquinaria')
        nombres = [um.id_maquinaria.nombre_maquinaria for um in maquinas]
        return ', '.join(nombres) or None

    def get_especialidad(self, obj):
        licencias = obj.id_usuario.licencias.all()
        especialidades = [l.especialidades for l in licencias if l.especialidades]
        return ', '.join(especialidades) or None

CLAVE_AVISOS_POR_MALLA = '_avisos_por_malla'


def coberturas_de_malla(malla):
    """{estado: cobertura} de avisos aprobados y pendientes del día: una consulta por malla."""
    return coberturas_por_estado(
        malla.fecha, [NotificacionInasistencia.APROBADO, NotificacionInasistencia.PENDIENTE],
    )


class TurnoSerializer(serializers.ModelSerializer):
    bloque = BloqueTurnoSerializer(source='id_bloque', read_only=True)
    puesto = serializers.CharField(source='id_puesto.nombre_puesto', read_only=True)
    faena = serializers.CharField(source='id_faena.nombre', read_only=True)
    # Área general, tomada de la faena (se mantiene por compatibilidad).
    id_area = serializers.IntegerField(source='id_faena.id_area_id', read_only=True, allow_null=True)
    area = serializers.CharField(source='id_faena.id_area.nombre_area', read_only=True, allow_null=True)
    asignaciones = serializers.SerializerMethodField()

    class Meta:
        model = Turno
        fields = [
            'id_turno', 'id_bloque', 'id_faena', 'faena', 'id_area', 'area', 'id_puesto', 'puesto',
            'id_maquinaria_req', 'id_tipo_licencia_req', 'cupos',
            'bloque', 'asignaciones',
        ]

    def _coberturas(self, obj):
        """Avisos aprobados y pendientes del día de la malla (MallaSerializer los
        precalcula; si el turno se serializa solo, se calculan aquí una vez por malla)."""
        cache = self.context.setdefault(CLAVE_AVISOS_POR_MALLA, {})
        if obj.id_malla_id not in cache:
            cache[obj.id_malla_id] = coberturas_de_malla(obj.id_malla)
        return cache[obj.id_malla_id]

    def get_asignaciones(self, obj):
        activas = obj.asignaciones.filter(estado__in=ESTADOS_ACTIVOS)
        coberturas = self._coberturas(obj)

        def con(estado):
            return {a.id_usuario_id for a in activas if cubre(coberturas[estado], a.id_usuario_id, obj.id_bloque_id)}

        contexto = {
            'con_aviso_aprobado': con(NotificacionInasistencia.APROBADO),
            'con_aviso_pendiente': con(NotificacionInasistencia.PENDIENTE),
        }
        return AsignacionSerializer(activas, many=True, context=contexto).data
class RequerimientoTurnoSerializer(serializers.ModelSerializer):
    # Área general opcional: se crea una faena por (bloque, área).
    id_area = serializers.PrimaryKeyRelatedField(
        queryset=Area.objects.all(), required=False, allow_null=True,
    )

    class Meta:
        model = Turno
        fields = ['id_area', 'id_bloque', 'id_puesto', 'id_maquinaria_req', 'id_tipo_licencia_req', 'cupos']


class AreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Area
        fields = ['id_area', 'nombre_area']


class FaenaSerializer(serializers.ModelSerializer):
    area = serializers.CharField(source='id_area.nombre_area', read_only=True, allow_null=True)

    class Meta:
        model = Faena
        fields = ['id_faena', 'id_malla', 'id_bloque', 'nombre', 'id_area', 'area', 'orden']
        read_only_fields = fields


# Entradas de la edición de faenas y puestos. El nombre y los cupos los valida
# el servicio (mensajes en español y reglas de unicidad).

class CrearFaenaSerializer(serializers.Serializer):
    id_malla = serializers.PrimaryKeyRelatedField(queryset=Malla.objects.all())
    id_bloque = serializers.PrimaryKeyRelatedField(queryset=BloqueTurno.objects.all())
    nombre = serializers.CharField(allow_blank=True, max_length=200)
    id_area = serializers.PrimaryKeyRelatedField(
        queryset=Area.objects.all(), required=False, allow_null=True,
    )


class EditarFaenaSerializer(serializers.Serializer):
    nombre = serializers.CharField(allow_blank=True, max_length=200, required=False)
    id_area = serializers.PrimaryKeyRelatedField(
        queryset=Area.objects.all(), required=False, allow_null=True,
    )


class MoverFaenaSerializer(serializers.Serializer):
    sentido = serializers.IntegerField()


class AgregarPuestoSerializer(serializers.Serializer):
    id_faena = serializers.PrimaryKeyRelatedField(queryset=Faena.objects.all())
    id_puesto = serializers.PrimaryKeyRelatedField(queryset=Puesto.objects.all())
    cupos = serializers.IntegerField()
    id_maquinaria_req = serializers.PrimaryKeyRelatedField(
        queryset=Maquinaria.objects.all(), required=False, allow_null=True,
    )
    id_tipo_licencia_req = serializers.PrimaryKeyRelatedField(
        queryset=TipoLicencia.objects.all(), required=False, allow_null=True,
    )


class CambiarCuposSerializer(serializers.Serializer):
    cupos = serializers.IntegerField()


class MallaSerializer(serializers.ModelSerializer):
    turnos = TurnoSerializer(many=True, read_only=True)
    # Todas las faenas de la malla, también las que aún no tienen puestos.
    faenas = FaenaSerializer(many=True, read_only=True)

    def to_representation(self, instance):
        # Avisos aprobados y pendientes del día, una vez por malla, para marcar
        # a los asignados sin consultas extra por asignación.
        cache = self.context.setdefault(CLAVE_AVISOS_POR_MALLA, {})
        if instance.pk not in cache:
            cache[instance.pk] = coberturas_de_malla(instance)
        return super().to_representation(instance)

    class Meta:
        model = Malla
        fields = ['id_malla', 'fecha', 'estado', 'faenas', 'turnos']


class MallaCalendarioSerializer(serializers.ModelSerializer):
    """Solo lo que pinta el calendario de gestión: fecha y estado, sin turnos."""

    class Meta:
        model = Malla
        fields = ['id_malla', 'fecha', 'estado']


class IniciarPlanificacionSerializer(serializers.Serializer):
    fecha = serializers.DateField(required=False, help_text='Por defecto, mañana.')
    requerimientos = RequerimientoTurnoSerializer(many=True, allow_empty=False)


class ReemplazarAsignacionSerializer(serializers.Serializer):
    id_usuario = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all())


class MoverAsignacionSerializer(serializers.Serializer):
    id_turno = serializers.PrimaryKeyRelatedField(
        queryset=Turno.objects.select_related('id_malla', 'id_bloque', 'id_puesto')
    )