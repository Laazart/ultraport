"""CU-7: edición de mallas publicadas, cupos como referencia, mover, candidatos y autocompletar."""
from collections import Counter
from datetime import date, timedelta
from itertools import count

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from usuarios.models import (
    Contrato, Puesto, Rol, TipoLicencia, Usuario, UsuarioLicencia, UsuarioPuesto,
)
from usuarios.permissions import Roles
from usuarios.tests import contrato_de_tipo
from usuarios.validar_rut import calcular_digito_verificador
from .models import Asignacion, BloqueTurno, Faena, Malla, NotificacionInasistencia, Turno
from .fabricas_test import turno_de
from .reglas import avisos_que_cubren, coberturas_por_estado, cubre
from .serializers import TurnoSerializer
from .services import (
    asignar_usuario, autocompletar_malla, mover_asignacion, publicar_malla, quitar_asignacion,
)

LUNES = date(2026, 11, 16)
MSG_DESCANSO = 'descanso mínimo'
MSG_INASISTENCIA = 'inasistencia aprobada'
MSG_CONSECUTIVAS = 'noche(s) seguida(s)'
MSG_LICENCIA = 'licencia vigente'

_ruts = count(70000000)
_apellidos = count(1)


def _rut_valido():
    cuerpo = str(next(_ruts))
    return f'{cuerpo}-{calcular_digito_verificador(cuerpo)}'


def _dia(n):
    return LUNES + timedelta(days=n)


