"""RF-14: horario por rango (GET /api/horario/rango/?desde=&hasta=), base de las
vistas de semana, mes y rango personalizado."""
import json
from datetime import date, time, timedelta

from rest_framework.test import APITestCase

from .consultas_horario import SIN_TURNOS
from .models import Malla
from .serializers_horario import MAX_DIAS_RANGO
from .tests_horario_semana import CAMPOS_PRIVADOS, HorarioBase, _claves, _fila, _grupos, _ordenes

URL_RANGO = '/api/horario/rango/'
URL_SEMANA = '/api/horario/semana/'
INICIO_MES = date(2026, 12, 1)
FIN_MES = date(2026, 12, 31)
CAMPOS_TICKET = {'id_bloque', 'orden', 'faena', 'area', 'maquina'}


def _iso(fecha):
    return fecha.isoformat()


class HorarioRangoTests(HorarioBase, APITestCase):

    def _rango(self, usuario, desde, hasta):
        self.client.force_authenticate(usuario)
        params = {}
        if desde is not None:
            params['desde'] = _iso(desde) if isinstance(desde, date) else desde
        if hasta is not None:
            params['hasta'] = _iso(hasta) if isinstance(hasta, date) else hasta
        return self.client.get(URL_RANGO, params)

    def _dia_mes(self, n):
        return INICIO_MES + timedelta(days=n)

    # ------------------------------------------------------------ 1. rango y límites

    def test_mes_completo_devuelve_cada_dia(self):
        resp = self._rango(self.trabajador, INICIO_MES, FIN_MES)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual((resp.data['desde'], resp.data['hasta']), (_iso(INICIO_MES), _iso(FIN_MES)))
        self.assertEqual(len(resp.data['dias']), 31)
        self.assertEqual(len(resp.data['mis_dias']), 31)
        self.assertEqual(resp.data['dias'][-1]['fecha'], _iso(FIN_MES))

    def test_rango_no_se_normaliza_al_lunes(self):
        # 2026-12-02 es miércoles: el rango empieza ahí, no en el lunes.
        resp = self._rango(self.encargado, self._dia_mes(1), self._dia_mes(3))
        self.assertEqual([d['fecha'] for d in resp.data['dias']],
                         [_iso(self._dia_mes(i)) for i in (1, 2, 3)])

    def test_un_solo_dia(self):
        resp = self._rango(self.encargado, INICIO_MES, INICIO_MES)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data['dias']), 1)

    def test_62_dias_se_acepta_y_63_no(self):
        self.assertEqual(MAX_DIAS_RANGO, 62)
        ok = self._rango(self.encargado, INICIO_MES, self._dia_mes(61))
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(len(ok.data['dias']), 62)
        resp = self._rango(self.encargado, INICIO_MES, self._dia_mes(62))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('62 días', str(resp.data))

    def test_fechas_obligatorias(self):
        for desde, hasta in ((None, FIN_MES), (INICIO_MES, None), (None, None)):
            with self.subTest(desde=desde, hasta=hasta):
                self.assertEqual(self._rango(self.trabajador, desde, hasta).status_code, 400)

    def test_desde_posterior_a_hasta_400(self):
        self.assertEqual(self._rango(self.trabajador, FIN_MES, INICIO_MES).status_code, 400)

    def test_fecha_invalida_400(self):
        self.assertEqual(self._rango(self.trabajador, '01-12-2026', FIN_MES).status_code, 400)

    def test_sin_autenticacion_401_y_sin_rol_403(self):
        self.assertEqual(self.client.get(URL_RANGO).status_code, 401)
        resp = self._rango(self._usuario('sinrol'), INICIO_MES, FIN_MES)
        self.assertEqual(resp.status_code, 403)

    def test_semana_es_atajo_del_rango(self):
        lunes = date(2026, 11, 16)
        malla = self._malla(lunes)
        self._asignar(self._turno(malla, self.bloque1), self.trabajador)
        for usuario in (self.trabajador, self.encargado):
            with self.subTest(usuario=usuario.nombres):
                self.client.force_authenticate(usuario)
                semana = self.client.get(URL_SEMANA, {'desde': _iso(lunes + timedelta(days=3))}).data
                rango = self._rango(usuario, lunes, lunes + timedelta(days=6)).data
                semana.pop('generado_en')
                rango.pop('generado_en')
                self.assertEqual(json.loads(json.dumps(semana)), json.loads(json.dumps(rango)))

    # ------------------------------------------------------------ 2. nocturno en el borde

    def test_nocturno_del_dia_previo_se_ve_como_salida_del_primer_dia(self):
        previo = self._malla(INICIO_MES - timedelta(days=1))
        self._asignar(self._turno(previo, self.bloque3), self.trabajador)

        mis_dias = self._rango(self.trabajador, INICIO_MES, self._dia_mes(6)).data['mis_dias']
        self.assertEqual(mis_dias[0]['sale_de_nocturno'], '07:00')
        self.assertEqual(mis_dias[0]['turnos'], [])
        self.assertNotIn(_iso(previo.fecha), [d['fecha'] for d in mis_dias])

        # En la matriz solo cuentan los días del rango.
        data = self._rango(self.encargado, INICIO_MES, self._dia_mes(6)).data
        self.assertIn(SIN_TURNOS, _grupos(data))
        self.assertNotIn('Capataz', _grupos(data))

    def test_nocturno_del_ultimo_dia_queda_en_ese_dia(self):
        ultimo = self._malla(FIN_MES)
        self._asignar(self._turno(ultimo, self.bloque3), self.trabajador)

        mis_dias = self._rango(self.trabajador, INICIO_MES, FIN_MES).data['mis_dias']
        noche = mis_dias[-1]['turnos'][0]
        self.assertEqual((noche['orden'], noche['fecha_termino']), (3, _iso(FIN_MES + timedelta(days=1))))
        self.assertTrue(noche['cruza_medianoche'])

        data = self._rango(self.encargado, INICIO_MES, FIN_MES).data
        self.assertEqual(_ordenes(_fila(data, 'Capataz', self.trabajador))[-1], [3])

    # ------------------------------------------------------------ 3. borradores

    def test_borrador_solo_para_quien_planifica(self):
        publicada = self._malla(INICIO_MES)
        borrador = self._malla(self._dia_mes(1), publicada=False)
        self._asignar(self._turno(publicada, self.bloque1), self.trabajador)
        self._asignar(self._turno(borrador, self.bloque2), self.trabajador)
        rango = (INICIO_MES, self._dia_mes(6))

        encargado = self._rango(self.encargado, *rango).data
        self.assertTrue(encargado['puede_editar'])
        self.assertEqual([d['visible'] for d in encargado['dias']][:2], [True, True])
        self.assertEqual(_ordenes(_fila(encargado, 'Capataz', self.trabajador))[:2], [[1], [2]])

        admin = self._rango(self.admin, *rango).data
        self.assertFalse(admin['puede_editar'])
        self.assertEqual([d['visible'] for d in admin['dias']][:2], [True, False])
        self.assertEqual(admin['dias'][1]['malla']['estado'], 'borrador')
        self.assertEqual(_ordenes(_fila(admin, 'Capataz', self.trabajador))[:2], [[1], []])

        trabajador = self._rango(self.trabajador, *rango).data
        self.assertEqual([d['estado'] for d in trabajador['mis_dias']][:3], ['turno', 'no_publicada', 'sin_malla'])
        self.assertEqual(trabajador['mis_dias'][1]['turnos'], [])

    def test_solo_borradores_cuentan_como_sin_turnos_para_admin(self):
        borrador = self._malla(self._dia_mes(4), publicada=False)
        self._asignar(self._turno(borrador, self.bloque1), self.trabajador)
        data = self._rango(self.admin, INICIO_MES, FIN_MES).data
        codigos = [f['codigo'] for f in _grupos(data)[SIN_TURNOS]['trabajadores']]
        self.assertIn(str(self.trabajador.pk), codigos)

    # ------------------------------------------------------------ 4. privacidad

    def test_trabajador_solo_ve_lo_suyo(self):
        malla = self._malla(self._dia_mes(2))
        turno = self._turno(malla, self.bloque1)
        self._asignar(turno, self.trabajador)
        self._asignar(self._turno(malla, self.bloque2, puesto=self.operador), self.otro)

        resp = self._rango(self.trabajador, INICIO_MES, FIN_MES)
        self.assertIsNone(resp.data['matriz'])
        self.assertEqual([t['orden'] for t in resp.data['mis_dias'][2]['turnos']], [1])
        texto = json.dumps(resp.data, default=str)
        self.assertNotIn(self.otro.nombres, texto)
        self.assertNotIn(self.operador.nombre_puesto, texto)

    def test_ningun_rol_recibe_campos_privados(self):
        malla = self._malla(self._dia_mes(5))
        self._asignar(self._turno(malla, self.bloque1, maquina=self.payloader), self.trabajador)
        for usuario in (self.trabajador, self.encargado, self.admin):
            with self.subTest(usuario=usuario.nombres):
                data = self._rango(usuario, INICIO_MES, FIN_MES).data
                self.assertFalse(_claves(json.loads(json.dumps(data, default=str))) & CAMPOS_PRIVADOS)
                self.assertNotIn(self.trabajador.telefono, json.dumps(data, default=str))

    # ------------------------------------------------------------ 5. tickets

    def test_formato_del_ticket(self):
        malla = self._malla(self._dia_mes(3))
        self._asignar(self._turno(malla, self.bloque3, area=self.almacenes), self.trabajador)
        self._asignar(self._turno(malla, self.bloque1, maquina=self.payloader), self.trabajador)

        data = self._rango(self.encargado, INICIO_MES, FIN_MES).data
        dia = _fila(data, 'Capataz', self.trabajador)['turnos'][3]
        self.assertEqual([set(t) for t in dia], [CAMPOS_TICKET, CAMPOS_TICKET])
        # Ordenados por turno; la faena es el nombre real, el área y la máquina si las hay.
        self.assertEqual(dict(dia[0]), {
            'id_bloque': self.bloque1.id_bloque, 'orden': 1, 'faena': self.naves.nombre_area,
            'area': self.naves.nombre_area, 'maquina': 'Payloader',
        })
        self.assertEqual(dict(dia[1]), {
            'id_bloque': self.bloque3.id_bloque, 'orden': 3, 'faena': self.almacenes.nombre_area,
            'area': self.almacenes.nombre_area, 'maquina': None,
        })
        self.assertTrue(all(d == [] for i, d in enumerate(_fila(data, 'Capataz', self.trabajador)['turnos']) if i != 3))

    def test_horas_del_ticket_salen_de_bloques(self):
        # Las horas no viajan en el ticket: el frontend las busca en `bloques`.
        self._bloque(1, 'primer_turno', time(8), time(15, 30))
        self._bloque(3, 'tercer_turno', time(23), time(6, 30))
        malla = self._malla(INICIO_MES)
        self._asignar(self._turno(malla, self.bloque1), self.trabajador)

        data = self._rango(self.encargado, INICIO_MES, INICIO_MES).data
        bloques = {b['id_bloque']: b for b in data['bloques']}
        ticket = _fila(data, 'Capataz', self.trabajador)['turnos'][0][0]
        bloque = bloques[ticket['id_bloque']]
        self.assertEqual((bloque['hora_inicio'], bloque['hora_termino']), ('08:00', '15:30'))
        noche = bloques[self.bloque3.id_bloque]
        self.assertEqual((noche['hora_inicio'], noche['hora_termino'], noche['cruza_medianoche']),
                         ('23:00', '06:30', True))

    # ------------------------------------------------------------ 6. consultas

    def test_consultas_fijas_con_31_dias(self):
        mallas = [self._malla(self._dia_mes(i)) for i in range(31)]
        turnos = [self._turno(m, self.bloque1) for m in mallas]
        self._asignar(turnos[0], self.trabajador)
        self._asignar(turnos[0], self.otro)

        def medir():
            self.client.force_authenticate(self.trabajador)
            with self.assertNumQueries(3):
                self.client.get(URL_RANGO, {'desde': _iso(INICIO_MES), 'hasta': _iso(FIN_MES)})
            self.client.force_authenticate(self.encargado)
            with self.assertNumQueries(4):
                return self.client.get(URL_RANGO, {'desde': _iso(INICIO_MES), 'hasta': _iso(FIN_MES)})

        medir()

        for i in range(10):
            extra = self._usuario(f'extra{i}', self.trabajador.id_rol_id)
            for turno in turnos:
                self._asignar(turno, extra)
        for turno in turnos[1:]:
            self._asignar(turno, self.trabajador)
        Malla.objects.filter(pk=mallas[10].pk).update(estado=Malla.Estados.BORRADOR)

        resp = medir()
        self.assertEqual(len(_grupos(resp.data)['Capataz']['trabajadores']), 12)
