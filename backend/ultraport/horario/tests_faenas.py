"""Faenas por turno (bloque) de cada malla: migración, copia desde otro día y servicios."""
from datetime import date, timedelta

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from usuarios.models import Maquinaria, Puesto, Rol, Usuario, UsuarioPuesto
from usuarios.permissions import Roles
from .fabricas_test import faena_de, turno_de
from .models import Area, Asignacion, BloqueTurno, Faena, FaenaInconsistente, Malla, Turno
from .services import (
    agregar_puesto, cambiar_cupos, crear_faena, editar_faena, eliminar_faena,
    mover_asignacion, mover_faena, quitar_puesto,
)
from .tests_malla import _BaseMalla, _rut_valido

ANTES = [('horario', '0005_inasistencia_bloques')]
DESPUES = [('horario', '0006_faenas')]


def _texto(exc):
    return str(exc.exception.detail)


class MigracionFaenasTests(TransactionTestCase):
    """0006: cada turno queda en una faena por (malla, bloque, área); nada se pierde."""

    serialized_rollback = True

    def _ejecutor(self):
        ejecutor = MigrationExecutor(connection)
        ejecutor.loader.build_graph()
        return ejecutor

    def _migrar(self, destino):
        ejecutor = self._ejecutor()
        ejecutor.migrate(destino)
        return self._ejecutor().loader.project_state(destino).apps

    def tearDown(self):
        ejecutor = self._ejecutor()
        ejecutor.migrate(ejecutor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_migracion_conserva_asignaciones_y_es_reversible(self):
        trabajador = Usuario.objects.create_user(
            'migra@test.cl', _rut_valido(), 'Ana', 'Migra', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.TRABAJADOR),
        )
        otro = Usuario.objects.create_user(
            'migra2@test.cl', _rut_valido(), 'Luis', 'Migra', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.TRABAJADOR),
        )
        capataz = Puesto.objects.create(nombre_puesto='Capataz migra')
        tarjador = Puesto.objects.create(nombre_puesto='Tarjador migra')

        apps = self._migrar(ANTES)
        MallaH = apps.get_model('horario', 'Malla')
        TurnoH = apps.get_model('horario', 'Turno')
        AsignacionH = apps.get_model('horario', 'Asignacion')
        m1 = MallaH.objects.create(fecha=date(2030, 1, 10))
        m2 = MallaH.objects.create(fecha=date(2030, 1, 11), estado='publicada')

        def turno(malla, bloque, area, puesto, cupos=2):
            return TurnoH.objects.create(
                id_malla=malla, id_bloque_id=bloque, id_area_id=area, id_puesto_id=puesto.pk, cupos=cupos,
            )

        t_naves_1 = turno(m1, 1, 1, capataz)
        t_naves_1b = turno(m1, 1, 1, tarjador, cupos=5)
        t_patio_1 = turno(m1, 1, 2, capataz)
        t_naves_3 = turno(m1, 3, 1, capataz)
        t_sin_area = turno(m1, 2, None, capataz)
        t_m2 = turno(m2, 1, 1, capataz)
        for t, usuario, estado in [
            (t_naves_1, trabajador, 'borrador'),
            (t_naves_1b, otro, 'borrador'),
            (t_naves_3, otro, 'borrador'),
            (t_m2, trabajador, 'confirmado'),
            (t_m2, otro, 'reemplazado'),
        ]:
            AsignacionH.objects.create(id_turno=t, id_usuario_id=usuario.pk, estado=estado)
        antes = set(AsignacionH.objects.values_list('pk', 'id_turno_id', 'id_usuario_id', 'estado'))

        apps = self._migrar(DESPUES)
        FaenaH = apps.get_model('horario', 'Faena')
        TurnoH = apps.get_model('horario', 'Turno')
        AsignacionH = apps.get_model('horario', 'Asignacion')

        # Una faena por (malla, bloque, área): m1 tiene 4 grupos y m2 uno.
        self.assertEqual(FaenaH.objects.count(), 5)
        self.assertEqual(FaenaH.objects.filter(id_malla_id=m1.pk, id_bloque_id=1).count(), 2)
        for t in TurnoH.objects.select_related('id_faena'):
            self.assertEqual(t.id_faena.id_malla_id, t.id_malla_id)
            self.assertEqual(t.id_faena.id_bloque_id, t.id_bloque_id)
        naves_1 = TurnoH.objects.get(pk=t_naves_1.pk).id_faena
        self.assertEqual(TurnoH.objects.get(pk=t_naves_1b.pk).id_faena_id, naves_1.pk)
        self.assertEqual((naves_1.nombre, naves_1.id_area_id, naves_1.orden), ('Naves y Embarcaciones', 1, 1))
        sin_area = TurnoH.objects.get(pk=t_sin_area.pk).id_faena
        self.assertEqual((sin_area.nombre, sin_area.id_area_id), ('Sin área', None))
        self.assertGreater(sin_area.orden, 3)
        # Las asignaciones quedan idénticas: mismas filas, turnos, usuarios y estados.
        despues = set(AsignacionH.objects.values_list('pk', 'id_turno_id', 'id_usuario_id', 'estado'))
        self.assertEqual(despues, antes)

        # Reversa: Turno.id_area vuelve desde la faena.
        apps = self._migrar(ANTES)
        TurnoH = apps.get_model('horario', 'Turno')
        self.assertEqual(TurnoH.objects.get(pk=t_patio_1.pk).id_area_id, 2)
        self.assertIsNone(TurnoH.objects.get(pk=t_sin_area.pk).id_area_id)
        self.assertEqual(TurnoH.objects.get(pk=t_naves_3.pk).id_area_id, 1)


