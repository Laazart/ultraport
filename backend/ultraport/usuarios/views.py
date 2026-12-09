from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from .serializers import CustomTokenObtainPairSerializer, RestablecerPasswordSerializer, SolicitarRecuperacionSerializer, UsuarioSerializer, RolSerializer, ContratoSerializer
from rest_framework.permissions import AllowAny
from .services import (
    buscar_usuario_por_identificador, crear_token_recuperacion, enviar_correo_recuperacion, validar_token,
    crear_usuario, actualizar_usuario, desactivar_usuario, guardar_competencias, restablecer_password,
)
from .permissions import Permisos, TienePermiso
from .models import Usuario, Rol, Contrato, Puesto, TipoLicencia, Maquinaria, UsuarioPuesto, UsuarioLicencia, UsuarioMaquinaria
from django.utils import timezone
from django.db.models import Exists, OuterRef, Prefetch, Q, Value
from django.db.models.functions import Concat
from rest_framework.exceptions import ValidationError
from ultraport.paginacion import PaginacionConTotales
from .serializers import (
    PuestoSerializer, TipoLicenciaSerializer, MaquinariaSerializer,
    UsuarioPuestoSerializer, UsuarioLicenciaSerializer, UsuarioMaquinariaSerializer,
    CompetenciasSerializer, competencias_de,
)
from rest_framework.decorators import action
import logging

logger = logging.getLogger(__name__)

MENSAJE_GENERICO = 'Si la cuenta existe, recibirás un enlace para restablecer tu contraseña.'

class CustomLoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

class LogoutView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            refresh_token = request.data["refresh"]
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response({"mensaje": "Cierre de sesión exitoso"}, status=status.HTTP_205_RESET_CONTENT)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        
class SolicitarRecuperacionView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = SolicitarRecuperacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        usuario = buscar_usuario_por_identificador(serializer.validated_data['identificador'])
        if usuario and usuario.is_active and usuario.estado == 'activo':
            token = crear_token_recuperacion(usuario)
            try:
                enviar_correo_recuperacion(usuario, token)
            except Exception:
                # La respuesta no debe cambiar: revelaría que la cuenta existe.
                logger.exception('No se pudo enviar el correo de recuperación (usuario %s)', usuario.pk)

        # Misma respuesta exista o no la cuenta (RF-05).
        return Response({'mensaje': MENSAJE_GENERICO}, status=status.HTTP_200_OK)


