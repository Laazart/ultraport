from rest_framework import serializers

from .acciones import ACCIONES, ENTIDADES
from .models import RegistroAuditoria

_ACCIONES = {valor for valor, _ in ACCIONES}
_ENTIDADES = {valor for valor, _ in ENTIDADES}


class RegistroAuditoriaSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    accion_etiqueta = serializers.CharField(source='get_accion_display', read_only=True)
    entidad_etiqueta = serializers.CharField(source='get_entidad_display', read_only=True)

    class Meta:
        model = RegistroAuditoria
        fields = [
            'id_registro', 'fecha', 'actor', 'accion', 'accion_etiqueta',
            'entidad', 'entidad_etiqueta', 'id_entidad', 'detalle',
        ]

    def get_actor(self, obj):
        actor = obj.actor
        if actor is None:
            return None
        return {
            'id': actor.pk,
            'nombre': f'{actor.nombres} {actor.apellidos}',
            'rol': actor.id_rol.nombre_rol if actor.id_rol_id else None,
        }


class FiltroAuditoriaSerializer(serializers.Serializer):
    desde = serializers.DateField(required=False, help_text='Fecha inicial (inclusive, hora local).')
    hasta = serializers.DateField(required=False, help_text='Fecha final (inclusive, hora local).')
    actor = serializers.IntegerField(required=False, min_value=1, help_text='Id del usuario que hizo la acción.')
    accion = serializers.CharField(
        required=False,
        help_text='Acción exacta (p. ej. asignacion.mover) o prefijo de entidad (p. ej. asignacion).',
    )
    entidad = serializers.ChoiceField(choices=ENTIDADES, required=False)
    id_entidad = serializers.IntegerField(required=False, min_value=1)

    def validate_accion(self, value):
        if value not in _ACCIONES and value not in _ENTIDADES:
            raise serializers.ValidationError('Acción desconocida.')
        return value

    def validate(self, attrs):
        desde, hasta = attrs.get('desde'), attrs.get('hasta')
        if desde and hasta and desde > hasta:
            raise serializers.ValidationError({'hasta': 'La fecha final no puede ser anterior a la inicial.'})
        return attrs

    def filtrar(self, queryset):
        datos = self.validated_data
        if 'desde' in datos:
            queryset = queryset.filter(fecha__date__gte=datos['desde'])
        if 'hasta' in datos:
            queryset = queryset.filter(fecha__date__lte=datos['hasta'])
        if 'actor' in datos:
            queryset = queryset.filter(actor_id=datos['actor'])
        if 'accion' in datos:
            accion = datos['accion']
            if accion in _ACCIONES:
                queryset = queryset.filter(accion=accion)
            else:
                queryset = queryset.filter(accion__startswith=f'{accion}.')
        if 'entidad' in datos:
            queryset = queryset.filter(entidad=datos['entidad'])
        if 'id_entidad' in datos:
            queryset = queryset.filter(id_entidad=datos['id_entidad'])
        return queryset
