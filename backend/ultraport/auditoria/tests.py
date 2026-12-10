import json
import shutil
import tempfile
from datetime import date, datetime, timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from horario.fabricas_test import faena_de, turno_de
from horario.models import Area, Asignacion, BloqueTurno, Faena, Malla, NotificacionInasistencia, Turno
from horario.tests_malla import _BaseMalla, _rut_valido
from usuarios.models import Contrato, Puesto, Rol, TipoLicencia, Usuario
from usuarios.permissions import Roles
from usuarios.serializers import UsuarioSerializer
from usuarios.services import crear_token_recuperacion
from usuarios.tests import PASSWORD, crear_usuario

from . import services as auditoria_services
from .acciones import Acciones, Entidades
from .models import RegistroAuditoria
from .services import registrar, sanear_detalle

MOTIVO_SENSIBLE = 'Diagnóstico: hernia lumbar L4-L5'


def _texto_detalles():
    return json.dumps(list(RegistroAuditoria.objects.values_list('detalle', flat=True)), ensure_ascii=False)


class RegistrarTests(SimpleTestCase):
    def test_fuera_de_una_transaccion_falla(self):
        with self.assertRaisesMessage(RuntimeError, 'transacción'):
            registrar(None, Acciones.MALLA_PUBLICAR, Entidades.MALLA, 1, {})

    def test_sanea_claves_prohibidas_en_cualquier_nivel(self):
        detalle = sanear_detalle({
            'password': 'x', 'Password_Hash': 'pbkdf2$...', 'token': 't', 'motivo': MOTIVO_SENSIBLE,
            'url_adjunto': 'a.pdf', 'campos': ['correo'],
            'anidado': {'new_password1': 'y', 'fecha': timezone.localdate(), 'lista': [{'refresh': 'r', 'ok': 1}]},
        })
        self.assertEqual(detalle, {
            'campos': ['correo'],
            'anidado': {'fecha': timezone.localdate().isoformat(), 'lista': [{'ok': 1}]},
        })

    def test_detalle_demasiado_grande_se_trunca(self):
        detalle = sanear_detalle({'texto': 'x' * 5000, 'otro': 1})
        self.assertEqual(detalle, {'truncado': True, 'claves': ['otro', 'texto']})


