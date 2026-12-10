from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.permissions import Permisos, TienePermiso
from .consultas_horario import horario_del_dia, horario_rango, horario_semana
from .serializers_horario import (
    FiltroFechaSerializer, FiltroSemanaSerializer, HorarioDiaSerializer, HorarioRangoSerializer,
    RangoLimitadoSerializer,
)


class HorarioDiaView(APIView):
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.VER_HORARIO

    def get(self, request):
        filtro = FiltroFechaSerializer(data=request.query_params)
        filtro.is_valid(raise_exception=True)
        fecha = filtro.validated_data.get('fecha') or timezone.localdate()
        return Response(HorarioDiaSerializer(horario_del_dia(fecha, request.user)).data)


class HorarioSemanaView(APIView):
    """RF-14: semana (lunes a domingo) que contiene ?desde=; por defecto, la actual.
    Atajo de /horario/rango/ con la misma respuesta."""
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.VER_HORARIO

    def get(self, request):
        filtro = FiltroSemanaSerializer(data=request.query_params)
        filtro.is_valid(raise_exception=True)
        desde = filtro.validated_data.get('desde') or timezone.localdate()
        return Response(HorarioRangoSerializer(horario_semana(desde, request.user)).data)


class HorarioRangoView(APIView):
    """RF-14: días de ?desde= a ?hasta= (obligatorios, ambos inclusive, máx. 62),
    para las vistas de semana, mes y rango personalizado."""
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.VER_HORARIO

    def get(self, request):
        filtro = RangoLimitadoSerializer(data=request.query_params)
        filtro.is_valid(raise_exception=True)
        datos = horario_rango(filtro.validated_data['desde'], filtro.validated_data['hasta'], request.user)
        return Response(HorarioRangoSerializer(datos).data)