class CopiarFaenasTests(_BaseMalla, APITestCase):
    """RF-15: copiar las faenas de otro día en una malla en blanco, sin trabajadores."""

    def setUp(self):
        self._preparar()
        self.client.force_authenticate(self.actor)
        self.hoy = timezone.localdate()
        self.naves = Area.objects.get(pk=1)
        self.grua = Maquinaria.objects.create(nombre_maquinaria='Grúa copia')
        self.otro_puesto = Puesto.objects.create(nombre_puesto='Tarjador copia')
        self.destino = self._malla(self._dia(10))

    def _dia(self, n):
        return self.hoy + timedelta(days=n)

    def _url(self, malla=None):
        return f'/api/mallas/{(malla or self.destino).pk}/copiar-faenas/'

    def _copiar(self, fecha, malla=None):
        datos = {'fecha_origen': fecha.isoformat()} if fecha else {}
        return self.client.post(self._url(malla), datos, format='json')

    def _malla_con_faenas(self, fecha, nombre):
        """Faenas en el 1° y 3° turno (el 2° queda vacío), con una asignación en el 3°."""
        malla = self._malla(fecha)
        f1 = faena_de(malla, self.primero, nombre, area=self.naves, orden=2)
        f2 = faena_de(malla, self.primero, 'Buque María', orden=1)
        f3 = faena_de(malla, self.tercero, 'OP. Tracto Terminal 5', orden=1)
        turno_de(malla, self.primero, self.puesto, faena=f1, cupos=3, id_maquinaria_req=self.grua)
        turno_de(malla, self.primero, self.otro_puesto, faena=f1, cupos=1)
        turno_de(malla, self.primero, self.puesto, faena=f2, cupos=5)
        t = turno_de(malla, self.tercero, self.otro_puesto, faena=f3, cupos=4)
        self._asignacion(t, self._trabajador())
        return malla

    def _resumen(self, malla):
        return sorted(
            (t.id_bloque.orden_secuencia, t.id_faena.orden, t.id_faena.nombre, t.id_faena.id_area_id,
             t.id_puesto_id, t.cupos, t.id_maquinaria_req_id)
            for t in Turno.objects.filter(id_malla=malla).select_related('id_faena', 'id_bloque')
        )

    # ---------------------------------------------------------------- copia

    def test_copia_faenas_puestos_cupos_y_maquinaria_turno_por_turno(self):
        origen = self._malla_con_faenas(self._dia(5), 'Terminal 1')
        resp = self._copiar(origen.fecha)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['copiada_de'], origen.fecha)
        self.assertEqual((resp.data['faenas'], resp.data['puestos']), (3, 4))
        self.assertEqual(self._resumen(self.destino), self._resumen(origen))
        # Cada faena queda en su mismo turno; el 2° turno sigue vacío.
        por_turno = {
            b.orden_secuencia: sorted(self.destino.faenas.filter(id_bloque=b).values_list('nombre', flat=True))
            for b in (self.primero, self.segundo, self.tercero)
        }
        self.assertEqual(por_turno, {1: ['Buque María', 'Terminal 1'], 2: [], 3: ['OP. Tracto Terminal 5']})
        for t in self.destino.turnos.select_related('id_faena'):
            self.assertEqual((t.id_malla_id, t.id_bloque_id), (t.id_faena.id_malla_id, t.id_faena.id_bloque_id))
        # La respuesta trae la malla actualizada.
        self.assertEqual(len(resp.data['malla']['faenas']), 3)
        self.assertEqual(len(resp.data['malla']['turnos']), 4)

    def test_no_copia_asignaciones_y_el_origen_queda_intacto(self):
        origen = self._malla_con_faenas(self._dia(5), 'Terminal 1')
        antes = self._resumen(origen)
        self.assertEqual(self._copiar(origen.fecha).status_code, 200)
        self.assertFalse(Asignacion.objects.filter(id_turno__id_malla=self.destino).exists())
        self.assertEqual(Asignacion.objects.filter(id_turno__id_malla=origen).count(), 1)
        self.assertEqual(self._resumen(origen), antes)

    def test_copia_desde_otra_fecha_que_no_es_la_sugerida(self):
        vieja = self._malla_con_faenas(self._dia(2), 'Terminal viejo')
        self._malla_con_faenas(self._dia(5), 'Terminal 1')
        resp = self._copiar(vieja.fecha)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(self.destino.faenas.filter(nombre='Terminal viejo').exists())
        self.assertFalse(self.destino.faenas.filter(nombre='Terminal 1').exists())

    def test_copia_desde_una_fecha_posterior(self):
        futura = self._malla_con_faenas(self._dia(20), 'Terminal futuro')
        self.assertEqual(self._copiar(futura.fecha).status_code, 200)
        self.assertTrue(self.destino.faenas.filter(nombre='Terminal futuro').exists())

    # ---------------------------------------------------------------- rechazos

    def test_destino_con_faenas_400_sin_cambios(self):
        origen = self._malla_con_faenas(self._dia(5), 'Terminal 1')
        faena_de(self.destino, self.segundo, 'Propia')
        resp = self._copiar(origen.fecha)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('sin faenas', str(resp.data))
        self.assertEqual(list(self.destino.faenas.values_list('nombre', flat=True)), ['Propia'])
        self.assertFalse(self.destino.turnos.exists())

    def test_fecha_sin_malla_400(self):
        resp = self._copiar(self._dia(3))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('fecha_origen', resp.data)
        self.assertIn('No hay malla', str(resp.data['fecha_origen']))
        self.assertFalse(self.destino.faenas.exists())

    def test_malla_origen_sin_faenas_400(self):
        vacia = self._malla(self._dia(4))
        resp = self._copiar(vacia.fecha)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('no tiene faenas', str(resp.data['fecha_origen']))

    def test_misma_malla_400(self):
        resp = self._copiar(self.destino.fecha)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('misma malla', str(resp.data['fecha_origen']))

    def test_fecha_origen_obligatoria_y_valida(self):
        for datos in ({}, {'fecha_origen': '2026-13-45'}, {'fecha_origen': 'ayer'}):
            with self.subTest(datos=datos):
                resp = self.client.post(self._url(), datos, format='json')
                self.assertEqual(resp.status_code, 400)
                self.assertIn('fecha_origen', resp.data)

    def test_malla_destino_inexistente_404(self):
        resp = self.client.post('/api/mallas/999999/copiar-faenas/', {'fecha_origen': self._dia(5).isoformat()},
                                format='json')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(self.client.get('/api/mallas/999999/copiar-faenas/').status_code, 404)

    # ---------------------------------------------------------------- opciones

    def test_opciones_sugiere_la_anterior_mas_cercana_con_faenas(self):
        vieja = self._malla_con_faenas(self._dia(2), 'Terminal viejo')
        anterior = self._malla_con_faenas(self._dia(5), 'Terminal 1')
        futura = self._malla_con_faenas(self._dia(20), 'Terminal futuro')
        self._malla(self._dia(6))  # más cercana, pero sin faenas: no se ofrece
        resp = self.client.get(self._url())
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['puede_copiar'])
        self.assertEqual(resp.data['sugerida'], anterior.fecha)
        self.assertEqual([f['fecha'] for f in resp.data['fechas']], [futura.fecha, anterior.fecha, vieja.fecha])
        self.assertEqual(resp.data['fechas'][1]['faenas'], 2 + 1)
        self.assertEqual(resp.data['fechas'][1]['id_malla'], anterior.pk)

    def test_opciones_sin_mallas_con_faenas(self):
        resp = self.client.get(self._url())
        self.assertEqual(resp.data, {'puede_copiar': True, 'sugerida': None, 'fechas': []})

    def test_opciones_de_una_malla_con_faenas_no_permite_copiar(self):
        self._malla_con_faenas(self._dia(5), 'Terminal 1')
        faena_de(self.destino, self.primero, 'Propia')
        self.assertFalse(self.client.get(self._url()).data['puede_copiar'])

    # ---------------------------------------------------------------- permisos

    def test_trabajador_y_administrador_reciben_403(self):
        origen = self._malla_con_faenas(self._dia(5), 'Terminal 1')
        admin = Usuario.objects.create_user(
            'admin-copia@test.cl', _rut_valido(), 'Ada', 'Admin', 'clave-segura-123',
            id_rol=Rol.objects.get(pk=Roles.ADMINISTRADOR),
        )
        for usuario in (self._trabajador(), admin):
            with self.subTest(rol=usuario.id_rol_id):
                self.client.force_authenticate(usuario)
                self.assertEqual(self.client.get(self._url()).status_code, 403)
                self.assertEqual(self._copiar(origen.fecha).status_code, 403)
        self.assertFalse(self.destino.faenas.exists())

    def test_sin_sesion_401(self):
        origen = self._malla_con_faenas(self._dia(5), 'Terminal 1')
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self._url()).status_code, 401)
        self.assertEqual(self._copiar(origen.fecha).status_code, 401)
        self.assertFalse(self.destino.faenas.exists())


