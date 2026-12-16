from rest_framework import generics, status, mixins, viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404
from django.db.models import Prefetch
from usuarios.permissions import Permisos, TienePermiso, tiene_permiso
from .models import Area, BloqueTurno, Faena, NotificacionInasistencia, Malla, Turno, Asignacion, ESTADOS_ACTIVOS
from datetime import timedelta, date
from django.utils import timezone
from rest_framework.decorators import action

from .reglas import MSG_AVISO_PENDIENTE, avisos_que_cubren, evaluar_candidatos
from .serializers_horario import FiltroFechaSerializer, RangoFechasSerializer, RangoLimitadoSerializer
from .serializers import (
    AsignacionSerializer, BloqueTurnoSerializer, CopiarFaenasSerializer, MallaSerializer, MoverAsignacionSerializer,
    MallaCalendarioSerializer,
    ReemplazarAsignacionSerializer, TurnoSerializer, CambiarEstadoSerializer, NotificacionInasistenciaSerializer,
    horario_de, nombre_turno, AreaSerializer, FaenaSerializer, CrearFaenaSerializer,
    EditarFaenaSerializer, MoverFaenaSerializer, AgregarPuestoSerializer, CambiarCuposSerializer,
)
from .services import (
    asignar_usuario, autocompletar_malla, mover_asignacion,
    publicar_malla, quitar_asignacion, reemplazar_asignacion, iniciar_malla_del_dia,
    copiar_faenas_de, malla_origen_para, mallas_para_copiar,
    agregar_puesto, cambiar_cupos, crear_faena, editar_faena, eliminar_faena, mover_faena, quitar_puesto,
    crear_inasistencia, cambiar_estado_inasistencia, conflictos_de_aviso,
)
from .reportes import json_inasistencias, json_malla, pdf_inasistencias, pdf_malla, xlsx_inasistencias, xlsx_malla
class MisAvisosView(generics.ListCreateAPIView):
    serializer_class = NotificacionInasistenciaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.NOTIFICAR_INASISTENCIA
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        return NotificacionInasistencia.objects.select_related('id_usuario').prefetch_related(
            'bloques'
        ).filter(id_usuario=self.request.user)

    def perform_create(self, serializer):
        # El trabajador sale del token, nunca del body.
        serializer.instance = crear_inasistencia(serializer.validated_data, actor=self.request.user)

class AvisosListView(generics.ListAPIView):
    serializer_class = NotificacionInasistenciaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.GESTIONAR_INASISTENCIA

    def get_queryset(self):
        qs = NotificacionInasistencia.objects.select_related('id_usuario').prefetch_related('bloques')
        estado = self.request.query_params.get('estado')
        if estado:
            qs = qs.filter(estado=estado)
        return qs

class CambiarEstadoView(APIView):
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.GESTIONAR_INASISTENCIA

    def patch(self, request, pk):
        notificacion = get_object_or_404(NotificacionInasistencia, pk=pk)
        serializer = CambiarEstadoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        nuevo = serializer.validated_data['estado']
        cambiar_estado_inasistencia(notificacion, nuevo, actor=request.user)

        data = NotificacionInasistenciaSerializer(notificacion, context={'request': request}).data
        # Al aprobar: turnos donde el trabajador ya está asignado, para reemplazarlo.
        # No bloquea la aprobación.
        conflictos = (
            conflictos_de_aviso(notificacion) if nuevo == NotificacionInasistencia.APROBADO else []
        )
        data['conflictos'] = [_conflicto(a) for a in conflictos]
        return Response(data, status=status.HTTP_200_OK)

def _conflicto(asignacion):
    turno = asignacion.id_turno
    bloque = turno.id_bloque
    return {
        'id_asignacion': asignacion.id_asignacion,
        'fecha': turno.id_malla.fecha,
        'orden_turno': bloque.orden_secuencia,
        'turno': nombre_turno(bloque),
        'horario': horario_de(bloque),
        'faena': turno.id_faena.nombre,
        'area': turno.id_faena.id_area.nombre_area if turno.id_faena.id_area else None,
        'puesto': turno.id_puesto.nombre_puesto,
        'estado_malla': turno.id_malla.estado,
    }

# Días que ofrece el selector de "Copiar faenas de otro día".
LIMITE_FECHAS_COPIA = 60