class _BaseAuditoria(_BaseMalla):
    def _preparar_api(self):
        self._preparar()
        self.encargado = Usuario.objects.create_user(
            f'enc-{_rut_valido()}@test.cl', _rut_valido(), 'Ana', 'Planificadora', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.client.force_authenticate(self.encargado)
        self.futura = timezone.localdate() + timedelta(days=40)

    def _registros(self, accion=None):
        qs = RegistroAuditoria.objects.all()
        return qs.filter(accion=accion) if accion else qs

    def assertRegistro(self, accion, entidad, id_entidad, actor=None):
        registros = self._registros(accion)
        self.assertEqual(registros.count(), 1, f'{accion}: {list(registros.values())}')
        registro = registros.get()
        self.assertEqual(registro.entidad, entidad)
        self.assertEqual(registro.id_entidad, id_entidad)
        self.assertEqual(registro.actor, actor or self.encargado)
        return registro


class AuditoriaMallaYAsignacionesTests(_BaseAuditoria, APITestCase):
    def setUp(self):
        self._preparar_api()

    # --- Malla ---

    def test_iniciar_en_blanco(self):
        resp = self.client.post('/api/mallas/iniciar-dia/', {'fecha': self.futura.isoformat()}, format='json')
        self.assertEqual(resp.status_code, 201)
        registro = self.assertRegistro(Acciones.MALLA_INICIAR, Entidades.MALLA, resp.data['id_malla'])
        self.assertEqual(registro.detalle, {'fecha': self.futura.isoformat(), 'origen': 'en_blanco'})

    def test_iniciar_fallido_no_registra(self):
        pasada = timezone.localdate() - timedelta(days=1)
        resp = self.client.post('/api/mallas/iniciar-dia/', {'fecha': pasada.isoformat()}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_autocompletar_deja_un_solo_registro_con_el_conteo(self):
        malla = self._malla(self.futura)
        self._turno(malla, self.primero, cupos=2)
        self._trabajador()
        self._trabajador()
        resp = self.client.post(f'/api/mallas/{malla.pk}/autocompletar/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['asignados'], 2)
        registro = self.assertRegistro(Acciones.MALLA_AUTOCOMPLETAR, Entidades.MALLA, malla.pk)
        self.assertEqual(registro.detalle['asignados'], 2)
        self.assertFalse(self._registros(Acciones.ASIGNACION_ASIGNAR).exists())

    def test_publicar(self):
        malla = self._malla(self.futura)
        resp = self.client.post(f'/api/mallas/{malla.pk}/publicar/')
        self.assertEqual(resp.status_code, 200)
        self.assertRegistro(Acciones.MALLA_PUBLICAR, Entidades.MALLA, malla.pk)

    def test_publicar_dos_veces_no_registra_la_segunda(self):
        malla = self._malla(self.futura, publicada=True)
        resp = self.client.post(f'/api/mallas/{malla.pk}/publicar/')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    # --- Asignaciones ---

    def test_asignar(self):
        turno = self._turno(self._malla(self.futura), self.primero)
        trabajador = self._trabajador()
        resp = self.client.post('/api/asignaciones/', {'id_turno': turno.pk, 'id_usuario': trabajador.pk}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        registro = self.assertRegistro(Acciones.ASIGNACION_ASIGNAR, Entidades.ASIGNACION, resp.data['id_asignacion'])
        self.assertEqual(registro.detalle, {'usuario': trabajador.pk, 'turno': turno.pk, 'malla': turno.id_malla_id})

    def test_asignar_invalido_no_registra(self):
        turno = self._turno(self._malla(self.futura), self.primero)
        sin_puesto = self._trabajador(con_puesto=False)
        resp = self.client.post('/api/asignaciones/', {'id_turno': turno.pk, 'id_usuario': sin_puesto.pk}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_quitar_en_borrador_y_en_publicada(self):
        for publicada, modo in ((False, 'eliminada'), (True, 'reemplazada')):
            with self.subTest(publicada=publicada):
                RegistroAuditoria.objects.all().delete()
                fecha = self.futura + timedelta(days=10 if publicada else 0)
                turno = self._turno(self._malla(fecha, publicada=publicada), self.primero)
                asignacion = self._asignacion(turno, self._trabajador())
                resp = self.client.delete(f'/api/asignaciones/{asignacion.pk}/')
                self.assertEqual(resp.status_code, 204)
                registro = self.assertRegistro(Acciones.ASIGNACION_QUITAR, Entidades.ASIGNACION, asignacion.pk)
                self.assertEqual(registro.detalle['modo'], modo)

    def test_mover(self):
        malla = self._malla(self.futura)
        origen, destino = self._turno(malla, self.primero), self._turno(malla, self.segundo)
        asignacion = self._asignacion(origen, self._trabajador())
        resp = self.client.post(f'/api/asignaciones/{asignacion.pk}/mover/', {'id_turno': destino.pk}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.ASIGNACION_MOVER, Entidades.ASIGNACION, asignacion.pk)
        self.assertEqual(registro.detalle['turno_origen'], origen.pk)
        self.assertEqual(registro.detalle['turno_destino'], destino.pk)

    def test_mover_a_otra_malla_no_registra(self):
        origen = self._turno(self._malla(self.futura), self.primero)
        otra = self._turno(self._malla(self.futura + timedelta(days=1)), self.primero)
        asignacion = self._asignacion(origen, self._trabajador())
        resp = self.client.post(f'/api/asignaciones/{asignacion.pk}/mover/', {'id_turno': otra.pk}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_reemplazar_deja_un_solo_registro(self):
        turno = self._turno(self._malla(self.futura), self.primero)
        anterior, nuevo = self._trabajador(), self._trabajador()
        asignacion = self._asignacion(turno, anterior)
        resp = self.client.post(f'/api/asignaciones/{asignacion.pk}/reemplazar/', {'id_usuario': nuevo.pk}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.ASIGNACION_REEMPLAZAR, Entidades.ASIGNACION, resp.data['id_asignacion'])
        self.assertEqual(registro.detalle['usuario_anterior'], anterior.pk)
        self.assertEqual(registro.detalle['usuario_nuevo'], nuevo.pk)
        self.assertEqual(self._registros().count(), 1)

    # --- Atomicidad ---

    def test_si_la_accion_falla_despues_de_registrar_no_queda_nada(self):
        turno = self._turno(self._malla(self.futura), self.primero)
        trabajador = self._trabajador()
        registrar_real = auditoria_services.registrar

        def registrar_y_fallar(*args, **kwargs):
            registrar_real(*args, **kwargs)
            raise RuntimeError('falla simulada después de registrar')

        with mock.patch('horario.services.registrar', side_effect=registrar_y_fallar):
            with self.assertRaisesMessage(RuntimeError, 'falla simulada'):
                self.client.post('/api/asignaciones/', {'id_turno': turno.pk, 'id_usuario': trabajador.pk}, format='json')
        self.assertFalse(self._registros().exists())
        self.assertFalse(Asignacion.objects.filter(id_turno=turno).exists())


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix='auditoria-tests-'))
class AuditoriaInasistenciasTests(_BaseAuditoria, APITestCase):
    @classmethod
    def tearDownClass(cls):
        from django.conf import settings
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self._preparar_api()
        self.trabajador = self._trabajador()

    def _enviar_aviso(self, **extra):
        self.client.force_authenticate(self.trabajador)
        resp = self.client.post('/api/inasistencias/mis-avisos/', {
            'motivo': MOTIVO_SENSIBLE,
            'fecha_inicio': self.futura.isoformat(),
            'fecha_fin': (self.futura + timedelta(days=2)).isoformat(),
            'url_adjunto': SimpleUploadedFile('licencia.pdf', b'%PDF-1.4', content_type='application/pdf'),
            **extra,
        }, format='multipart')
        self.client.force_authenticate(self.encargado)
        return resp

    def test_crear_aviso_registra_sin_motivo_ni_adjunto(self):
        resp = self._enviar_aviso()
        self.assertEqual(resp.status_code, 201, resp.data)
        registro = self.assertRegistro(
            Acciones.INASISTENCIA_CREAR, Entidades.INASISTENCIA, resp.data['id_notificacion'], actor=self.trabajador)
        self.assertEqual(registro.detalle, {
            'trabajador': self.trabajador.pk,
            'fecha_inicio': self.futura.isoformat(),
            'fecha_fin': (self.futura + timedelta(days=2)).isoformat(),
            'turnos': [],
        })

    def test_crear_aviso_por_turnos_registra_los_turnos_sin_motivo(self):
        tercero, primero = (BloqueTurno.objects.get(orden_secuencia=n) for n in (3, 1))
        resp = self._enviar_aviso(bloques=[tercero.pk, primero.pk])
        self.assertEqual(resp.status_code, 201, resp.data)
        registro = self.assertRegistro(
            Acciones.INASISTENCIA_CREAR, Entidades.INASISTENCIA, resp.data['id_notificacion'], actor=self.trabajador)
        self.assertEqual(registro.detalle['turnos'], [1, 3])
        self.assertNotIn('motivo', registro.detalle)
        self.assertNotIn(MOTIVO_SENSIBLE, str(registro.detalle))

    def test_aviso_invalido_no_registra(self):
        self.client.force_authenticate(self.trabajador)
        resp = self.client.post('/api/inasistencias/mis-avisos/', {
            'motivo': MOTIVO_SENSIBLE, 'fecha_inicio': self.futura.isoformat(),
        }, format='multipart')  # sin adjunto
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_cambio_de_estado(self):
        aviso = NotificacionInasistencia.objects.get(pk=self._enviar_aviso().data['id_notificacion'])
        resp = self.client.patch(f'/api/inasistencias/{aviso.pk}/estado/', {'estado': 'aprobado'}, format='json')
        self.assertEqual(resp.status_code, 200)
        registro = self.assertRegistro(Acciones.INASISTENCIA_ESTADO, Entidades.INASISTENCIA, aviso.pk)
        self.assertEqual(registro.detalle, {'trabajador': self.trabajador.pk, 'de': 'pendiente', 'a': 'aprobado'})

    def test_estado_invalido_no_registra(self):
        aviso = NotificacionInasistencia.objects.get(pk=self._enviar_aviso().data['id_notificacion'])
        antes = self._registros().count()
        resp = self.client.patch(f'/api/inasistencias/{aviso.pk}/estado/', {'estado': 'otro'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self._registros().count(), antes)

    def test_ningun_registro_contiene_el_motivo_ni_el_archivo(self):
        aviso = NotificacionInasistencia.objects.get(pk=self._enviar_aviso().data['id_notificacion'])
        self.client.patch(f'/api/inasistencias/{aviso.pk}/estado/', {'estado': 'rechazado'}, format='json')
        texto = _texto_detalles()
        self.assertEqual(self._registros().count(), 2)
        self.assertNotIn('hernia', texto)
        self.assertNotIn(MOTIVO_SENSIBLE, texto)
        self.assertNotIn('licencia', texto)
        self.assertNotIn('motivo', texto)


# --- Usuarios ---

NUEVA_PASSWORD = 'Muelle-Sur-99x'


class AuditoriaUsuariosTests(APITestCase):
    def setUp(self):
        self.encargado = crear_usuario('enc@test.cl', '11111111-1', rol=Roles.PLANIFICADOR)
        self.trabajador = crear_usuario('trab@test.cl', '22222222-2')
        self.client.force_authenticate(self.encargado)
        self.url = f'/api/usuarios/{self.trabajador.pk}/'

    def _registros(self, accion=None):
        qs = RegistroAuditoria.objects.all()
        return qs.filter(accion=accion) if accion else qs

    def assertRegistro(self, accion, id_entidad, actor=None):
        registros = self._registros(accion)
        self.assertEqual(registros.count(), 1, f'{accion}: {list(registros.values())}')
        registro = registros.get()
        self.assertEqual(registro.entidad, Entidades.USUARIO)
        self.assertEqual(registro.id_entidad, id_entidad)
        self.assertEqual(registro.actor, actor or self.encargado)
        return registro

    # --- Crear / editar ---

    def test_crear(self):
        resp = self.client.post('/api/usuarios/', {
            'rut': '12.345.678-5', 'nombres': 'Ana', 'apellidos': 'Soto', 'correo': 'ana@test.cl',
            'telefono': '912345678', 'id_rol': Roles.TRABAJADOR, 'password': PASSWORD,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        registro = self.assertRegistro(Acciones.USUARIO_CREAR, resp.data['id_usuario'])
        self.assertEqual(registro.detalle, {'rol': Roles.TRABAJADOR, 'contrato': None, 'estado': 'activo'})
        self.assertNotIn('password', resp.data)

    def test_crear_invalido_no_registra(self):
        resp = self.client.post('/api/usuarios/', {
            'rut': '12.345.678-9', 'nombres': 'Ana', 'apellidos': 'Soto', 'correo': 'ana@test.cl',
            'telefono': '912345678', 'id_rol': Roles.TRABAJADOR, 'password': PASSWORD,
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_editar_registra_solo_nombres_de_campos(self):
        resp = self.client.patch(self.url, {'nombres': 'Pedro', 'telefono': '987654321'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.USUARIO_EDITAR, self.trabajador.pk)
        self.assertEqual(registro.detalle, {'campos': ['nombres', 'telefono']})
        self.assertNotIn('Pedro', _texto_detalles())
        self.assertNotIn('987654321', _texto_detalles())
        self.assertEqual(self._registros().count(), 1)

    def test_editar_sin_cambios_no_registra(self):
        resp = self.client.patch(self.url, {'nombres': self.trabajador.nombres}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(self._registros().exists())

    # --- Desactivar / reactivar ---

    def test_desactivar_por_baja(self):
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        registro = self.assertRegistro(Acciones.USUARIO_DESACTIVAR, self.trabajador.pk)
        self.assertEqual(registro.detalle, {'via': 'baja'})
        # Una segunda baja no cambia nada y no registra.
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.assertEqual(self._registros().count(), 1)

    def test_desactivar_y_reactivar_por_edicion(self):
        self.client.patch(self.url, {'estado': 'inactivo'}, format='json')
        self.assertRegistro(Acciones.USUARIO_DESACTIVAR, self.trabajador.pk)
        self.client.patch(self.url, {'estado': 'activo'}, format='json')
        registro = self.assertRegistro(Acciones.USUARIO_REACTIVAR, self.trabajador.pk)
        self.assertEqual(registro.detalle, {'via': 'edicion'})
        self.assertFalse(self._registros(Acciones.USUARIO_EDITAR).exists())

    # --- Contrato ---

    def test_cambio_de_contrato(self):
        cppt = Contrato.objects.get(tipo='cppt')
        self.client.patch(self.url, {'id_contrato': cppt.pk}, format='json')
        registro = self.assertRegistro(Acciones.USUARIO_CONTRATO, self.trabajador.pk)
        self.assertEqual(registro.detalle, {'de': None, 'a': 'cppt'})

        eventual = Contrato.objects.get(tipo='eventual')
        self.client.patch(self.url, {'id_contrato': eventual.pk}, format='json')
        ultimo = self._registros(Acciones.USUARIO_CONTRATO).first()
        self.assertEqual(ultimo.detalle, {'de': 'cppt', 'a': 'eventual'})

    # --- Contraseña ---

    def test_password_por_edicion_registra_solo_el_hecho(self):
        resp = self.client.patch(self.url, {'password': NUEVA_PASSWORD}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.USUARIO_PASSWORD, self.trabajador.pk)
        self.assertEqual(registro.detalle, {'via': 'edicion'})
        self.assertFalse(self._registros(Acciones.USUARIO_EDITAR).exists())

    def test_password_reutilizada_no_registra(self):
        resp = self.client.patch(self.url, {'password': PASSWORD}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_restablecer_el_actor_es_el_propio_usuario(self):
        self.client.force_authenticate(None)
        token = crear_token_recuperacion(self.trabajador)
        resp = self.client.post('/api/restablecer-password/', {'token': token, 'password': NUEVA_PASSWORD}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.USUARIO_PASSWORD, self.trabajador.pk, actor=self.trabajador)
        self.assertEqual(registro.detalle, {'via': 'restablecer'})

    def test_restablecer_con_password_reutilizada_no_registra(self):
        self.client.force_authenticate(None)
        token = crear_token_recuperacion(self.trabajador)
        resp = self.client.post('/api/restablecer-password/', {'token': token, 'password': PASSWORD}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_ningun_registro_contiene_passwords_hashes_ni_tokens(self):
        self.client.patch(self.url, {'password': NUEVA_PASSWORD}, format='json')
        self.client.force_authenticate(None)
        token = crear_token_recuperacion(self.trabajador)
        self.client.post('/api/restablecer-password/', {'token': token, 'password': 'Muelle-Este-77x'}, format='json')
        self.trabajador.refresh_from_db()

        self.assertEqual(self._registros(Acciones.USUARIO_PASSWORD).count(), 2)
        texto = _texto_detalles()
        for sensible in (PASSWORD, NUEVA_PASSWORD, 'Muelle-Este-77x', token, self.trabajador.password, 'pbkdf2'):
            self.assertNotIn(sensible, texto)

    # --- Competencias ---

    def _put_competencias(self, datos):
        return self.client.put(f'{self.url}competencias/', datos, format='json')

    def test_competencias_registra_resumen_y_no_repite_sin_cambios(self):
        puesto = Puesto.objects.create(nombre_puesto='Puesto auditoría')
        tipo = TipoLicencia.objects.create(nombre_licencia='Z-AUD', descripcion='Prueba')
        hoy = timezone.localdate()
        datos = {
            'puestos': [puesto.pk],
            'licencias': [{'id_tipo_licencia': tipo.pk, 'fecha_emision': str(hoy),
                           'fecha_vencimiento': str(hoy + timedelta(days=30))}],
        }
        self.assertEqual(self._put_competencias(datos).status_code, 200)
        registro = self.assertRegistro(Acciones.USUARIO_COMPETENCIAS, self.trabajador.pk)
        self.assertEqual(registro.detalle['puestos']['agregados'], [puesto.pk])
        self.assertEqual(registro.detalle['licencias']['agregados'], [tipo.pk])
        self.assertEqual(registro.detalle['advertencias'], 0)

        # Mismo contenido: no hay cambios, no hay registro nuevo.
        self.assertEqual(self._put_competencias(datos).status_code, 200)
        self.assertEqual(self._registros().count(), 1)

        # Quitar todo queda como 'quitados'.
        self._put_competencias({'puestos': [], 'licencias': []})
        ultimo = self._registros(Acciones.USUARIO_COMPETENCIAS).first()
        self.assertEqual(ultimo.detalle['puestos']['quitados'], [puesto.pk])
        self.assertEqual(ultimo.detalle['licencias']['quitados'], [tipo.pk])

    def test_competencias_invalidas_no_registran(self):
        tipo = TipoLicencia.objects.create(nombre_licencia='Z-AUD2', descripcion='Prueba')
        hoy = timezone.localdate()
        resp = self._put_competencias({'licencias': [
            {'id_tipo_licencia': tipo.pk, 'fecha_emision': str(hoy), 'fecha_vencimiento': str(hoy)}]})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    # --- El serializer no guarda por su cuenta ---

    def test_serializer_no_guarda_sin_el_servicio(self):
        serializer = UsuarioSerializer(self.trabajador, data={'nombres': 'X'}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with self.assertRaises(NotImplementedError):
            serializer.save()


# --- API de lectura ---

URL_AUDITORIA = '/api/auditoria/'


def _local(dia, hora, minuto=0):
    return timezone.make_aware(datetime(dia.year, dia.month, dia.day, hora, minuto))


class AuditoriaApiTests(APITestCase):
    def setUp(self):
        self.admin = crear_usuario('admin@test.cl', '11111111-1', rol=Roles.ADMINISTRADOR)
        self.encargado = crear_usuario('enc@test.cl', '22222222-2', rol=Roles.PLANIFICADOR)
        self.trabajador = crear_usuario('trab@test.cl', '33333333-3')
        self.client.force_authenticate(self.encargado)

        self.dia1, self.dia2, self.dia3 = date(2026, 11, 10), date(2026, 11, 11), date(2026, 11, 12)
        # 23:30 hora de Chile ya es el día siguiente en UTC: prueba que el rango usa hora local.
        self.r1 = self._registro(self.encargado, Acciones.MALLA_PUBLICAR, Entidades.MALLA, 5, _local(self.dia1, 23, 30))
        self.r2 = self._registro(self.encargado, Acciones.ASIGNACION_MOVER, Entidades.ASIGNACION, 7, _local(self.dia2, 0, 15))
        self.r3 = self._registro(self.admin, Acciones.ASIGNACION_ASIGNAR, Entidades.ASIGNACION, 8, _local(self.dia2, 12))
        self.r4 = self._registro(self.trabajador, Acciones.INASISTENCIA_CREAR, Entidades.INASISTENCIA, 3, _local(self.dia3, 9))

    def _registro(self, actor, accion, entidad, id_entidad, fecha):
        registro = registrar(actor, accion, entidad, id_entidad, {'n': id_entidad})
        RegistroAuditoria.objects.filter(pk=registro.pk).update(fecha=fecha)
        return registro

    def _ids(self, **params):
        resp = self.client.get(URL_AUDITORIA, params)
        self.assertEqual(resp.status_code, 200, resp.data)
        return [r['id_registro'] for r in resp.data['results']]

    # --- Listado ---

    def test_lista_del_mas_reciente_al_mas_antiguo_con_actor_y_etiquetas(self):
        resp = self.client.get(URL_AUDITORIA)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r['id_registro'] for r in resp.data['results']],
                         [self.r4.pk, self.r3.pk, self.r2.pk, self.r1.pk])
        primero = resp.data['results'][-1]
        self.assertEqual(primero['accion'], Acciones.MALLA_PUBLICAR)
        self.assertEqual(primero['accion_etiqueta'], 'Publicar malla')
        self.assertEqual(primero['entidad_etiqueta'], 'Malla')
        self.assertEqual(primero['actor'], {
            'id': self.encargado.pk, 'nombre': 'Juan Pérez', 'rol': 'Encargado de Planificacion'})
        self.assertEqual(primero['detalle'], {'n': 5})

    def test_paginacion_de_50_con_metadatos(self):
        for i in range(52):
            registrar(self.admin, Acciones.MALLA_INICIAR, Entidades.MALLA, 100 + i, {})
        resp = self.client.get(URL_AUDITORIA)
        self.assertEqual(resp.data['count'], 56)
        self.assertEqual(len(resp.data['results']), 50)
        self.assertEqual(resp.data['total_paginas'], 2)
        self.assertEqual(resp.data['pagina'], 1)
        resp = self.client.get(URL_AUDITORIA, {'page': 2})
        self.assertEqual(len(resp.data['results']), 6)
        self.assertEqual(resp.data['pagina'], 2)

    # --- Filtros ---

    def test_rango_de_fechas_inclusivo_en_hora_local(self):
        self.assertEqual(self._ids(desde=self.dia1, hasta=self.dia1), [self.r1.pk])
        self.assertEqual(self._ids(desde=self.dia2, hasta=self.dia2), [self.r3.pk, self.r2.pk])
        self.assertEqual(self._ids(desde=self.dia2), [self.r4.pk, self.r3.pk, self.r2.pk])
        self.assertEqual(self._ids(hasta=self.dia2), [self.r3.pk, self.r2.pk, self.r1.pk])

    def test_filtro_por_actor(self):
        self.assertEqual(self._ids(actor=self.encargado.pk), [self.r2.pk, self.r1.pk])
        self.assertEqual(self._ids(actor=self.trabajador.pk), [self.r4.pk])

    def test_filtro_por_accion_exacta_y_por_prefijo(self):
        self.assertEqual(self._ids(accion=Acciones.ASIGNACION_MOVER), [self.r2.pk])
        self.assertEqual(self._ids(accion='asignacion'), [self.r3.pk, self.r2.pk])

    def test_filtro_por_entidad_e_id(self):
        self.assertEqual(self._ids(entidad='asignacion', id_entidad=8), [self.r3.pk])

    def test_filtros_combinados(self):
        self.assertEqual(self._ids(actor=self.encargado.pk, accion='asignacion', desde=self.dia2), [self.r2.pk])
        self.assertEqual(self._ids(actor=self.admin.pk, desde=self.dia3), [])

    def test_filtros_invalidos_responden_400(self):
        casos = {
            'fecha mal formada': {'desde': '10-11-2026'},
            'rango invertido': {'desde': self.dia3, 'hasta': self.dia1},
            'actor no numérico': {'actor': 'abc'},
            'acción desconocida': {'accion': 'borrar.todo'},
            'entidad desconocida': {'entidad': 'contrato'},
        }
        for caso, params in casos.items():
            with self.subTest(caso=caso):
                self.assertEqual(self.client.get(URL_AUDITORIA, params).status_code, 400)

    # --- Permisos ---

    def test_permisos(self):
        for usuario, esperado in ((self.admin, 200), (self.encargado, 200), (self.trabajador, 403)):
            with self.subTest(rol=usuario.id_rol_id):
                self.client.force_authenticate(usuario)
                self.assertEqual(self.client.get(URL_AUDITORIA).status_code, esperado)
                self.assertEqual(self.client.get(f'{URL_AUDITORIA}acciones/').status_code, esperado)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(URL_AUDITORIA).status_code, 401)

    def test_es_solo_lectura(self):
        for metodo in ('post', 'put', 'patch', 'delete'):
            with self.subTest(metodo=metodo):
                self.assertEqual(getattr(self.client, metodo)(URL_AUDITORIA, {}, format='json').status_code, 405)
        self.assertEqual(RegistroAuditoria.objects.count(), 4)

    def test_catalogo_de_acciones(self):
        resp = self.client.get(f'{URL_AUDITORIA}acciones/')
        valores = [a['valor'] for a in resp.data['acciones']]
        self.assertIn(Acciones.INASISTENCIA_CREAR, valores)
        self.assertEqual(len(valores), len(set(valores)))
        self.assertIn({'valor': 'malla', 'etiqueta': 'Malla'}, resp.data['entidades'])


class AuditoriaFaenasTests(_BaseAuditoria, APITestCase):
    """Detalle de cada acción de faenas y puestos (también en mallas publicadas)."""

    def setUp(self):
        self._preparar_api()
        self.malla = self._malla(self.futura, publicada=True)
        self.area, _ = Area.objects.get_or_create(nombre_area='Patio auditoría')

    def _faena(self, nombre='Terminal 1', **extra):
        return faena_de(self.malla, self.segundo, nombre, **extra)

    def test_copiar_faenas_registra_origen_y_conteos(self):
        anterior = self._malla(self.futura - timedelta(days=1))
        faena = faena_de(anterior, self.primero, 'Buque')
        turno_de(anterior, self.primero, self.puesto, faena=faena)
        turno_de(anterior, self.primero, Puesto.objects.create(nombre_puesto='Tarjador auditoría'), faena=faena)
        destino = self._malla(self.futura + timedelta(days=1))
        resp = self.client.post(
            f'/api/mallas/{destino.pk}/copiar-faenas/', {'fecha_origen': anterior.fecha.isoformat()}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.MALLA_COPIAR_FAENAS, Entidades.MALLA, destino.pk)
        self.assertEqual(registro.detalle, {
            'fecha': destino.fecha.isoformat(), 'malla_origen': anterior.pk,
            'fecha_origen': anterior.fecha.isoformat(), 'faenas': 1, 'puestos': 2,
        })
        # La copia no deja registros sueltos de cada faena o puesto creado.
        self.assertFalse(self._registros(Acciones.FAENA_CREAR).exists())
        self.assertFalse(self._registros(Acciones.TURNO_AGREGAR).exists())

    def test_copia_rechazada_no_registra(self):
        # self.malla ya tiene una faena: la copia se rechaza.
        self._faena()
        anterior = self._malla(self.futura - timedelta(days=1))
        turno_de(anterior, self.primero, self.puesto, faena=faena_de(anterior, self.primero, 'Buque'))
        resp = self.client.post(
            f'/api/mallas/{self.malla.pk}/copiar-faenas/', {'fecha_origen': anterior.fecha.isoformat()},
            format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros(Acciones.MALLA_COPIAR_FAENAS).exists())

    def test_crear_faena(self):
        resp = self.client.post('/api/faenas/', {
            'id_malla': self.malla.pk, 'id_bloque': self.segundo.pk,
            'nombre': '  Buque   María ', 'id_area': self.area.pk,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        registro = self.assertRegistro(Acciones.FAENA_CREAR, Entidades.FAENA, resp.data['id_faena'])
        self.assertEqual(registro.detalle, {
            'malla': self.malla.pk, 'bloque': self.segundo.pk, 'nombre': 'Buque María', 'area': self.area.pk,
        })

    def test_crear_faena_repetida_no_registra(self):
        self._faena('Buque María')
        resp = self.client.post('/api/faenas/', {
            'id_malla': self.malla.pk, 'id_bloque': self.segundo.pk, 'nombre': 'BUQUE MARÍA',
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_editar_faena_registra_antes_y_despues(self):
        faena = self._faena()
        resp = self.client.patch(f'/api/faenas/{faena.pk}/', {
            'nombre': 'Terminal 2', 'id_area': self.area.pk,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.FAENA_RENOMBRAR, Entidades.FAENA, faena.pk)
        self.assertEqual(registro.detalle, {
            'malla': self.malla.pk, 'bloque': self.segundo.pk,
            'de': {'nombre': 'Terminal 1', 'area': None},
            'a': {'nombre': 'Terminal 2', 'area': self.area.pk},
        })

    def test_editar_sin_cambios_no_registra(self):
        faena = self._faena()
        resp = self.client.patch(f'/api/faenas/{faena.pk}/', {'nombre': 'Terminal 1'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(self._registros().exists())

    def test_reordenar_faena(self):
        self._faena('Primera', orden=1)
        segunda = self._faena('Segunda', orden=2)
        resp = self.client.post(f'/api/faenas/{segunda.pk}/mover/', {'sentido': -1}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.FAENA_REORDENAR, Entidades.FAENA, segunda.pk)
        self.assertEqual(registro.detalle, {
            'malla': self.malla.pk, 'bloque': self.segundo.pk, 'nombre': 'Segunda', 'posicion': 1,
        })

    def test_eliminar_faena_registra_sus_puestos(self):
        faena = self._faena(area=self.area)
        turno_de(self.malla, self.segundo, self.puesto, faena=faena, cupos=3)
        id_faena = faena.pk
        resp = self.client.delete(f'/api/faenas/{id_faena}/')
        self.assertEqual(resp.status_code, 204)
        registro = self.assertRegistro(Acciones.FAENA_ELIMINAR, Entidades.FAENA, id_faena)
        self.assertEqual(registro.detalle, {
            'malla': self.malla.pk, 'bloque': self.segundo.pk, 'nombre': 'Terminal 1', 'area': self.area.pk,
            'puestos': [{'puesto': self.puesto.pk, 'cupos': 3}],
        })
        self.assertFalse(Faena.objects.filter(pk=id_faena).exists())

    def test_eliminar_bloqueado_no_registra(self):
        faena = self._faena()
        turno = turno_de(self.malla, self.segundo, self.puesto, faena=faena)
        Asignacion.objects.create(id_turno=turno, id_usuario=self._trabajador())
        resp = self.client.delete(f'/api/faenas/{faena.pk}/')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(self._registros().exists())

    def test_agregar_puesto(self):
        faena = self._faena()
        resp = self.client.post('/api/turnos/', {
            'id_faena': faena.pk, 'id_puesto': self.puesto.pk, 'cupos': 4,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        registro = self.assertRegistro(Acciones.TURNO_AGREGAR, Entidades.TURNO, resp.data['id_turno'])
        self.assertEqual(registro.detalle, {
            'malla': self.malla.pk, 'bloque': self.segundo.pk, 'faena': faena.pk,
            'puesto': self.puesto.pk, 'cupos': 4,
        })

    def test_cambiar_cupos_registra_de_y_a(self):
        faena = self._faena()
        turno = turno_de(self.malla, self.segundo, self.puesto, faena=faena, cupos=2)
        resp = self.client.patch(f'/api/turnos/{turno.pk}/', {'cupos': 5}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        registro = self.assertRegistro(Acciones.TURNO_CUPOS, Entidades.TURNO, turno.pk)
        self.assertEqual(registro.detalle, {
            'malla': self.malla.pk, 'bloque': self.segundo.pk, 'faena': faena.pk,
            'puesto': self.puesto.pk, 'cupos': 5, 'de': 2, 'a': 5,
        })

    def test_quitar_puesto(self):
        faena = self._faena()
        turno = turno_de(self.malla, self.segundo, self.puesto, faena=faena, cupos=2)
        id_turno = turno.pk
        resp = self.client.delete(f'/api/turnos/{id_turno}/')
        self.assertEqual(resp.status_code, 204)
        registro = self.assertRegistro(Acciones.TURNO_QUITAR, Entidades.TURNO, id_turno)
        self.assertEqual(registro.detalle, {
            'malla': self.malla.pk, 'bloque': self.segundo.pk, 'faena': faena.pk,
            'puesto': self.puesto.pk, 'cupos': 2,
        })
        self.assertFalse(Turno.objects.filter(pk=id_turno).exists())

    def test_etiquetas_de_las_acciones_nuevas(self):
        etiquetas = dict(RegistroAuditoria._meta.get_field('accion').choices)
        for accion in (
            Acciones.FAENA_CREAR, Acciones.FAENA_RENOMBRAR, Acciones.FAENA_REORDENAR, Acciones.FAENA_ELIMINAR,
            Acciones.TURNO_AGREGAR, Acciones.TURNO_CUPOS, Acciones.TURNO_QUITAR,
        ):
            self.assertIn(accion, etiquetas)
        self.assertIn(Entidades.FAENA, dict(RegistroAuditoria._meta.get_field('entidad').choices))
