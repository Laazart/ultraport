from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ultraport.paginacion import PaginacionConTotales
from usuarios.permissions import Permisos, TienePermiso

from .acciones import ACCIONES, ENTIDADES
from .models import RegistroAuditoria
from .serializers import FiltroAuditoriaSerializer, RegistroAuditoriaSerializer


class PaginacionAuditoria(PaginacionConTotales):
    page_size = 50


class RegistroAuditoriaListView(generics.ListAPIView):
    """
    Registro de auditoría (solo lectura), del más reciente al más antiguo.
    Filtros: ?desde=&hasta= (fechas, inclusive), ?actor=, ?accion= (exacta o
    prefijo de entidad), ?entidad=, ?id_entidad=.
    """
    serializer_class = RegistroAuditoriaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.VER_AUDITORIA
    pagination_class = PaginacionAuditoria

    def get_queryset(self):
        filtro = FiltroAuditoriaSerializer(data=self.request.query_params)
        filtro.is_valid(raise_exception=True)
        queryset = RegistroAuditoria.objects.select_related('actor__id_rol').order_by('-fecha', '-id_registro')
        return filtro.filtrar(queryset)


class AccionesAuditoriaView(APIView):
    """Catálogo de acciones y entidades, para los filtros del frontend."""
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.VER_AUDITORIA

    def get(self, request):
        return Response({
            'acciones': [{'valor': v, 'etiqueta': e} for v, e in ACCIONES],
            'entidades': [{'valor': v, 'etiqueta': e} for v, e in ENTIDADES],
        })