class ServiciosFaenaTests(_BaseMalla, TestCase):
    def setUp(self):
        self._preparar()
        self.malla = self._malla(date(2030, 2, 1))
        self.naves = Area.objects.get(pk=1)

    def _crear(self, nombre, bloque=None, area=None, malla=None):
        return crear_faena(malla or self.malla, bloque or self.primero, nombre, area, actor=self.actor)

    # --- crear / editar ---

    def test_crear_normaliza_espacios_y_va_al_final(self):
        a = self._crear('  Terminal   1 ', area=self.naves)
        b = self._crear('Buque María')
        self.assertEqual(a.nombre, 'Terminal 1')
        self.assertEqual(a.id_area, self.naves)
        self.assertIsNone(b.id_area)
        self.assertGreater(b.orden, a.orden)

    def test_nombre_duplicado_en_el_mismo_turno_se_rechaza(self):
        self._crear('Terminal 1')
        for repetido in ('Terminal 1', 'terminal 1', ' TERMINAL  1 '):
            with self.subTest(repetido=repetido), self.assertRaises(ValidationError) as ctx:
                self._crear(repetido)
            self.assertIn('nombre', ctx.exception.detail)
        self.assertEqual(Faena.objects.filter(id_malla=self.malla, id_bloque=self.primero).count(), 1)

    def test_nombre_duplicado_con_tildes_y_otras_mayusculas_se_rechaza(self):
        # En SQLite LOWER() no convierte letras con tilde: la validación no depende de eso.
        self._crear('Buque María')
        for repetido in ('BUQUE MARÍA', 'buque maría'):
            with self.subTest(repetido=repetido), self.assertRaises(ValidationError):
                self._crear(repetido)
        f = self._crear('Ñandú')
        editar_faena(f, nombre='ÑANDÚ', actor=self.actor)  # su propio nombre: permitido
        with self.assertRaises(ValidationError):
            editar_faena(f, nombre='BUQUE MARÍA', actor=self.actor)

    def test_mismo_nombre_en_otro_turno_u_otra_malla_se_permite(self):
        self._crear('Terminal 1')
        self._crear('Terminal 1', bloque=self.segundo)
        self._crear('Terminal 1', malla=self._malla(date(2030, 2, 2)))
        self.assertEqual(Faena.objects.filter(nombre='Terminal 1').count(), 3)

    def test_nombre_vacio_se_rechaza(self):
        with self.assertRaises(ValidationError) as ctx:
            self._crear('   ')
        self.assertIn('nombre', ctx.exception.detail)

    def test_renombrar_y_cambiar_area(self):
        f = self._crear('Terminal 1', area=self.naves)
        self._crear('Buque María')
        editar_faena(f, nombre='terminal 1', area=None, actor=self.actor)  # su propio nombre con otras mayúsculas
        f.refresh_from_db()
        self.assertEqual((f.nombre, f.id_area), ('terminal 1', None))
        with self.assertRaises(ValidationError) as ctx:
            editar_faena(f, nombre='Buque María', actor=self.actor)
        self.assertIn('nombre', ctx.exception.detail)

    # --- reordenar ---

    def test_mover_faena_intercambia_con_la_vecina(self):
        a, b, c = (self._crear(n) for n in ('A', 'B', 'C'))
        otra = self._crear('X', bloque=self.segundo)
        mover_faena(c, -1, actor=self.actor)
        orden = list(Faena.objects.filter(id_malla=self.malla, id_bloque=self.primero).values_list('nombre', flat=True))
        self.assertEqual(orden, ['A', 'C', 'B'])
        mover_faena(a, 1, actor=self.actor)
        orden = list(Faena.objects.filter(id_malla=self.malla, id_bloque=self.primero).values_list('nombre', flat=True))
        self.assertEqual(orden, ['C', 'A', 'B'])
        otra.refresh_from_db()
        self.assertEqual(otra.orden, 1)  # el otro bloque no se toca

    def test_mover_en_el_borde_se_rechaza(self):
        a = self._crear('A')
        self._crear('B')
        with self.assertRaises(ValidationError):
            mover_faena(a, -1, actor=self.actor)
        with self.assertRaises(ValidationError):
            mover_faena(a, 2, actor=self.actor)

    # --- puestos y cupos ---

    def test_agregar_puesto_cupos_y_repetido(self):
        f = self._crear('Terminal 1')
        t = agregar_puesto(f, self.puesto, 4, actor=self.actor)
        self.assertEqual((t.id_malla_id, t.id_bloque_id, t.cupos), (self.malla.pk, self.primero.pk, 4))
        with self.assertRaises(ValidationError) as ctx:
            agregar_puesto(f, self.puesto, 2, actor=self.actor)
        self.assertIn('id_puesto', ctx.exception.detail)
        for cupos in (0, 1000):
            with self.subTest(cupos=cupos), self.assertRaises(ValidationError):
                agregar_puesto(f, Puesto.objects.create(nombre_puesto=f'P{cupos}'), cupos, actor=self.actor)
        cambiar_cupos(t, 9, actor=self.actor)
        t.refresh_from_db()
        self.assertEqual(t.cupos, 9)
        with self.assertRaises(ValidationError):
            cambiar_cupos(t, 0, actor=self.actor)

    def test_editar_en_malla_publicada(self):
        publicada = self._malla(date(2030, 2, 3), publicada=True)
        f = self._crear('Buque María', malla=publicada)
        t = agregar_puesto(f, self.puesto, 2, actor=self.actor)
        editar_faena(f, nombre='Buque María II', actor=self.actor)
        cambiar_cupos(t, 3, actor=self.actor)
        # Y se puede asignar en el puesto nuevo de la malla publicada.
        from .services import asignar_usuario
        a = asignar_usuario(t, self._trabajador(), actor=self.actor)
        self.assertEqual(a.estado, Asignacion.Estados.CONFIRMADO)

    # --- eliminar ---

    def test_eliminar_faena_bloqueado_con_asignaciones_activas(self):
        f = self._crear('Terminal 1')
        t = agregar_puesto(f, self.puesto, 3, actor=self.actor)
        self._asignacion(t, self._trabajador())
        self._asignacion(t, self._trabajador())
        with self.assertRaises(ValidationError) as ctx:
            eliminar_faena(f, actor=self.actor)
        self.assertIn('2 asignación(es) activa(s)', _texto(ctx))
        self.assertTrue(Faena.objects.filter(pk=f.pk).exists())
        with self.assertRaises(ValidationError) as ctx:
            quitar_puesto(t, actor=self.actor)
        self.assertIn('2 asignación(es) activa(s)', _texto(ctx))

    def test_eliminar_faena_bloqueado_con_historial(self):
        f = self._crear('Terminal 1')
        t = agregar_puesto(f, self.puesto, 3, actor=self.actor)
        self._asignacion(t, self._trabajador(), estado=Asignacion.Estados.REEMPLAZADO)
        with self.assertRaises(ValidationError) as ctx:
            eliminar_faena(f, actor=self.actor)
        self.assertIn('historial', _texto(ctx))
        with self.assertRaises(ValidationError):
            quitar_puesto(t, actor=self.actor)

    def test_eliminar_faena_sin_asignaciones_borra_sus_puestos(self):
        f = self._crear('Terminal 1')
        t = agregar_puesto(f, self.puesto, 3, actor=self.actor)
        eliminar_faena(f, actor=self.actor)
        self.assertFalse(Faena.objects.filter(pk=f.pk).exists())
        self.assertFalse(Turno.objects.filter(pk=t.pk).exists())

    def test_quitar_puesto_sin_asignaciones(self):
        f = self._crear('Terminal 1')
        t = agregar_puesto(f, self.puesto, 3, actor=self.actor)
        quitar_puesto(t, actor=self.actor)
        self.assertFalse(Turno.objects.filter(pk=t.pk).exists())
        self.assertTrue(Faena.objects.filter(pk=f.pk).exists())

    # --- coherencia turno / faena ---

    def test_turno_rechaza_faena_de_otra_malla_u_otro_bloque(self):
        f = self._crear('Terminal 1')
        otra_malla = self._malla(date(2030, 2, 9))
        with self.assertRaises(FaenaInconsistente):
            Turno.objects.create(id_faena=f, id_malla=otra_malla, id_puesto=self.puesto, cupos=1)
        with self.assertRaises(FaenaInconsistente):
            Turno.objects.create(id_faena=f, id_bloque=self.segundo, id_puesto=self.puesto, cupos=1)
        t = Turno.objects.create(id_faena=f, id_puesto=self.puesto, cupos=1)
        self.assertEqual((t.id_malla_id, t.id_bloque_id), (self.malla.pk, self.primero.pk))

    # --- mover entre faenas ---

    def test_mover_asignacion_entre_faenas_del_mismo_bloque(self):
        origen = agregar_puesto(self._crear('Terminal 1'), self.puesto, 2, actor=self.actor)
        destino = agregar_puesto(self._crear('Buque María'), self.puesto, 2, actor=self.actor)
        a = self._asignacion(origen, self._trabajador())
        movida = mover_asignacion(a, destino, actor=self.actor)
        self.assertEqual(movida.id_turno_id, destino.pk)

    def test_mover_asignacion_a_faena_de_otro_bloque(self):
        origen = agregar_puesto(self._crear('Terminal 1'), self.puesto, 2, actor=self.actor)
        destino = agregar_puesto(self._crear('Tracto', bloque=self.segundo), self.puesto, 2, actor=self.actor)
        a = self._asignacion(origen, self._trabajador())
        movida = mover_asignacion(a, destino, actor=self.actor)
        self.assertEqual(movida.id_turno.id_faena.nombre, 'Tracto')