class RestablecerPasswordView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RestablecerPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        registro = validar_token(serializer.validated_data['token'])
        if registro is None:
            return Response(
                {'error': 'El enlace no es válido o expiró.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Si la contraseña ya se usó, responde 400 {password: [...]} y el token
        # queda sin usar para reintentar.
        restablecer_password(registro, serializer.validated_data['password'])
        return Response({'mensaje': 'Contraseña actualizada.'}, status=status.HTTP_200_OK)

class PaginacionUsuarios(PaginacionConTotales):
    """20 usuarios por página (?page=N). Agrega total de páginas y página actual."""
    page_size = 20


class UsuarioViewSet(viewsets.ModelViewSet):
    serializer_class = UsuarioSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR
    pagination_class = PaginacionUsuarios

    def get_queryset(self):
        queryset = (
            Usuario.objects
            .select_related('id_rol', 'id_contrato')
            .prefetch_related(Prefetch(
                'puestos',
                queryset=UsuarioPuesto.objects.select_related('id_puesto').order_by('id_puesto__nombre_puesto'),
            ))
            # id_usuario desempata: el orden debe ser total para paginar sin saltos.
            .order_by('apellidos', 'nombres', 'id_usuario')
        )
        if self.action == 'list':
            queryset = self._filtrar_busqueda(queryset)
            queryset = self._filtrar_puesto(queryset)
            queryset = self._filtrar_rol(queryset)
        return queryset

    def _id_de_parametro(self, nombre, modelo, mensaje):
        """
        Lee ?<nombre>=<id>. None si falta o viene vacío; 400 si no es un entero
        positivo o no existe en `modelo`.
        """
        valor = self.request.query_params.get(nombre, '').strip()
        if not valor:
            return None
        # isascii: isdigit() acepta '²' y otros dígitos Unicode que int() no convierte.
        # len <= 9: un número más largo desbordaría el entero de la BD (500 en vez de 400).
        if not (valor.isascii() and valor.isdigit()) or len(valor) > 9 or int(valor) <= 0 \
                or not modelo.objects.filter(pk=int(valor)).exists():
            raise ValidationError({nombre: [mensaje]})
        return int(valor)

    def _filtrar_puesto(self, queryset):
        """?puesto=<id> (cargo, RF-22): usuarios que tienen ese puesto asignado."""
        id_puesto = self._id_de_parametro('puesto', Puesto, 'El cargo indicado no existe.')
        if id_puesto is None:
            return queryset
        # Exists y no un join: un usuario aparece una sola vez y se mantiene el orden.
        return queryset.filter(Exists(
            UsuarioPuesto.objects.filter(id_usuario=OuterRef('pk'), id_puesto=id_puesto)
        ))

    def _filtrar_rol(self, queryset):
        """?rol=<id>: usuarios con ese rol (1 administrador, 2 encargado, 3 trabajador)."""
        id_rol = self._id_de_parametro('rol', Rol, 'El rol indicado no existe.')
        if id_rol is None:
            return queryset
        return queryset.filter(id_rol=id_rol)

    def _filtrar_busqueda(self, queryset):
        """?search= filtra por nombre completo o RUT (con o sin puntos)."""
        # .lower() en Python: el LIKE de SQLite solo ignora mayúsculas en ASCII,
        # así "MARÍA" encuentra "María".
        termino = self.request.query_params.get('search', '').strip().lower()
        if not termino:
            return queryset
        filtro = Q(nombre_completo__icontains=termino)
        termino_rut = termino.replace('.', '')
        if termino_rut:
            filtro |= Q(rut__icontains=termino_rut)
        return (
            queryset
            .annotate(nombre_completo=Concat('nombres', Value(' '), 'apellidos'))
            .filter(filtro)
        )

    @action(detail=True, methods=['get', 'put'], url_path='competencias')
    def competencias(self, request, pk=None):
        """Contrato, puestos, licencias y maquinaria certificada del usuario.

        PUT reemplaza las listas enviadas (puestos, licencias, maquinarias) y
        devuelve `advertencias` que no bloquean el guardado.
        """
        usuario = self.get_object()
        advertencias = []
        if request.method == 'PUT':
            serializer = CompetenciasSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            advertencias = guardar_competencias(usuario, serializer.validated_data, actor=request.user)
        return Response({**competencias_de(usuario), 'advertencias': advertencias})

    def perform_create(self, serializer):
        serializer.instance = crear_usuario(serializer.validated_data, actor=self.request.user)

    def perform_update(self, serializer):
        serializer.instance = actualizar_usuario(
            serializer.instance, serializer.validated_data, actor=self.request.user)

    def destroy(self, request, *args, **kwargs):
        desactivar_usuario(self.get_object(), actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

class RolViewSet(viewsets.ModelViewSet ):
    """Expone el catálogo fijo que el planificador usa al crear usuarios."""
    queryset = Rol.objects.all()
    serializer_class = RolSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR

class ContratoViewSet(viewsets.ReadOnlyModelViewSet):
    """Catálogo fijo de tipos de contrato (uno por tipo); se asigna, no se crea por la API."""
    queryset = Contrato.objects.order_by('id_contrato')
    serializer_class = ContratoSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR




class PuestoViewSet(viewsets.ModelViewSet):
    queryset = Puesto.objects.all()
    serializer_class = PuestoSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR


class TipoLicenciaViewSet(viewsets.ModelViewSet):
    queryset = TipoLicencia.objects.all()
    serializer_class = TipoLicenciaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR


class MaquinariaViewSet(viewsets.ModelViewSet):
    queryset = Maquinaria.objects.all()
    serializer_class = MaquinariaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR


class UsuarioPuestoViewSet(viewsets.ModelViewSet):
    queryset = UsuarioPuesto.objects.all()
    serializer_class = UsuarioPuestoSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR


class UsuarioLicenciaViewSet(viewsets.ModelViewSet):
    queryset = UsuarioLicencia.objects.all()
    serializer_class = UsuarioLicenciaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR


class UsuarioMaquinariaViewSet(viewsets.ModelViewSet):
    queryset = UsuarioMaquinaria.objects.all()
    serializer_class = UsuarioMaquinariaSerializer
    permission_classes = [IsAuthenticated, TienePermiso]
    permiso_requerido = Permisos.USUARIOS_GESTIONAR