class _BaseMalla:
    """Helpers compartidos por los tests de servicios y de API."""

    def _preparar(self):
        self.primero = BloqueTurno.objects.get(orden_secuencia=1)
        self.segundo = BloqueTurno.objects.get(orden_secuencia=2)
        self.tercero = BloqueTurno.objects.get(orden_secuencia=3)
        self.puesto = Puesto.objects.create(nombre_puesto='Puesto prueba CU-7')
        self.rol_trabajador = Rol.objects.get(pk=Roles.TRABAJADOR)
        # Quien ejecuta las acciones (queda como actor en la auditoría).
        self.actor = Usuario.objects.create_user(
            f'actor-{next(_apellidos)}@test.cl', _rut_valido(), 'Ana', 'Encargada',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.eventual = self._contrato('eventual', semana=None, consecutivas=None)
        self.bono = self._contrato('bono_turno', semana=2, consecutivas=1, extra=False)

    def _contrato(self, tipo, semana, consecutivas, extra=True):
        return contrato_de_tipo(
            tipo, permite_horas_extra=extra,
            max_noches_semana=semana, max_noches_consecutivas=consecutivas,
        )

    def _trabajador(self, contrato=None, con_puesto=True):
        rut = _rut_valido()
        usuario = Usuario.objects.create_user(
            f'{rut}@test.cl', rut, 'Juan', f'Apellido{next(_apellidos):03d}', 'clave-segura-123',
            id_rol=self.rol_trabajador, id_contrato=contrato or self.eventual,
        )
        if con_puesto:
            UsuarioPuesto.objects.create(id_usuario=usuario, id_puesto=self.puesto)
        return usuario

    def _malla(self, fecha, publicada=False):
        estado = Malla.Estados.PUBLICADA if publicada else Malla.Estados.BORRADOR
        malla, _ = Malla.objects.get_or_create(fecha=fecha, defaults={'estado': estado})
        return malla

    def _turno(self, malla, bloque, cupos=2, **extra):
        return turno_de(malla, bloque, self.puesto, cupos=cupos, **extra)

    def _asignacion(self, turno, usuario, estado=Asignacion.Estados.BORRADOR):
        return Asignacion.objects.create(id_turno=turno, id_usuario=usuario, estado=estado)

    def _inasistencia(self, usuario, inicio, fin=None, estado=NotificacionInasistencia.APROBADO, bloques=()):
        aviso = NotificacionInasistencia.objects.create(
            id_usuario=usuario, motivo='Licencia médica', fecha_inicio=inicio,
            fecha_fin=fin, estado=estado,
        )
        aviso.bloques.set(bloques)
        return aviso

    def _activas(self, **filtros):
        return Asignacion.objects.filter(estado__in=['borrador', 'confirmado'], **filtros)

    def assertErrorCon(self, ctx, fragmento):
        texto = str(ctx.exception.detail)
        self.assertIn(fragmento, texto)


class AsignarYQuitarTests(_BaseMalla, TestCase):
    def setUp(self):
        self._preparar()

    def test_asignar_en_malla_publicada_queda_confirmado(self):
        turno = self._turno(self._malla(_dia(0), publicada=True), self.primero)
        asignacion = asignar_usuario(turno, self._trabajador(), actor=self.actor)
        self.assertEqual(asignacion.estado, Asignacion.Estados.CONFIRMADO)

    def test_asignar_en_borrador_queda_borrador(self):
        turno = self._turno(self._malla(_dia(0)), self.primero)
        asignacion = asignar_usuario(turno, self._trabajador(), actor=self.actor)
        self.assertEqual(asignacion.estado, Asignacion.Estados.BORRADOR)

    def test_asignar_sobre_el_cupo_se_permite(self):
        turno = self._turno(self._malla(_dia(0)), self.primero, cupos=1)
        asignar_usuario(turno, self._trabajador(), actor=self.actor)
        asignar_usuario(turno, self._trabajador(), actor=self.actor)
        self.assertEqual(self._activas(id_turno=turno).count(), 2)

    def test_asignar_sigue_validando_descanso(self):
        t = self._trabajador()
        self._asignacion(self._turno(self._malla(_dia(0)), self.tercero), t)
        turno = self._turno(self._malla(_dia(1)), self.primero)
        with self.assertRaises(ValidationError) as ctx:
            asignar_usuario(turno, t, actor=self.actor)
        self.assertErrorCon(ctx, MSG_DESCANSO)

    def test_quitar_en_borrador_elimina(self):
        turno = self._turno(self._malla(_dia(0)), self.primero)
        a = self._asignacion(turno, self._trabajador())
        quitar_asignacion(a, actor=self.actor)
        self.assertFalse(Asignacion.objects.filter(pk=a.pk).exists())

    def test_quitar_en_publicada_queda_reemplazado_y_sale_de_la_grilla(self):
        turno = self._turno(self._malla(_dia(0), publicada=True), self.primero)
        a = self._asignacion(turno, self._trabajador(), Asignacion.Estados.CONFIRMADO)
        quitar_asignacion(a, actor=self.actor)
        a.refresh_from_db()
        self.assertEqual(a.estado, Asignacion.Estados.REEMPLAZADO)
        self.assertEqual(TurnoSerializer(turno).data['asignaciones'], [])


class MoverTests(_BaseMalla, TestCase):
    def setUp(self):
        self._preparar()

    def test_mover_en_publicada_deja_historial(self):
        malla = self._malla(_dia(0), publicada=True)
        origen = self._turno(malla, self.primero)
        destino = self._turno(malla, self.tercero)
        t = self._trabajador()
        a = self._asignacion(origen, t, Asignacion.Estados.CONFIRMADO)

        nueva = mover_asignacion(a, destino, actor=self.actor)

        a.refresh_from_db()
        self.assertEqual(a.estado, Asignacion.Estados.REEMPLAZADO)
        self.assertEqual(a.id_turno, origen)
        self.assertNotEqual(nueva.pk, a.pk)
        self.assertEqual(nueva.id_turno, destino)
        self.assertEqual(nueva.estado, Asignacion.Estados.CONFIRMADO)

    def test_mover_en_borrador_cambia_turno_sin_crear_filas(self):
        malla = self._malla(_dia(0))
        origen = self._turno(malla, self.primero)
        destino = self._turno(malla, self.tercero)
        a = self._asignacion(origen, self._trabajador())

        resultado = mover_asignacion(a, destino, actor=self.actor)

        self.assertEqual(resultado.pk, a.pk)
        self.assertEqual(resultado.id_turno, destino)
        self.assertEqual(Asignacion.objects.count(), 1)

    def test_mover_primero_a_segundo_mismo_dia_excluye_el_origen(self):
        # Sin excluir el origen habría 0 h de descanso entre 15:30 y 15:30.
        malla = self._malla(_dia(0))
        origen = self._turno(malla, self.primero)
        destino = self._turno(malla, self.segundo)
        a = self._asignacion(origen, self._trabajador())
        self.assertEqual(mover_asignacion(a, destino, actor=self.actor).id_turno, destino)

    def test_mover_respeta_descanso(self):
        t = self._trabajador()
        self._asignacion(self._turno(self._malla(_dia(-1)), self.tercero), t)
        malla = self._malla(_dia(0))
        a = self._asignacion(self._turno(malla, self.segundo), t)
        destino = self._turno(malla, self.primero)
        with self.assertRaises(ValidationError) as ctx:
            mover_asignacion(a, destino, actor=self.actor)
        self.assertErrorCon(ctx, MSG_DESCANSO)

    def test_mover_respeta_inasistencia(self):
        t = self._trabajador()
        malla = self._malla(_dia(0))
        a = self._asignacion(self._turno(malla, self.primero), t)
        # Aviso solo para el 3° turno: no afecta su turno actual, pero impide moverlo ahí.
        self._inasistencia(t, _dia(0), bloques=[self.tercero])
        with self.assertRaises(ValidationError) as ctx:
            mover_asignacion(a, self._turno(malla, self.tercero), actor=self.actor)
        self.assertErrorCon(ctx, MSG_INASISTENCIA)

    def test_mover_a_otra_malla_rechazado(self):
        a = self._asignacion(self._turno(self._malla(_dia(0)), self.primero), self._trabajador())
        otra = self._turno(self._malla(_dia(1)), self.primero)
        with self.assertRaises(ValidationError):
            mover_asignacion(a, otra, actor=self.actor)


class AutocompletarTests(_BaseMalla, TestCase):
    def setUp(self):
        self._preparar()
        self.malla = self._malla(_dia(0))
        self.turnos = [self._turno(self.malla, b, cupos=2) for b in (self.primero, self.segundo, self.tercero)]

    def _por_turno(self):
        return [self._activas(id_turno=t).count() for t in self.turnos]

    def _turnos_por_trabajador(self):
        return Counter(self._activas(id_turno__id_malla=self.malla).values_list('id_usuario', flat=True))

    def test_reparte_entre_los_tres_bloques(self):
        for _ in range(6):
            self._trabajador()
        autocompletar_malla(self.malla, actor=self.actor)
        self.assertEqual(self._por_turno(), [2, 2, 2])
        self.assertTrue(all(n == 1 for n in self._turnos_por_trabajador().values()))

    def test_pool_insuficiente_nadie_dobla_turno_el_mismo_dia(self):
        for _ in range(3):
            self._trabajador()
        autocompletar_malla(self.malla, actor=self.actor)
        por_trabajador = self._turnos_por_trabajador()
        self.assertEqual(len(por_trabajador), 3)
        self.assertTrue(all(n == 1 for n in por_trabajador.values()))
        # Cada bloque recibe uno y quedan cupos pendientes.
        self.assertEqual(self._por_turno(), [1, 1, 1])

    def test_no_supera_el_cupo_objetivo(self):
        for _ in range(10):
            self._trabajador()
        creadas = autocompletar_malla(self.malla, actor=self.actor)
        self.assertEqual(len(creadas), 6)
        self.assertEqual(self._por_turno(), [2, 2, 2])

    def test_respeta_noches_del_contrato(self):
        bono = self._trabajador(self.bono)
        self._asignacion(self._turno(self._malla(_dia(-1)), self.tercero), bono)
        malla = self._malla(_dia(0), publicada=False)
        Turno.objects.filter(id_malla=malla).delete()
        noche = self._turno(malla, self.tercero, cupos=1)
        autocompletar_malla(malla, actor=self.actor)
        self.assertFalse(self._activas(id_turno=noche, id_usuario=bono).exists())

    def test_en_malla_publicada_crea_confirmadas(self):
        self.malla.estado = Malla.Estados.PUBLICADA
        self.malla.save()
        self._trabajador()
        creadas = autocompletar_malla(self.malla, actor=self.actor)
        self.assertEqual(len(creadas), 1)
        self.assertEqual(creadas[0].estado, Asignacion.Estados.CONFIRMADO)


class PublicarTests(_BaseMalla, TestCase):
    def setUp(self):
        self._preparar()

    def test_publicar_confirma_borradores_y_no_toca_reemplazados(self):
        malla = self._malla(_dia(0))
        turno = self._turno(malla, self.primero)
        borrador = self._asignacion(turno, self._trabajador())
        reemplazada = self._asignacion(turno, self._trabajador(), Asignacion.Estados.REEMPLAZADO)

        publicar_malla(malla, actor=self.actor)

        borrador.refresh_from_db()
        reemplazada.refresh_from_db()
        malla.refresh_from_db()
        self.assertEqual(malla.estado, Malla.Estados.PUBLICADA)
        self.assertEqual(borrador.estado, Asignacion.Estados.CONFIRMADO)
        self.assertEqual(reemplazada.estado, Asignacion.Estados.REEMPLAZADO)

    def test_publicar_dos_veces_rechazado(self):
        malla = self._malla(_dia(0))
        publicar_malla(malla, actor=self.actor)
        with self.assertRaises(ValidationError):
            publicar_malla(malla, actor=self.actor)


class MallaApiTests(_BaseMalla, APITestCase):
    def setUp(self):
        self._preparar()
        self.encargado = Usuario.objects.create_user(
            'encargado-cu7@test.cl', _rut_valido(), 'Ana', 'Planificadora', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.client.force_authenticate(self.encargado)

    def _con_licencia(self, usuario, tipo, vence):
        UsuarioLicencia.objects.create(
            id_usuario=usuario, id_tipo_licencia=tipo, especialidades='prueba',
            fecha_emision=date(2025, 1, 1), fecha_vencimiento=vence,
        )
        return usuario

    def test_candidatos_incluye_no_asignables_con_motivo(self):
        tipo = TipoLicencia.objects.create(nombre_licencia='Lic CU-7', descripcion='prueba')
        vigente = _dia(365)
        malla = self._malla(_dia(1))
        turno = self._turno(malla, self.tercero, id_tipo_licencia_req=tipo)

        apto = self._con_licencia(self._trabajador(), tipo, vigente)
        sin_descanso = self._con_licencia(self._trabajador(), tipo, vigente)
        self._asignacion(self._turno(malla, self.segundo), sin_descanso)
        con_inasistencia = self._con_licencia(self._trabajador(), tipo, vigente)
        self._inasistencia(con_inasistencia, _dia(1))
        sin_noches = self._con_licencia(self._trabajador(self.bono), tipo, vigente)
        self._asignacion(self._turno(self._malla(_dia(0)), self.tercero), sin_noches)
        licencia_vencida = self._con_licencia(self._trabajador(), tipo, _dia(-30))
        sin_puesto = self._con_licencia(self._trabajador(con_puesto=False), tipo, vigente)
        ya_asignado = self._con_licencia(self._trabajador(), tipo, vigente)
        self._asignacion(turno, ya_asignado)

        resp = self.client.get(f'/api/turnos/{turno.pk}/candidatos/')
        self.assertEqual(resp.status_code, 200)
        por_id = {c['id_usuario']: c for c in resp.data}

        self.assertNotIn(sin_puesto.pk, por_id)
        self.assertNotIn(ya_asignado.pk, por_id)
        self.assertTrue(por_id[apto.pk]['asignable'])
        self.assertEqual(por_id[apto.pk]['motivos'], [])
        self.assertEqual(resp.data[0]['id_usuario'], apto.pk)

        esperados = {
            sin_descanso.pk: MSG_DESCANSO,
            con_inasistencia.pk: MSG_INASISTENCIA,
            sin_noches.pk: MSG_CONSECUTIVAS,
            licencia_vencida.pk: MSG_LICENCIA,
        }
        for id_usuario, fragmento in esperados.items():
            with self.subTest(fragmento=fragmento):
                candidato = por_id[id_usuario]
                self.assertFalse(candidato['asignable'])
                self.assertTrue(any(fragmento in m for m in candidato['motivos']), candidato['motivos'])

    def test_mover_por_api(self):
        malla = self._malla(_dia(0), publicada=True)
        origen = self._turno(malla, self.primero)
        destino = self._turno(malla, self.tercero)
        a = self._asignacion(origen, self._trabajador(), Asignacion.Estados.CONFIRMADO)

        resp = self.client.post(f'/api/asignaciones/{a.pk}/mover/', {'id_turno': destino.pk}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['id_turno'], destino.pk)
        self.assertEqual(resp.data['estado'], Asignacion.Estados.CONFIRMADO)

        otra = self._turno(self._malla(_dia(3)), self.primero)
        resp = self.client.post(
            f"/api/asignaciones/{resp.data['id_asignacion']}/mover/", {'id_turno': otra.pk}, format='json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_quitar_por_api_en_publicada_responde_204(self):
        turno = self._turno(self._malla(_dia(0), publicada=True), self.primero)
        a = self._asignacion(turno, self._trabajador(), Asignacion.Estados.CONFIRMADO)
        resp = self.client.delete(f'/api/asignaciones/{a.pk}/')
        self.assertEqual(resp.status_code, 204)
        a.refresh_from_db()
        self.assertEqual(a.estado, Asignacion.Estados.REEMPLAZADO)

    def test_trabajador_no_puede_planificar(self):
        turno = self._turno(self._malla(_dia(0)), self.primero)
        trabajador = self._trabajador()
        a = self._asignacion(turno, trabajador)
        self.client.force_authenticate(trabajador)
        self.assertEqual(self.client.get(f'/api/turnos/{turno.pk}/candidatos/').status_code, 403)
        resp = self.client.post(f'/api/asignaciones/{a.pk}/mover/', {'id_turno': turno.pk}, format='json')
        self.assertEqual(resp.status_code, 403)


class IniciarDiaApiTests(_BaseMalla, APITestCase):
    """RF-15 y RF-16: la malla del día parte en blanco, con sus tres turnos para elegir."""

    URL = '/api/mallas/iniciar-dia/'

    def setUp(self):
        self._preparar()
        self.encargado = Usuario.objects.create_user(
            'encargado-rf16@test.cl', _rut_valido(), 'Ana', 'Planificadora', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.client.force_authenticate(self.encargado)
        self.futura = timezone.localdate() + timedelta(days=30)

    def _iniciar(self, fecha=None):
        return self.client.post(self.URL, {'fecha': fecha.isoformat()} if fecha else {}, format='json')

    def test_crea_la_malla_en_blanco_con_los_tres_turnos(self):
        # Una malla anterior con faenas ya no se copia sola.
        anterior = self._malla(self.futura - timedelta(days=1))
        self._turno(anterior, self.primero)

        resp = self._iniciar(self.futura)

        self.assertEqual(resp.status_code, 201)
        malla = Malla.objects.get(pk=resp.data['id_malla'])
        self.assertEqual(malla.fecha, self.futura)
        self.assertFalse(malla.faenas.exists())
        self.assertFalse(malla.turnos.exists())
        self.assertEqual((resp.data['faenas'], resp.data['turnos']), ([], []))
        self.assertNotIn('copiada_de', resp.data)
        # Los tres turnos (pestañas) vienen del catálogo de bloques.
        bloques = self.client.get('/api/bloques/').data
        self.assertEqual([b['orden_secuencia'] for b in bloques], [1, 2, 3])

    def test_la_url_antigua_ya_no_existe(self):
        for url in ('/api/mallas/iniciar-plantilla/', '/api/mallas/iniciar/'):
            with self.subTest(url=url):
                resp = self.client.post(url, {'fecha': self.futura.isoformat()}, format='json')
                self.assertIn(resp.status_code, (404, 405))
                self.assertFalse(Malla.objects.filter(fecha=self.futura).exists())

    def test_fecha_con_malla_existente_devuelve_la_misma_sin_duplicar(self):
        primera = self._iniciar(self.futura)
        turnos_antes = Turno.objects.count()

        Faena.objects.create(id_malla_id=primera.data['id_malla'], id_bloque=self.primero, nombre='Buque')
        segunda = self._iniciar(self.futura)

        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(segunda.data['id_malla'], primera.data['id_malla'])
        self.assertEqual(Malla.objects.filter(fecha=self.futura).count(), 1)
        self.assertEqual(Turno.objects.count(), turnos_antes)
        self.assertEqual([f['nombre'] for f in segunda.data['faenas']], ['Buque'])

    def test_malla_existente_de_hoy_se_abre_aunque_no_sea_futura(self):
        hoy = timezone.localdate()
        existente = self._malla(hoy, publicada=True)
        self._turno(existente, self.primero)

        resp = self._iniciar(hoy)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['id_malla'], existente.pk)
        self.assertEqual(resp.data['estado'], Malla.Estados.PUBLICADA)

    def test_fecha_pasada_sin_malla_sigue_rechazada(self):
        resp = self._iniciar(timezone.localdate() - timedelta(days=1))
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Malla.objects.exists())

    def test_sin_fecha_usa_manana(self):
        resp = self._iniciar()
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['fecha'], (timezone.localdate() + timedelta(days=1)).isoformat())

    def test_fecha_invalida_400_y_no_500(self):
        resp = self.client.post(self.URL, {'fecha': '2026-13-45'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('fecha', resp.data)

    def test_trabajador_no_puede_iniciar(self):
        self.client.force_authenticate(self._trabajador())
        self.assertEqual(self._iniciar(self.futura).status_code, 403)

    def test_catalogo_de_bloques_con_horarios_en_orden(self):
        resp = self.client.get('/api/bloques/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([b['orden_secuencia'] for b in resp.data], [1, 2, 3])
        for b in resp.data:
            self.assertTrue(b['hora_inicio'])
            self.assertTrue(b['hora_termino'])
        # El trabajador también lo lee: elige turnos al avisar una inasistencia.
        self.client.force_authenticate(self._trabajador())
        self.assertEqual(self.client.get('/api/bloques/').status_code, 200)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/bloques/').status_code, 401)


class ListarMallasFiltroApiTests(_BaseMalla, APITestCase):
    """Listado de mallas con filtros opcionales ?desde=&hasta=."""

    URL = '/api/mallas/'

    def setUp(self):
        self._preparar()
        self.encargado = Usuario.objects.create_user(
            'encargado-filtro@test.cl', _rut_valido(), 'Ana', 'Planificadora', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.client.force_authenticate(self.encargado)
        self.fechas = [_dia(n) for n in (0, 2, 4, 6)]
        for f in self.fechas:
            self._malla(f)

    def _fechas(self, params=None):
        resp = self.client.get(self.URL, params or {})
        self.assertEqual(resp.status_code, 200)
        return [m['fecha'] for m in resp.data]

    def test_sin_filtros_devuelve_todas(self):
        iso = [f.isoformat() for f in self.fechas]
        self.assertEqual(self._fechas(), sorted(iso, reverse=True))

    def test_desde_es_inclusivo(self):
        self.assertEqual(self._fechas({'desde': _dia(2).isoformat()}),
                         [_dia(6).isoformat(), _dia(4).isoformat(), _dia(2).isoformat()])

    def test_hasta_es_inclusivo(self):
        self.assertEqual(self._fechas({'hasta': _dia(2).isoformat()}),
                         [_dia(2).isoformat(), _dia(0).isoformat()])

    def test_rango_desde_y_hasta(self):
        self.assertEqual(self._fechas({'desde': _dia(1).isoformat(), 'hasta': _dia(5).isoformat()}),
                         [_dia(4).isoformat(), _dia(2).isoformat()])

    def test_misma_fecha_en_desde_y_hasta_busca_un_dia(self):
        self.assertEqual(self._fechas({'desde': _dia(4).isoformat(), 'hasta': _dia(4).isoformat()}),
                         [_dia(4).isoformat()])
        self.assertEqual(self._fechas({'desde': _dia(3).isoformat(), 'hasta': _dia(3).isoformat()}), [])

    def test_parametros_vacios_se_ignoran(self):
        self.assertEqual(len(self._fechas({'desde': '', 'hasta': ''})), len(self.fechas))

    def test_fecha_invalida_responde_400(self):
        self.assertEqual(self.client.get(self.URL, {'desde': '02-12-2026'}).status_code, 400)
        self.assertEqual(self.client.get(self.URL, {'hasta': 'mañana'}).status_code, 400)

    def test_desde_posterior_a_hasta_responde_400(self):
        resp = self.client.get(self.URL, {'desde': _dia(5).isoformat(), 'hasta': _dia(1).isoformat()})
        self.assertEqual(resp.status_code, 400)

    def test_filtros_no_afectan_el_detalle(self):
        malla = Malla.objects.get(fecha=_dia(0))
        resp = self.client.get(f'{self.URL}{malla.id_malla}/', {'desde': _dia(5).isoformat()})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['id_malla'], malla.id_malla)


class CalendarioMallasApiTests(_BaseMalla, APITestCase):
    """RF-14: GET /api/mallas/calendario/?desde=&hasta= (fecha y estado, máx. 62 días)."""

    URL = '/api/mallas/calendario/'

    def setUp(self):
        self._preparar()
        self.encargado = Usuario.objects.create_user(
            'encargado-cal@test.cl', _rut_valido(), 'Ana', 'Planificadora', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.client.force_authenticate(self.encargado)
        self.borrador = self._malla(_dia(1))
        self.publicada = self._malla(_dia(3), publicada=True)
        self._turno(self.publicada, self.primero)
        self.fuera = self._malla(_dia(40))

    def _get(self, desde, hasta):
        params = {}
        if desde is not None:
            params['desde'] = desde.isoformat() if hasattr(desde, 'isoformat') else desde
        if hasta is not None:
            params['hasta'] = hasta.isoformat() if hasattr(hasta, 'isoformat') else hasta
        return self.client.get(self.URL, params)

    def test_devuelve_borradores_y_publicadas_del_rango_en_orden(self):
        resp = self._get(_dia(0), _dia(6))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, [
            {'id_malla': self.borrador.id_malla, 'fecha': _dia(1).isoformat(), 'estado': 'borrador'},
            {'id_malla': self.publicada.id_malla, 'fecha': _dia(3).isoformat(), 'estado': 'publicada'},
        ])

    def test_formato_liviano_sin_turnos_ni_faenas(self):
        resp = self._get(_dia(3), _dia(3))
        self.assertEqual(set(resp.data[0]), {'id_malla', 'fecha', 'estado'})

    def test_extremos_inclusivos(self):
        fechas = [m['fecha'] for m in self._get(_dia(1), _dia(3)).data]
        self.assertEqual(fechas, [_dia(1).isoformat(), _dia(3).isoformat()])

    def test_una_consulta_sin_importar_cuantas_mallas(self):
        for n in range(5, 30):
            self._malla(_dia(n))
        with self.assertNumQueries(1):
            resp = self._get(_dia(0), _dia(41))
        self.assertEqual(len(resp.data), 28)

    def test_62_dias_se_acepta_y_63_no(self):
        self.assertEqual(self._get(_dia(0), _dia(61)).status_code, 200)
        resp = self._get(_dia(0), _dia(62))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('62 días', str(resp.data))

    def test_fechas_obligatorias(self):
        self.assertEqual(self._get(None, _dia(6)).status_code, 400)
        self.assertEqual(self._get(_dia(0), None).status_code, 400)
        self.assertEqual(self._get(None, None).status_code, 400)

    def test_desde_posterior_a_hasta_400(self):
        self.assertEqual(self._get(_dia(6), _dia(0)).status_code, 400)

    def test_fecha_invalida_400(self):
        self.assertEqual(self._get('16-11-2026', _dia(6)).status_code, 400)

    def test_solo_quien_planifica(self):
        for rol in (Roles.TRABAJADOR, Roles.ADMINISTRADOR):
            otro = Usuario.objects.create_user(
                f'rol{rol}-cal@test.cl', _rut_valido(), 'Otro', 'Rol', 'clave-segura-123',
                id_rol=Rol.objects.get(pk=rol),
            )
            self.client.force_authenticate(otro)
            self.assertEqual(self._get(_dia(0), _dia(6)).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self._get(_dia(0), _dia(6)).status_code, 401)


class AvisosEnMallaApiTests(_BaseMalla, APITestCase):
    """Avisos por turno: advertencia de pendientes en candidatos y marca en la malla."""

    def setUp(self):
        self._preparar()
        self.encargado = Usuario.objects.create_user(
            'encargado-avisos@test.cl', _rut_valido(), 'Ana', 'Planificadora', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.client.force_authenticate(self.encargado)
        self.malla = self._malla(_dia(0))

    def _candidatos(self, turno):
        resp = self.client.get(f'/api/turnos/{turno.pk}/candidatos/')
        self.assertEqual(resp.status_code, 200)
        return {c['id_usuario']: c for c in resp.data}

    def test_pendiente_no_bloquea_pero_aparece_como_advertencia(self):
        turno = self._turno(self.malla, self.segundo)
        con_pendiente = self._trabajador()
        self._inasistencia(con_pendiente, _dia(0), estado=NotificacionInasistencia.PENDIENTE,
                           bloques=[self.segundo])
        sin_aviso = self._trabajador()

        por_id = self._candidatos(turno)
        self.assertTrue(por_id[con_pendiente.pk]['asignable'])
        self.assertEqual(por_id[con_pendiente.pk]['motivos'], [])
        self.assertEqual(por_id[con_pendiente.pk]['advertencias'],
                         ['Tiene un aviso pendiente para este turno.'])
        self.assertEqual(por_id[sin_aviso.pk]['advertencias'], [])

    def test_pendiente_de_otro_turno_no_genera_advertencia(self):
        turno = self._turno(self.malla, self.primero)
        t = self._trabajador()
        self._inasistencia(t, _dia(0), estado=NotificacionInasistencia.PENDIENTE, bloques=[self.segundo])
        self.assertEqual(self._candidatos(turno)[t.pk]['advertencias'], [])

    def test_pendiente_de_todo_el_dia_advierte_en_cualquier_turno(self):
        turno = self._turno(self.malla, self.tercero)
        t = self._trabajador()
        self._inasistencia(t, _dia(0), estado=NotificacionInasistencia.PENDIENTE)
        self.assertEqual(len(self._candidatos(turno)[t.pk]['advertencias']), 1)

    def test_aprobado_aparece_como_no_asignable(self):
        turno = self._turno(self.malla, self.primero)
        t = self._trabajador()
        self._inasistencia(t, _dia(0), bloques=[self.primero])
        candidato = self._candidatos(turno)[t.pk]
        self.assertFalse(candidato['asignable'])
        self.assertTrue(any(MSG_INASISTENCIA in m for m in candidato['motivos']))

    def test_malla_marca_asignados_con_aviso_aprobado_para_su_turno(self):
        primero = self._turno(self.malla, self.primero)
        segundo = self._turno(self.malla, self.segundo)
        con_aviso = self._trabajador()
        otro = self._trabajador()
        pendiente = self._trabajador()
        # Asignados antes de aprobarse el aviso (por eso sin pasar por el validador).
        self._asignacion(segundo, con_aviso)
        self._asignacion(primero, otro)
        self._asignacion(segundo, pendiente)
        self._inasistencia(con_aviso, _dia(0), bloques=[self.segundo])
        self._inasistencia(otro, _dia(0), bloques=[self.segundo])  # aviso de otro turno
        self._inasistencia(pendiente, _dia(0), estado=NotificacionInasistencia.PENDIENTE)

        resp = self.client.get(f'/api/mallas/{self.malla.pk}/')
        self.assertEqual(resp.status_code, 200)
        marcas = {
            a['id_usuario']: a['aviso_aprobado']
            for t in resp.data['turnos'] for a in t['asignaciones']
        }
        self.assertEqual(marcas, {con_aviso.pk: True, otro.pk: False, pendiente.pk: False})

    def test_malla_marca_aviso_de_todo_el_dia(self):
        tercero = self._turno(self.malla, self.tercero)
        t = self._trabajador()
        self._asignacion(tercero, t)
        self._inasistencia(t, _dia(0), _dia(2))
        resp = self.client.get(f'/api/mallas/{self.malla.pk}/')
        self.assertTrue(resp.data['turnos'][0]['asignaciones'][0]['aviso_aprobado'])
        # Un aviso que empieza al día siguiente no marca la noche de hoy.
        otra = self._malla(_dia(5))
        t2 = self._trabajador()
        self._asignacion(self._turno(otra, self.tercero), t2)
        self._inasistencia(t2, _dia(6))
        resp = self.client.get(f'/api/mallas/{otra.pk}/')
        self.assertFalse(resp.data['turnos'][0]['asignaciones'][0]['aviso_aprobado'])


class AvisoPendienteEnMallaApiTests(_BaseMalla, APITestCase):
    """Marca de aviso PENDIENTE en la malla (ámbar); el aprobado tiene prioridad."""

    def setUp(self):
        self._preparar()
        self.encargado = Usuario.objects.create_user(
            'encargado-pendientes@test.cl', _rut_valido(), 'Ana', 'Planificadora', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.PLANIFICADOR),
        )
        self.client.force_authenticate(self.encargado)
        self.malla = self._malla(_dia(0))
        self.t_primero = self._turno(self.malla, self.primero)
        self.t_segundo = self._turno(self.malla, self.segundo)
        self.t_tercero = self._turno(self.malla, self.tercero)

    def _marcas(self):
        resp = self.client.get(f'/api/mallas/{self.malla.pk}/')
        self.assertEqual(resp.status_code, 200)
        return {
            a['id_usuario']: (a['aviso_aprobado'], a['aviso_pendiente'])
            for t in resp.data['turnos'] for a in t['asignaciones']
        }

    def _pendiente(self, usuario, bloques=(), inicio=None):
        return self._inasistencia(usuario, inicio or _dia(0), estado=NotificacionInasistencia.PENDIENTE,
                                  bloques=bloques)

    def test_pendiente_marca_solo_la_asignacion_del_turno_cubierto(self):
        cubierto, otro_turno, sin_aviso = self._trabajador(), self._trabajador(), self._trabajador()
        self._asignacion(self.t_segundo, cubierto)
        self._asignacion(self.t_primero, otro_turno)
        self._asignacion(self.t_primero, sin_aviso)
        self._pendiente(cubierto, [self.segundo])
        self._pendiente(otro_turno, [self.segundo])  # pendiente de otro turno: no marca

        self.assertEqual(self._marcas(), {
            cubierto.pk: (False, True),
            otro_turno.pk: (False, False),
            sin_aviso.pk: (False, False),
        })

    def test_pendiente_de_todo_el_dia_marca_cualquier_turno_pero_no_la_noche_anterior(self):
        t = self._trabajador()
        self._asignacion(self.t_tercero, t)
        self._pendiente(t)
        self.assertEqual(self._marcas()[t.pk], (False, True))

        # Un pendiente que empieza el día siguiente no marca la noche de hoy.
        t2 = self._trabajador()
        self._asignacion(self.t_tercero, t2)
        self._pendiente(t2, inicio=_dia(1))
        self.assertEqual(self._marcas()[t2.pk], (False, False))

    def test_aprobado_tiene_prioridad_sobre_pendiente(self):
        t = self._trabajador()
        self._asignacion(self.t_segundo, t)
        self._pendiente(t, [self.segundo])
        self._inasistencia(t, _dia(0), bloques=[self.segundo])  # aprobado, mismo turno
        self.assertEqual(self._marcas()[t.pk], (True, False))

    def test_al_aprobar_o_rechazar_la_marca_pendiente_desaparece(self):
        por_aprobar, por_rechazar = self._trabajador(), self._trabajador()
        self._asignacion(self.t_primero, por_aprobar)
        self._asignacion(self.t_primero, por_rechazar)
        aviso_a = self._pendiente(por_aprobar, [self.primero])
        aviso_r = self._pendiente(por_rechazar)
        marcas = self._marcas()
        self.assertEqual(marcas[por_aprobar.pk], (False, True))
        self.assertEqual(marcas[por_rechazar.pk], (False, True))

        for aviso, estado in ((aviso_a, 'aprobado'), (aviso_r, 'rechazado')):
            resp = self.client.patch(f'/api/inasistencias/{aviso.pk}/estado/', {'estado': estado}, format='json')
            self.assertEqual(resp.status_code, 200)

        marcas = self._marcas()
        self.assertEqual(marcas[por_aprobar.pk], (True, False))
        self.assertEqual(marcas[por_rechazar.pk], (False, False))

    def _consultas_malla(self):
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(f'/api/mallas/{self.malla.pk}/')
        self.assertEqual(resp.status_code, 200)
        return len(ctx.captured_queries)

    def test_numero_de_consultas_no_aumenta_con_avisos_pendientes(self):
        trabajadores = [self._trabajador() for _ in range(4)]
        for t, turno in zip(trabajadores, (self.t_primero, self.t_segundo, self.t_tercero, self.t_primero)):
            self._asignacion(turno, t)
        # Base: ya hay avisos aprobados (la consulta y su prefetch se ejecutan).
        self._inasistencia(trabajadores[0], _dia(0), bloques=[self.primero])
        base = self._consultas_malla()

        # Pendientes en varios turnos y de todo el día: mismas consultas.
        self._pendiente(trabajadores[1], [self.segundo])
        self._pendiente(trabajadores[2])
        self._pendiente(trabajadores[3], [self.primero, self.tercero])
        self.assertEqual(self._consultas_malla(), base)

        # Más avisos (aprobados y pendientes) tampoco suman consultas.
        for t in trabajadores:
            self._pendiente(t, [self.tercero])
            self._inasistencia(t, _dia(0), bloques=[self.segundo])
        self.assertEqual(self._consultas_malla(), base)

    def test_marca_coincide_con_avisos_que_cubren(self):
        """La cobertura por malla aplica la misma regla que avisos_que_cubren."""
        casos = [
            ((), _dia(0), None),
            ((self.primero,), _dia(0), None),
            ((self.segundo, self.tercero), _dia(0), None),
            ((self.tercero,), _dia(1), None),       # empieza mañana
            ((), _dia(-2), _dia(0)),                 # rango que termina hoy
            ((self.primero,), _dia(-1), None),       # solo ayer
        ]
        coberturas = None
        for bloques, inicio, fin in casos:
            t = self._trabajador()
            self._inasistencia(t, inicio, fin, estado=NotificacionInasistencia.PENDIENTE, bloques=bloques)
            coberturas = coberturas_por_estado(_dia(0), [NotificacionInasistencia.PENDIENTE])
            for bloque in (self.primero, self.segundo, self.tercero):
                with self.subTest(bloques=bloques, inicio=inicio, bloque=bloque.orden_secuencia):
                    esperado = avisos_que_cubren(
                        _dia(0), bloque, [NotificacionInasistencia.PENDIENTE], t,
                    ).exists()
                    self.assertEqual(
                        cubre(coberturas[NotificacionInasistencia.PENDIENTE], t.pk, bloque.pk), esperado,
                    )