class FaenasApiTests(_BaseMalla, APITestCase):
    """CRUD de faenas y puestos por API (permiso de planificar)."""

    def setUp(self):
        self._preparar()
        self.client.force_authenticate(self.actor)
        self.malla = self._malla(date(2030, 3, 1))
        self.naves = Area.objects.get(pk=1)

    def _crear(self, nombre, bloque=None, area=None, malla=None):
        datos = {'id_malla': (malla or self.malla).pk, 'id_bloque': (bloque or self.primero).pk, 'nombre': nombre}
        if area is not None:
            datos['id_area'] = area.pk
        return self.client.post('/api/faenas/', datos, format='json')

    def _detalle(self, malla=None):
        resp = self.client.get(f'/api/mallas/{(malla or self.malla).pk}/')
        self.assertEqual(resp.status_code, 200)
        return resp.data

    def test_catalogo_de_areas(self):
        resp = self.client.get('/api/areas/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([a['id_area'] for a in resp.data], [1, 2, 3])

    def test_crear_faena_vacia_aparece_en_la_malla(self):
        resp = self._crear('Buque María', area=self.naves)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual((resp.data['nombre'], resp.data['area']), ('Buque María', 'Naves y Embarcaciones'))
        faenas = self._detalle()['faenas']
        self.assertEqual([(f['nombre'], f['id_bloque']) for f in faenas], [('Buque María', self.primero.pk)])

    def test_nombre_duplicado_en_la_misma_malla_y_turno_responde_400(self):
        self._crear('Terminal 1')
        resp = self._crear('terminal 1')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('nombre', resp.data)
        self.assertEqual(self._crear('Terminal 1', bloque=self.segundo).status_code, 201)

    def test_nombre_vacio_responde_400(self):
        resp = self._crear('   ')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('nombre', resp.data)

    def test_renombrar_cambiar_area_y_reordenar(self):
        a = self._crear('A', area=self.naves).data
        b = self._crear('B').data
        resp = self.client.patch(f'/api/faenas/{a["id_faena"]}/', {'nombre': 'Terminal 1', 'id_area': None}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual((resp.data['nombre'], resp.data['id_area']), ('Terminal 1', None))
        self.assertEqual(self.client.patch(f'/api/faenas/{a["id_faena"]}/', {}, format='json').status_code, 400)
        resp = self.client.patch(f'/api/faenas/{a["id_faena"]}/', {'nombre': 'b'}, format='json')
        self.assertEqual(resp.status_code, 400)

        resp = self.client.post(f'/api/faenas/{b["id_faena"]}/mover/', {'sentido': -1}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([f['nombre'] for f in resp.data], ['B', 'Terminal 1'])
        resp = self.client.post(f'/api/faenas/{b["id_faena"]}/mover/', {'sentido': -1}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_puestos_y_cupos_por_api(self):
        f = self._crear('Terminal 1').data
        resp = self.client.post('/api/turnos/', {
            'id_faena': f['id_faena'], 'id_puesto': self.puesto.pk, 'cupos': 4,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual((resp.data['faena'], resp.data['cupos'], resp.data['id_bloque']),
                         ('Terminal 1', 4, self.primero.pk))
        id_turno = resp.data['id_turno']

        repetido = self.client.post('/api/turnos/', {
            'id_faena': f['id_faena'], 'id_puesto': self.puesto.pk, 'cupos': 1,
        }, format='json')
        self.assertEqual(repetido.status_code, 400)
        self.assertIn('id_puesto', repetido.data)

        self.assertEqual(self.client.patch(f'/api/turnos/{id_turno}/', {'cupos': 0}, format='json').status_code, 400)
        resp = self.client.patch(f'/api/turnos/{id_turno}/', {'cupos': 7}, format='json')
        self.assertEqual((resp.status_code, resp.data['cupos']), (200, 7))

        turnos = self._detalle()['turnos']
        self.assertEqual([(t['faena'], t['cupos']) for t in turnos], [('Terminal 1', 7)])

        self.assertEqual(self.client.delete(f'/api/turnos/{id_turno}/').status_code, 204)
        self.assertFalse(Turno.objects.filter(pk=id_turno).exists())

    def test_eliminar_faena_con_asignaciones_responde_400_con_el_mensaje(self):
        f = self._crear('Terminal 1').data
        faena = Faena.objects.get(pk=f['id_faena'])
        turno = turno_de(self.malla, self.primero, self.puesto, faena=faena, cupos=3)
        self._asignacion(turno, self._trabajador())

        resp = self.client.delete(f'/api/faenas/{faena.pk}/')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('1 asignación(es) activa(s)', str(resp.data))
        self.assertTrue(Faena.objects.filter(pk=faena.pk).exists())
        resp = self.client.delete(f'/api/turnos/{turno.pk}/')
        self.assertEqual(resp.status_code, 400)

        Asignacion.objects.filter(id_turno=turno).delete()
        self.assertEqual(self.client.delete(f'/api/faenas/{faena.pk}/').status_code, 204)
        self.assertFalse(Faena.objects.filter(pk=faena.pk).exists())

    def test_funciona_en_malla_publicada(self):
        publicada = self._malla(date(2030, 3, 2), publicada=True)
        resp = self._crear('Buque María', malla=publicada)
        self.assertEqual(resp.status_code, 201)
        resp = self.client.post('/api/turnos/', {
            'id_faena': resp.data['id_faena'], 'id_puesto': self.puesto.pk, 'cupos': 2,
        }, format='json')
        self.assertEqual(resp.status_code, 201)

    def test_mover_asignacion_entre_faenas_por_api(self):
        f1 = Faena.objects.get(pk=self._crear('Terminal 1').data['id_faena'])
        f2 = Faena.objects.get(pk=self._crear('Buque María').data['id_faena'])
        origen = turno_de(self.malla, self.primero, self.puesto, faena=f1)
        destino = turno_de(self.malla, self.primero, self.puesto, faena=f2)
        a = self._asignacion(origen, self._trabajador())
        resp = self.client.post(f'/api/asignaciones/{a.pk}/mover/', {'id_turno': destino.pk}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        a.refresh_from_db()
        self.assertEqual(a.id_turno_id, destino.pk)

    def test_trabajador_no_puede_editar_faenas_ni_puestos(self):
        f = self._crear('Terminal 1').data
        turno = turno_de(self.malla, self.primero, self.puesto, faena=Faena.objects.get(pk=f['id_faena']))
        self.client.force_authenticate(self._trabajador())
        url_f = f'/api/faenas/{f["id_faena"]}/'
        llamadas = [
            self.client.get('/api/areas/'),
            self._crear('Otra'),
            self.client.patch(url_f, {'nombre': 'X'}, format='json'),
            self.client.post(f'{url_f}mover/', {'sentido': 1}, format='json'),
            self.client.delete(url_f),
            self.client.post('/api/turnos/', {'id_faena': f['id_faena'], 'id_puesto': self.puesto.pk, 'cupos': 1},
                             format='json'),
            self.client.patch(f'/api/turnos/{turno.pk}/', {'cupos': 3}, format='json'),
            self.client.delete(f'/api/turnos/{turno.pk}/'),
        ]
        self.assertEqual([r.status_code for r in llamadas], [403] * len(llamadas))
        self.assertTrue(Faena.objects.filter(pk=f['id_faena']).exists())