def _manana():
    return timezone.localdate() + timedelta(days=1)

class MallaViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = MallaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.PLANIFICAR_TURNOS

    def get_queryset(self):
        qs = (
            Malla.objects
            .prefetch_related(
                'faenas__id_area',
                'turnos__id_bloque', 'turnos__id_faena__id_area', 'turnos__id_puesto',
                Prefetch(
                    'turnos__asignaciones',
                    queryset=(
                        Asignacion.objects
                        .filter(estado__in=ESTADOS_ACTIVOS)
                        .select_related('id_usuario__id_contrato')
                        .prefetch_related(
                            'id_usuario__maquinarias__id_maquinaria',
                            'id_usuario__licencias',
                        )
                    ),
                ),
            )
            .order_by('-fecha')
        )
        if self.action == 'list':
            qs = self._filtrar_rango(qs)
        return qs

    def _filtrar_rango(self, qs):
        params = self.request.query_params
        datos = {k: params[k] for k in ('desde', 'hasta') if params.get(k)}
        filtro = RangoFechasSerializer(data=datos)
        filtro.is_valid(raise_exception=True)
        if 'desde' in filtro.validated_data:
            qs = qs.filter(fecha__gte=filtro.validated_data['desde'])
        if 'hasta' in filtro.validated_data:
            qs = qs.filter(fecha__lte=filtro.validated_data['hasta'])
        return qs

    @action(detail=False, methods=['get'])
    def calendario(self, request):
        """RF-14: fecha y estado de las mallas de ?desde=&hasta= (máx. 62 días), en una consulta."""
        filtro = RangoLimitadoSerializer(data=request.query_params)
        filtro.is_valid(raise_exception=True)
        rango = (filtro.validated_data['desde'], filtro.validated_data['hasta'])
        mallas = (
            Malla.objects
            .filter(fecha__range=rango)
            .only('id_malla', 'fecha', 'estado')
            .order_by('fecha')
        )
        return Response(MallaCalendarioSerializer(mallas, many=True).data)

    @action(detail=False, methods=['post'], url_path='iniciar-dia')
    def iniciar_dia(self, request):
        """Crea la malla del día en blanco (201) o devuelve la que ya existe (200)."""
        fecha_str = request.data.get('fecha')
        filtro = FiltroFechaSerializer(data={'fecha': fecha_str} if fecha_str else {})
        filtro.is_valid(raise_exception=True)
        fecha = filtro.validated_data.get('fecha') or _manana()

        existente = self.get_queryset().filter(fecha=fecha).first()
        if existente is not None:
            return Response(MallaSerializer(existente).data, status=status.HTTP_200_OK)

        malla = iniciar_malla_del_dia(fecha, actor=request.user)
        return Response(MallaSerializer(malla).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get', 'post'], url_path='copiar-faenas')
    def copiar_faenas(self, request, pk=None):
        """
        GET: días con faenas que se pueden copiar en esta malla y el sugerido
        (el anterior más cercano con faenas). POST {fecha_origen}: copia las
        faenas y puestos de ese día, sin trabajadores; solo en una malla sin faenas.
        """
        malla = get_object_or_404(Malla, pk=pk)
        if request.method == 'GET':
            sugerida = malla_origen_para(malla.fecha)
            return Response({
                'puede_copiar': not malla.faenas.exists(),
                'sugerida': sugerida.fecha if sugerida else None,
                'fechas': [
                    {'id_malla': m.pk, 'fecha': m.fecha, 'estado': m.estado, 'faenas': m.total_faenas}
                    for m in mallas_para_copiar(malla)[:LIMITE_FECHAS_COPIA]
                ],
            })

        serializer = CopiarFaenasSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        origen, faenas, puestos = copiar_faenas_de(
            malla, serializer.validated_data['fecha_origen'], actor=request.user,
        )
        return Response({
            'copiada_de': origen.fecha, 'faenas': faenas, 'puestos': puestos,
            'malla': MallaSerializer(self.get_queryset().get(pk=malla.pk)).data,
        })

    @action(detail=True, methods=['post'])
    def autocompletar(self, request, pk=None):
        malla = self.get_object()
        creadas = autocompletar_malla(malla, actor=request.user)
        return Response({'asignados': len(creadas)})

    @action(detail=True, methods=['post'])
    def publicar(self, request, pk=None):
        malla = publicar_malla(self.get_object(), actor=request.user)
        return Response(MallaSerializer(malla).data)

class BloquesView(generics.ListAPIView):
    # Catálogo de horarios: lo usa también el trabajador al avisar una inasistencia.
    serializer_class = BloqueTurnoSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.VER_HORARIO
    pagination_class = None
    queryset = BloqueTurno.objects.order_by('orden_secuencia')

class AreasView(generics.ListAPIView):
    """Catálogo de áreas generales (categoría opcional de cada faena)."""
    serializer_class = AreaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.PLANIFICAR_TURNOS
    pagination_class = None
    queryset = Area.objects.order_by('id_area')

class FaenaViewSet(viewsets.GenericViewSet):
    """Faenas de un turno (bloque) de una malla. También en mallas publicadas."""
    serializer_class = FaenaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.PLANIFICAR_TURNOS
    queryset = Faena.objects.select_related('id_malla', 'id_bloque', 'id_area')

    def create(self, request):
        entrada = CrearFaenaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        faena = crear_faena(d['id_malla'], d['id_bloque'], d['nombre'], d.get('id_area'), actor=request.user)
        return Response(FaenaSerializer(faena).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        faena = self.get_object()
        entrada = EditarFaenaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        cambios = {}
        if 'nombre' in entrada.validated_data:
            cambios['nombre'] = entrada.validated_data['nombre']
        if 'id_area' in entrada.validated_data:
            cambios['area'] = entrada.validated_data['id_area']
        if not cambios:
            return Response({'detail': 'Indica el nombre o el área.'}, status=status.HTTP_400_BAD_REQUEST)
        editar_faena(faena, **cambios, actor=request.user)
        return Response(FaenaSerializer(faena).data)

    def destroy(self, request, pk=None):
        eliminar_faena(self.get_object(), actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def mover(self, request, pk=None):
        entrada = MoverFaenaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        ordenadas = mover_faena(self.get_object(), entrada.validated_data['sentido'], actor=request.user)
        return Response(FaenaSerializer(ordenadas, many=True).data)

class TurnoViewSet(viewsets.ReadOnlyModelViewSet):
    """Puestos (con cupos) de cada faena; candidatos para cubrirlos."""
    serializer_class = TurnoSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.PLANIFICAR_TURNOS

    def get_queryset(self):
        return Turno.objects.select_related('id_malla', 'id_bloque', 'id_faena__id_area', 'id_puesto')

    def create(self, request):
        entrada = AgregarPuestoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        turno = agregar_puesto(
            d['id_faena'], d['id_puesto'], d['cupos'],
            d.get('id_maquinaria_req'), d.get('id_tipo_licencia_req'), actor=request.user,
        )
        return Response(TurnoSerializer(turno).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        turno = self.get_object()
        entrada = CambiarCuposSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        cambiar_cupos(turno, entrada.validated_data['cupos'], actor=request.user)
        return Response(TurnoSerializer(turno).data)

    def destroy(self, request, pk=None):
        quitar_puesto(self.get_object(), actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'])
    def candidatos(self, request, pk=None):
        turno = self.get_object()
        evaluados = evaluar_candidatos(turno)
        # Un aviso pendiente no bloquea, pero el encargado debe verlo.
        con_pendiente = set(
            avisos_que_cubren(
                turno.id_malla.fecha, turno.id_bloque, [NotificacionInasistencia.PENDIENTE],
                [usuario.pk for usuario, _, _ in evaluados],
            ).values_list('id_usuario', flat=True)
        )
        data = [
            {
                'id_usuario': usuario.pk,
                'nombre': f'{usuario.nombres} {usuario.apellidos}',
                'rut': usuario.rut,
                'correo': usuario.correo,
                'telefono': usuario.telefono,
                'horas_semana': horas,
                'asignable': not errores,
                'motivos': errores,
                'advertencias': [MSG_AVISO_PENDIENTE] if usuario.pk in con_pendiente else [],
            }
            for usuario, horas, errores in evaluados
        ]
        return Response(data)

class AsignacionViewSet(
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Asignacion.objects.select_related('id_turno__id_malla', 'id_usuario')
    serializer_class = AsignacionSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.PLANIFICAR_TURNOS

    def perform_create(self, serializer):
        serializer.instance = asignar_usuario(
            turno=serializer.validated_data['id_turno'],
            usuario=serializer.validated_data['id_usuario'],
            actor=self.request.user,
        )

    def perform_destroy(self, instance):
        quitar_asignacion(instance, actor=self.request.user)

    @action(detail=True, methods=['post'])
    def reemplazar(self, request, pk=None):
        asignacion = self.get_object()
        serializer = ReemplazarAsignacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        nueva = reemplazar_asignacion(asignacion, serializer.validated_data['id_usuario'], actor=request.user)
        return Response(AsignacionSerializer(nueva).data)

    @action(detail=True, methods=['post'])
    def mover(self, request, pk=None):
        asignacion = self.get_object()
        serializer = MoverAsignacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        resultado = mover_asignacion(asignacion, serializer.validated_data['id_turno'], actor=request.user)
        return Response(AsignacionSerializer(resultado).data)

class MallasPublicadasView(APIView):
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.REPORTES_EXPORTACION

    def get(self, request):
        mallas = Malla.objects.filter(estado=Malla.Estados.PUBLICADA).order_by('-fecha')
        return Response([
            {'id_malla': m.id_malla, 'fecha': m.fecha, 'estado': m.estado}
            for m in mallas
        ])

class ReporteMallaView(APIView):
    """
    RF-19: reporte de una malla publicada (?bloque= opcional).
    formato 'json' es la vista previa en pantalla; 'pdf' y 'xlsx' los archivos.
    Los tres usan reportes.reporte_malla, así nunca difieren.
    """
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.REPORTES_EXPORTACION
    formato = 'pdf'

    def get(self, request, pk):
        malla = get_object_or_404(Malla, pk=pk)
        if malla.estado != Malla.Estados.PUBLICADA:
            return Response(
                {'detail': 'Solo se puede exportar una malla publicada.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        bloque = request.query_params.get('bloque', '').strip() or None
        if bloque is not None and not BloqueTurno.objects.filter(nombre_bloque=bloque).exists():
            return Response(
                {'detail': 'El bloque indicado no existe. Usa primer_turno, segundo_turno o tercer_turno.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        completo = tiene_permiso(request.user, Permisos.VER_DATOS_PERSONALES)
        if self.formato == 'json':
            return Response(json_malla(malla, bloque, completo=completo))
        generar = xlsx_malla if self.formato == 'xlsx' else pdf_malla
        return generar(malla, bloque, completo=completo)

class ReporteInasistenciasView(APIView):
    """
    RF-20 y RF-21: reporte de inasistencias por rango (?desde=&hasta=&estado=).
    formato 'json' es la vista previa en pantalla; 'pdf' y 'xlsx' los archivos.
    Los tres usan reportes.reporte_inasistencias, así nunca difieren.
    """

    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.GESTIONAR_INASISTENCIA
    formato = 'pdf'
    ESTADOS_VALIDOS = {clave for clave, _ in NotificacionInasistencia.ESTADOS}

    def _leer_filtros(self, params):
        """(desde, hasta, estado) o un mensaje de error para responder 400."""
        fechas = {}
        for campo in ('desde', 'hasta'):
            valor = params.get(campo, '').strip()
            if not valor:
                return None, f'Indica la fecha "{campo}" (formato AAAA-MM-DD).'
            try:
                fechas[campo] = date.fromisoformat(valor)
            except ValueError:
                return None, f'La fecha "{campo}" no es válida (formato AAAA-MM-DD).'
        if fechas['desde'] > fechas['hasta']:
            return None, 'La fecha "desde" no puede ser posterior a "hasta".'
        estado = params.get('estado', '').strip() or None
        if estado is not None and estado not in self.ESTADOS_VALIDOS:
            return None, 'Estado no válido. Usa pendiente, aprobado o rechazado.'
        return (fechas['desde'], fechas['hasta'], estado), None

    def get(self, request):
        filtros, error = self._leer_filtros(request.query_params)
        if error:
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)
        completo = tiene_permiso(request.user, Permisos.VER_DATOS_PERSONALES)
        if self.formato == 'json':
            return Response(json_inasistencias(*filtros, completo=completo, request=request))
        generar = xlsx_inasistencias if self.formato == 'xlsx' else pdf_inasistencias
        return generar(*filtros, completo=completo)