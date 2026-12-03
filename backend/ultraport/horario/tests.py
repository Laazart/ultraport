import importlib
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from usuarios.models import Puesto, Rol, Usuario
from usuarios.permissions import Roles
from .models import Asignacion, BloqueTurno, Malla, NotificacionInasistencia, Turno
from .serializers import MENSAJE_ADJUNTO_OBLIGATORIO
from .fabricas_test import turno_de

URL = '/api/inasistencias/'
MIS_AVISOS_URL = '/api/inasistencias/mis-avisos/'


def _adjunto(nombre='licencia.pdf'):
    return SimpleUploadedFile(nombre, b'%PDF-1.4', content_type='application/pdf')


@override_settings(MEDIA_ROOT='test_media')
class NotificacionInasistenciaTests(APITestCase):
    def setUp(self):
        rol_trabajador = Rol.objects.get(pk=Roles.TRABAJADOR)
        rol_encargado = Rol.objects.get(pk=Roles.PLANIFICADOR)
        self.trabajador = Usuario.objects.create_user(
            'trabajador@test.cl', '11111111-1', 'Juan', 'Pérez', 'clave-segura-123',
            id_rol=rol_trabajador, telefono='912345678')
        self.otro = Usuario.objects.create_user(
            'otro@test.cl', '22222222-2', 'Ana', 'Soto', 'clave-segura-123', id_rol=rol_trabajador)
        self.encargado = Usuario.objects.create_user(
            'encargado@test.cl', '33333333-3', 'Luis', 'Rojas', 'clave-segura-123', id_rol=rol_encargado)

    def _crear(self, usuario, **extra):
        return NotificacionInasistencia.objects.create(
            id_usuario=usuario, motivo='Licencia', fecha_inicio='2026-10-20', **extra)

    def test_trabajador_crea_aviso_en_estado_pendiente(self):
        self.client.force_authenticate(self.trabajador)
        resp = self.client.post(MIS_AVISOS_URL, {
            'motivo': 'Enfermedad', 'fecha_inicio': '2026-10-20', 'fecha_fin': '2026-10-22',
            'estado': 'aprobado', 'url_adjunto': _adjunto(),
        }, format='multipart')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['estado'], 'pendiente')
        self.assertEqual(resp.data['id_usuario'], self.trabajador.id_usuario)

    def test_crear_con_adjunto(self):
        self.client.force_authenticate(self.trabajador)
        resp = self.client.post(MIS_AVISOS_URL, {
            'motivo': 'Licencia médica', 'fecha_inicio': '2026-10-20', 'url_adjunto': _adjunto(),
        }, format='multipart')
        self.assertEqual(resp.status_code, 201)
        self.assertIn('/media/horario/inasistencias/', resp.data['url_adjunto'])

    def test_rechaza_adjunto_no_permitido(self):
        self.client.force_authenticate(self.trabajador)
        archivo = SimpleUploadedFile('virus.exe', b'MZ', content_type='application/octet-stream')
        resp = self.client.post(MIS_AVISOS_URL, {
            'motivo': 'x', 'fecha_inicio': '2026-10-20', 'url_adjunto': archivo,
        }, format='multipart')
        self.assertEqual(resp.status_code, 400)

    def test_campos_obligatorios(self):
        self.client.force_authenticate(self.trabajador)
        resp = self.client.post(MIS_AVISOS_URL, {}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('motivo', resp.data)
        self.assertIn('fecha_inicio', resp.data)
        self.assertIn('url_adjunto', resp.data)

    def test_adjunto_obligatorio(self):
        self.client.force_authenticate(self.trabajador)
        for formato in ('multipart', 'json'):
            with self.subTest(formato=formato):
                resp = self.client.post(MIS_AVISOS_URL, {
                    'motivo': 'Enfermedad', 'fecha_inicio': '2026-10-20',
                }, format=formato)
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.data['url_adjunto'], [MENSAJE_ADJUNTO_OBLIGATORIO])
        self.assertFalse(NotificacionInasistencia.objects.exists())

    def test_usuario_sale_del_token_y_no_del_body(self):
        self.client.force_authenticate(self.trabajador)
        resp = self.client.post(MIS_AVISOS_URL, {
            'motivo': 'Enfermedad', 'fecha_inicio': '2026-10-20', 'url_adjunto': _adjunto(),
            'id_usuario': self.otro.id_usuario,
        }, format='multipart')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['id_usuario'], self.trabajador.id_usuario)
        self.assertEqual(resp.data['usuario']['rut'], self.trabajador.rut)

    def test_fecha_fin_anterior_a_inicio(self):
        self.client.force_authenticate(self.trabajador)
        resp = self.client.post(MIS_AVISOS_URL, {
            'motivo': 'x', 'fecha_inicio': '2026-10-20', 'fecha_fin': '2026-10-19',
            'url_adjunto': _adjunto(),
        }, format='multipart')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('fecha_fin', resp.data)

    def test_requiere_autenticacion(self):
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.assertEqual(self.client.get(MIS_AVISOS_URL).status_code, 401)

    def test_trabajador_solo_ve_sus_avisos(self):
        self._crear(self.trabajador)
        self._crear(self.otro)
        self.client.force_authenticate(self.trabajador)
        resp = self.client.get(MIS_AVISOS_URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)

    def test_trabajador_no_ve_todos_los_avisos(self):
        self.client.force_authenticate(self.trabajador)
        self.assertEqual(self.client.get(URL).status_code, 403)

    def test_encargado_ve_todos_y_filtra_por_estado(self):
        self._crear(self.trabajador)
        self._crear(self.otro, estado='aprobado')
        self.client.force_authenticate(self.encargado)
        self.assertEqual(len(self.client.get(URL).data), 2)
        aprobados = self.client.get(URL, {'estado': 'aprobado'}).data
        self.assertEqual(len(aprobados), 1)
        pendiente = self.client.get(URL, {'estado': 'pendiente'}).data[0]
        self.assertEqual(pendiente['usuario']['telefono'], '912345678')

    def test_encargado_no_usa_mis_avisos(self):
        self.client.force_authenticate(self.encargado)
        self.assertEqual(self.client.get(MIS_AVISOS_URL).status_code, 403)
        resp = self.client.post(MIS_AVISOS_URL, {'motivo': 'x', 'fecha_inicio': '2026-10-20'}, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_encargado_cambia_estado_y_puede_revertirlo(self):
        aviso = self._crear(self.trabajador)
        self.client.force_authenticate(self.encargado)
        url = f'{URL}{aviso.id_notificacion}/estado/'
        for estado in ('aprobado', 'rechazado', 'pendiente'):
            resp = self.client.patch(url, {'estado': estado}, format='json')
            self.assertEqual(resp.status_code, 200)
            aviso.refresh_from_db()
            self.assertEqual(aviso.estado, estado)

    def test_estado_invalido(self):
        aviso = self._crear(self.trabajador)
        self.client.force_authenticate(self.encargado)
        resp = self.client.patch(f'{URL}{aviso.id_notificacion}/estado/', {'estado': 'otro'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_trabajador_no_puede_cambiar_estado(self):
        aviso = self._crear(self.trabajador)
        self.client.force_authenticate(self.trabajador)
        resp = self.client.patch(f'{URL}{aviso.id_notificacion}/estado/', {'estado': 'aprobado'}, format='json')
        self.assertEqual(resp.status_code, 403)


@override_settings(MEDIA_ROOT='test_media')
class AvisosPorTurnoApiTests(APITestCase):
    """El aviso indica qué turnos falta; sin turnos = todo el día."""

    def setUp(self):
        rol_trabajador = Rol.objects.get(pk=Roles.TRABAJADOR)
        self.trabajador = Usuario.objects.create_user(
            'turnos@test.cl', '44444444-4', 'Juan', 'Pérez', 'clave-segura-123', id_rol=rol_trabajador)
        self.otro = Usuario.objects.create_user(
            'turnos-otro@test.cl', '55555555-5', 'Ana', 'Soto', 'clave-segura-123', id_rol=rol_trabajador)
        self.encargado = Usuario.objects.create_user(
            'turnos-enc@test.cl', '66666666-6', 'Luis', 'Rojas', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR))
        self.primero, self.segundo, self.tercero = (
            BloqueTurno.objects.get(orden_secuencia=n) for n in (1, 2, 3)
        )
        self.puesto = Puesto.objects.create(nombre_puesto='Puesto avisos por turno')

    def _enviar(self, **extra):
        self.client.force_authenticate(self.trabajador)
        datos = {'motivo': 'Trámite', 'fecha_inicio': '2026-12-10', 'url_adjunto': _adjunto(), **extra}
        return self.client.post(MIS_AVISOS_URL, datos, format='multipart')

    def test_crea_con_turnos_por_multipart(self):
        resp = self._enviar(bloques=[self.tercero.pk, self.primero.pk])
        self.assertEqual(resp.status_code, 201)
        self.assertFalse(resp.data['todo_el_dia'])
        self.assertEqual([t['orden_secuencia'] for t in resp.data['turnos']], [1, 3])
        self.assertEqual(resp.data['turnos'][0]['nombre'], '1° turno')
        self.assertEqual(resp.data['turnos'][1]['horario'], '23:00 – 06:30 (+1 día)')
        aviso = NotificacionInasistencia.objects.get(pk=resp.data['id_notificacion'])
        self.assertEqual(set(aviso.bloques.values_list('orden_secuencia', flat=True)), {1, 3})

    def test_sin_turnos_es_todo_el_dia(self):
        resp = self._enviar()
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.data['todo_el_dia'])
        self.assertEqual(resp.data['turnos'], [])

    def test_turno_inexistente_responde_400(self):
        resp = self._enviar(bloques=[999])
        self.assertEqual(resp.status_code, 400)
        self.assertIn('bloques', resp.data)
        self.assertFalse(NotificacionInasistencia.objects.exists())

    def test_aviso_antiguo_se_lista_como_todo_el_dia(self):
        NotificacionInasistencia.objects.create(
            id_usuario=self.trabajador, motivo='Licencia', fecha_inicio='2026-10-20')
        self.client.force_authenticate(self.encargado)
        aviso = self.client.get(URL).data[0]
        self.assertTrue(aviso['todo_el_dia'])
        self.assertEqual(aviso['turnos'], [])

    # --- conflictos al aprobar ---

    def _asignado(self, fecha, bloque, usuario=None, publicada=True):
        estado = Malla.Estados.PUBLICADA if publicada else Malla.Estados.BORRADOR
        malla, _ = Malla.objects.get_or_create(fecha=fecha, defaults={'estado': estado})
        turno = turno_de(malla, bloque, self.puesto, cupos=2)
        return Asignacion.objects.create(
            id_turno=turno, id_usuario=usuario or self.trabajador,
            estado=Asignacion.Estados.CONFIRMADO if publicada else Asignacion.Estados.BORRADOR,
        )

    def _aviso(self, inicio, fin=None, bloques=()):
        aviso = NotificacionInasistencia.objects.create(
            id_usuario=self.trabajador, motivo='Dato privado de salud',
            fecha_inicio=inicio, fecha_fin=fin)
        aviso.bloques.set(bloques)
        return aviso

    def _cambiar(self, aviso, estado):
        self.client.force_authenticate(self.encargado)
        return self.client.patch(f'{URL}{aviso.pk}/estado/', {'estado': estado}, format='json')

    def test_aprobar_con_conflicto_devuelve_lista(self):
        dia1, dia2 = date(2026, 12, 10), date(2026, 12, 11)
        en_publicada = self._asignado(dia1, self.segundo)
        en_borrador = self._asignado(dia2, self.segundo, publicada=False)
        self._asignado(dia1, self.tercero)                       # turno que no está en el aviso
        self._asignado(date(2026, 12, 12), self.segundo)          # fuera del rango
        self._asignado(dia1, self.segundo, usuario=self.otro)     # otro trabajador
        reemplazado = self._asignado(date(2026, 12, 10), self.primero)
        reemplazado.estado = Asignacion.Estados.REEMPLAZADO      # ya no está activa
        reemplazado.save()
        aviso = self._aviso(dia1, dia2, bloques=[self.segundo, self.primero])

        resp = self._cambiar(aviso, 'aprobado')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['estado'], 'aprobado')
        conflictos = resp.data['conflictos']
        self.assertEqual([c['id_asignacion'] for c in conflictos],
                         [en_publicada.pk, en_borrador.pk])
        self.assertEqual(conflictos[0]['fecha'], dia1)
        self.assertEqual(conflictos[0]['orden_turno'], 2)
        self.assertEqual(conflictos[0]['turno'], '2° turno')
        self.assertEqual(conflictos[0]['puesto'], self.puesto.nombre_puesto)
        self.assertEqual(conflictos[0]['faena'], en_publicada.id_turno.id_faena.nombre)
        self.assertEqual([c['estado_malla'] for c in conflictos], ['publicada', 'borrador'])
        for c in conflictos:
            self.assertNotIn('motivo', c)
        # La aprobación no se bloquea y las asignaciones no se tocan.
        en_publicada.refresh_from_db()
        self.assertEqual(en_publicada.estado, Asignacion.Estados.CONFIRMADO)

    def test_aprobar_aviso_de_todo_el_dia_incluye_todos_sus_turnos(self):
        dia = date(2026, 12, 10)
        noche = self._asignado(dia, self.tercero)
        self._asignado(date(2026, 12, 9), self.tercero)  # noche anterior: no es del día del aviso
        resp = self._cambiar(self._aviso(dia), 'aprobado')
        self.assertEqual([c['id_asignacion'] for c in resp.data['conflictos']], [noche.pk])

    def test_aprobar_sin_conflictos_devuelve_lista_vacia(self):
        self._asignado(date(2026, 12, 10), self.primero)
        resp = self._cambiar(self._aviso(date(2026, 12, 10), bloques=[self.tercero]), 'aprobado')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['conflictos'], [])

    def test_rechazar_no_calcula_conflictos(self):
        self._asignado(date(2026, 12, 10), self.primero)
        resp = self._cambiar(self._aviso(date(2026, 12, 10)), 'rechazado')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['conflictos'], [])


class GuardaMigracionIdTurnoTests(SimpleTestCase):
    """La migración 0005 no elimina id_turno si algún aviso tiene un valor."""

    class _Avisos:
        def __init__(self, ids):
            self.ids = ids

        def filter(self, **_):
            return self

        def values_list(self, *_, **__):
            return self.ids

    def setUp(self):
        self.migracion = importlib.import_module('horario.migrations.0005_inasistencia_bloques')

    def test_sin_valores_continua(self):
        self.migracion.verificar_id_turno_vacio(self._Avisos([]))

    def test_con_valores_detiene_la_migracion(self):
        with self.assertRaises(self.migracion.IdTurnoConDatos) as ctx:
            self.migracion.verificar_id_turno_vacio(self._Avisos([7]))
        self.assertIn('[7]', str(ctx.exception))
