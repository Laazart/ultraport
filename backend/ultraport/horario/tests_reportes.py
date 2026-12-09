"""RF-19 (malla exportable), RF-20 (filtro por fechas) y RF-21 (reporte de ausencias).

PDF y Excel. Para buscar texto en el PDF se desactiva la compresión de
ReportLab (las celdas quedan como texto plano en el flujo de la página).
"""
import json
from datetime import date
from io import BytesIO
from itertools import count
from unittest import mock

from openpyxl import load_workbook
from rest_framework.test import APITestCase

from usuarios.models import Contrato, Puesto, Rol, Usuario
from usuarios.permissions import Roles
from usuarios.tests import contrato_de_tipo
from usuarios.validar_rut import calcular_digito_verificador
from .models import Area, Asignacion, BloqueTurno, Malla, NotificacionInasistencia, Turno
from .reportes import CONTENT_TYPE_PDF, CONTENT_TYPE_XLSX, SIN_ASIGNAR
from .fabricas_test import faena_de, turno_de

FECHA = date(2026, 11, 20)
_ruts = count(80000000)


def _rut():
    cuerpo = str(next(_ruts))
    return f'{cuerpo}-{calcular_digito_verificador(cuerpo)}'


def _sin_compresion():
    return mock.patch('reportlab.rl_config.pageCompression', 0)


def _textos_xlsx(resp):
    hoja = load_workbook(BytesIO(resp.content)).active
    return [
        '' if v is None else str(v)
        for fila in hoja.iter_rows(values_only=True) for v in fila
    ]


def _encabezado_xlsx(resp):
    hoja = load_workbook(BytesIO(resp.content)).active
    return [c for c in next(hoja.iter_rows(min_row=4, max_row=4, values_only=True)) if c]


class _BaseReportes(APITestCase):
    def setUp(self):
        self.contrato = contrato_de_tipo('eventual')
        self.admin = self._usuario(Roles.ADMINISTRADOR, 'admin', 'Ada', 'Admin')
        self.encargado = self._usuario(Roles.PLANIFICADOR, 'encargado', 'Ana', 'Planificadora')
        self.trabajador = self._usuario(Roles.TRABAJADOR, 'yo', 'Juan', 'Pérez')
        self.companero = self._usuario(Roles.TRABAJADOR, 'companero', 'Carla', 'Muñoz')

    def _usuario(self, rol, alias, nombres, apellidos):
        return Usuario.objects.create_user(
            f'{alias}@reportes.cl', _rut(), nombres, apellidos, 'clave-segura-123',
            id_rol=Rol.objects.get(pk=rol), id_contrato=self.contrato,
        )

    def _get(self, usuario, url, **params):
        self.client.force_authenticate(usuario)
        return self.client.get(url, params)


class ReporteMallaTests(_BaseReportes):
    """RF-19 y privacidad de la exportación descargable por un trabajador."""

    def setUp(self):
        super().setUp()
        self.malla = Malla.objects.create(fecha=FECHA, estado=Malla.Estados.PUBLICADA)
        area = Area.objects.create(nombre_area='Muelle reportes')
        puesto = Puesto.objects.create(nombre_puesto='Operador reportes')
        primero = BloqueTurno.objects.get(orden_secuencia=1)
        tercero = BloqueTurno.objects.get(orden_secuencia=3)
        turno = turno_de(self.malla, primero, puesto, area=area, cupos=2)
        turno_noche = turno_de(self.malla, tercero, puesto, area=area, cupos=1)
        for usuario in (self.trabajador, self.companero):
            Asignacion.objects.create(
                id_turno=turno, id_usuario=usuario, estado=Asignacion.Estados.CONFIRMADO)
        self.nocturno = self._usuario(Roles.TRABAJADOR, 'nocturno', 'Pedro', 'Nocturno')
        Asignacion.objects.create(
            id_turno=turno_noche, id_usuario=self.nocturno, estado=Asignacion.Estados.CONFIRMADO)

    def _url(self, formato, pk=None):
        return f'/api/reportes/malla/{pk or self.malla.pk}/{formato}/'

    def _faenas_ordenadas(self):
        """Dos faenas antes de "Muelle reportes" en el 1° turno: Terminal 1 y Buque Maria (sin área)."""
        primero = BloqueTurno.objects.get(orden_secuencia=1)
        puesto = Puesto.objects.create(nombre_puesto='Portalonero reportes')
        buque = faena_de(self.malla, primero, 'Buque Maria', None, orden=1)
        terminal = faena_de(
            self.malla, primero, 'Terminal 1', Area.objects.create(nombre_area='Patio reportes'), orden=0)
        turno_de(self.malla, primero, puesto, faena=buque)
        turno_de(self.malla, primero, puesto, faena=terminal)

    def test_xlsx_columnas_faena_y_area_en_orden_de_faenas(self):
        self._faenas_ordenadas()
        resp = self._get(self.encargado, self._url('xlsx'))
        self.assertEqual(_encabezado_xlsx(resp)[:5], ['Bloque', 'Horario', 'Faena', 'Área', 'Cupos'])
        hoja = load_workbook(BytesIO(resp.content)).active
        filas = [(f[0], f[2], f[3]) for f in hoja.iter_rows(min_row=5, values_only=True)]
        primer_bloque = filas[0][0]
        faenas = list(dict.fromkeys((faena, area) for bloque, faena, area in filas if bloque == primer_bloque))
        self.assertEqual(faenas, [
            ('Terminal 1', 'Patio reportes'),
            ('Buque Maria', None),
            ('Muelle reportes', 'Muelle reportes'),
        ])

    def test_pdf_encabezado_por_faena_en_su_orden(self):
        self._faenas_ordenadas()
        with _sin_compresion():
            contenido = self._get(self.encargado, self._url('pdf')).content
        posiciones = [contenido.find(t) for t in (b'TERMINAL 1', b'BUQUE MARIA', b'MUELLE REPORTES')]
        self.assertNotIn(-1, posiciones)
        self.assertEqual(posiciones, sorted(posiciones))
        self.assertIn(b'Patio reportes', contenido)
        self.assertNotIn(rb'Sin \341rea', contenido)  # "Sin área" tal como lo escribe el PDF

    def test_pdf_responde_200_con_content_type_pdf(self):
        resp = self._get(self.encargado, self._url('pdf'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], CONTENT_TYPE_PDF)
        self.assertTrue(resp.content.startswith(b'%PDF'))
        self.assertIn('.pdf', resp['Content-Disposition'])

    def test_xlsx_responde_200_con_content_type_xlsx(self):
        resp = self._get(self.encargado, self._url('xlsx'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], CONTENT_TYPE_XLSX)
        self.assertIn('.xlsx', resp['Content-Disposition'])

    def test_xlsx_incluye_nombre_rut_y_correo_para_encargado(self):
        textos = _textos_xlsx(self._get(self.encargado, self._url('xlsx')))
        for u in (self.trabajador, self.companero):
            self.assertIn(f'{u.nombres} {u.apellidos}', textos)
            self.assertIn(u.rut, textos)
            self.assertIn(u.correo, textos)

    def test_pdf_incluye_nombre_rut_y_correo_para_encargado(self):
        with _sin_compresion():
            contenido = self._get(self.encargado, self._url('pdf')).content
        self.assertIn(self.companero.rut.encode(), contenido)
        self.assertIn(self.companero.correo.encode(), contenido)
        self.assertIn(b'Carla', contenido)

    def test_pdf_ya_no_muestra_columna_id_usuario(self):
        with _sin_compresion():
            contenido = self._get(self.encargado, self._url('pdf')).content
        self.assertNotIn(b'ID usuario', contenido)

    def test_trabajador_xlsx_sin_rut_ni_correo_ajenos(self):
        resp = self._get(self.trabajador, self._url('xlsx'))
        self.assertEqual(resp.status_code, 200)
        textos = _textos_xlsx(resp)
        self.assertIn('Carla Muñoz', textos)
        for u in (self.companero, self.nocturno):
            self.assertNotIn(u.rut, textos)
            self.assertNotIn(u.correo, textos)
        encabezado = _encabezado_xlsx(resp)
        self.assertNotIn('RUT', encabezado)
        self.assertNotIn('Correo', encabezado)
        for columna in ('Código', 'Nombre', 'Función', 'Máquina'):
            self.assertIn(columna, encabezado)

    def test_trabajador_pdf_sin_rut_ni_correo_ajenos(self):
        with _sin_compresion():
            resp = self._get(self.trabajador, self._url('pdf'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'Carla', resp.content)
        for u in (self.companero, self.nocturno):
            self.assertNotIn(u.rut.encode(), resp.content)
            self.assertNotIn(u.correo.encode(), resp.content)

    def test_administrador_recibe_200_no_403(self):
        for formato, content_type in (('pdf', CONTENT_TYPE_PDF), ('xlsx', CONTENT_TYPE_XLSX)):
            with self.subTest(formato=formato):
                resp = self._get(self.admin, self._url(formato))
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp['Content-Type'], content_type)

    def test_administrador_recibe_rut_y_correo(self):
        textos = _textos_xlsx(self._get(self.admin, self._url('xlsx')))
        self.assertIn(self.companero.rut, textos)
        self.assertIn(self.companero.correo, textos)

    def test_filtro_por_bloque_igual_en_xlsx(self):
        textos = _textos_xlsx(self._get(self.encargado, self._url('xlsx'), bloque='primer_turno'))
        self.assertIn('Carla Muñoz', textos)
        self.assertNotIn('Pedro Nocturno', textos)

    def test_malla_borrador_no_se_exporta(self):
        borrador = Malla.objects.create(fecha=date(2026, 11, 21))
        for formato in ('pdf', 'xlsx'):
            with self.subTest(formato=formato):
                resp = self._get(self.encargado, self._url(formato, borrador.pk))
                self.assertEqual(resp.status_code, 400)

    def test_listado_de_mallas_publicadas_para_admin_sin_planificar(self):
        Malla.objects.create(fecha=date(2026, 11, 21))  # borrador: no se lista
        resp = self._get(self.admin, '/api/reportes/mallas/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([m['id_malla'] for m in resp.data], [self.malla.pk])
        # El administrador sigue sin poder planificar.
        self.assertEqual(self._get(self.admin, '/api/mallas/').status_code, 403)


class VistaPreviaMallaTests(_BaseReportes):
    """RF-19: vista previa en pantalla con los mismos datos que el PDF y el Excel."""

    RESUMEN_COMPLETO = 'Puestos: 3 · Cupos: 4 · Asignados: 3 · Sin cubrir: 1'

    def setUp(self):
        super().setUp()
        self.malla = Malla.objects.create(fecha=FECHA, estado=Malla.Estados.PUBLICADA)
        area = Area.objects.create(nombre_area='Muelle vista')
        bloques = {b.orden_secuencia: b for b in BloqueTurno.objects.all()}
        operador = Puesto.objects.create(nombre_puesto='Operador vista')
        # 1° turno: 3 asignados en 2 cupos (el exceso no tapa el puesto sin cubrir).
        turno = turno_de(self.malla, bloques[1], operador, area=area, cupos=2)
        self.alvarez = self._usuario(Roles.TRABAJADOR, 'alvarez', 'Zoe', 'Álvarez')
        for usuario in (self.trabajador, self.alvarez, self.companero):
            Asignacion.objects.create(
                id_turno=turno, id_usuario=usuario, estado=Asignacion.Estados.CONFIRMADO)
        # 2° turno: puesto sin nadie.
        turno_de(self.malla, bloques[2], Puesto.objects.create(nombre_puesto='Portalonero vista'))
        # 3° turno: un cupo cubierto.
        self.nocturno = self._usuario(Roles.TRABAJADOR, 'nocturno', 'Pedro', 'Nocturno')
        Asignacion.objects.create(
            id_turno=turno_de(self.malla, bloques[3], operador, area=area),
            id_usuario=self.nocturno, estado=Asignacion.Estados.CONFIRMADO)

    def _url(self, formato, pk=None):
        return f'/api/reportes/malla/{pk or self.malla.pk}/{formato}/'

    @staticmethod
    def _filas_desde_json(data):
        """Las filas que debería tener el Excel, armadas solo con la vista previa."""
        filas = []
        for b in data['bloques']:
            for f in b['faenas']:
                for p in f['puestos']:
                    prefijo = [b['etiqueta'], b['horario'], f['nombre'], f['area'], f"{p['asignados']}/{p['cupos']}"]
                    trabajadores = p['trabajadores'] or [{'Nombre': SIN_ASIGNAR, 'Función': p['puesto']}]
                    for t in trabajadores:
                        filas.append(prefijo + [t.get(c, '') for c in data['columnas']])
        return [['' if v is None else str(v) for v in fila] for fila in filas]

    @staticmethod
    def _filas_xlsx(resp):
        hoja = load_workbook(BytesIO(resp.content)).active
        return [
            ['' if v is None else str(v) for v in fila]
            for fila in hoja.iter_rows(min_row=5, values_only=True)
        ]

    @staticmethod
    def _nombres_json(data):
        return [
            t['Nombre'] for b in data['bloques'] for f in b['faenas']
            for p in f['puestos'] for t in p['trabajadores']
        ]

    # ---------------------------------------------------------------- misma fuente

    def test_json_coincide_con_las_filas_del_excel(self):
        for bloque in (None, 'primer_turno', 'segundo_turno'):
            with self.subTest(bloque=bloque):
                params = {'bloque': bloque} if bloque else {}
                data = self._get(self.encargado, self._url('datos'), **params).data
                resp = self._get(self.encargado, self._url('xlsx'), **params)
                self.assertEqual(
                    _encabezado_xlsx(resp), ['Bloque', 'Horario', 'Faena', 'Área', 'Cupos', *data['columnas']])
                self.assertEqual(self._filas_desde_json(data), self._filas_xlsx(resp))

    def test_json_y_pdf_muestran_los_mismos_puestos_y_trabajadores(self):
        for bloque, ausentes in ((None, []), ('primer_turno', [b'Pedro', b'Portalonero vista'])):
            with self.subTest(bloque=bloque):
                params = {'bloque': bloque} if bloque else {}
                data = self._get(self.encargado, self._url('datos'), **params).data
                with _sin_compresion():
                    pdf = self._get(self.encargado, self._url('pdf'), **params).content
                for b in data['bloques']:
                    for f in b['faenas']:
                        for p in f['puestos']:
                            self.assertIn(p['puesto'].encode(), pdf)
                            for t in p['trabajadores']:
                                self.assertIn(t['Nombre'].split()[0].encode(), pdf)
                                self.assertIn(t['RUT'].encode(), pdf)
                for texto in ausentes:
                    self.assertNotIn(texto, pdf)

    def test_json_agrupa_bloque_faena_y_puesto(self):
        data = self._get(self.encargado, self._url('datos')).data
        self.assertEqual(data['malla'], {
            'id_malla': self.malla.pk, 'fecha': FECHA.isoformat(),
            'estado': Malla.Estados.PUBLICADA, 'estado_texto': self.malla.get_estado_display(),
        })
        self.assertEqual(
            [b['nombre_bloque'] for b in data['bloques']], ['primer_turno', 'segundo_turno', 'tercer_turno'])
        primero = data['bloques'][0]
        self.assertEqual([(f['nombre'], f['area']) for f in primero['faenas']], [('Muelle vista', 'Muelle vista')])
        puesto = primero['faenas'][0]['puestos'][0]
        self.assertEqual((puesto['puesto'], puesto['cupos'], puesto['asignados']), ('Operador vista', 2, 3))
        vacio = data['bloques'][1]['faenas'][0]
        self.assertIsNone(vacio['area'])
        self.assertEqual(vacio['puestos'][0]['trabajadores'], [])

    # ---------------------------------------------------------------- resumen

    def test_resumen_de_cupos_en_json_pdf_y_excel(self):
        data = self._get(self.encargado, self._url('datos')).data
        self.assertEqual(data['resumen'], {'puestos': 3, 'cupos': 4, 'asignados': 3, 'sin_cubrir': 1})
        hoja = load_workbook(BytesIO(self._get(self.encargado, self._url('xlsx')).content)).active
        self.assertEqual(hoja['A3'].value, self.RESUMEN_COMPLETO)
        with _sin_compresion():
            pdf = self._get(self.encargado, self._url('pdf')).content
        for texto in (b'Puestos: 3', b'Cupos: 4', b'Asignados: 3', b'Sin cubrir: 1'):
            self.assertIn(texto, pdf)

    def test_resumen_respeta_el_filtro_por_bloque(self):
        data = self._get(self.encargado, self._url('datos'), bloque='primer_turno').data
        self.assertEqual(data['bloque'], 'primer_turno')
        self.assertEqual(data['resumen'], {'puestos': 1, 'cupos': 2, 'asignados': 2, 'sin_cubrir': 0})
        hoja = load_workbook(
            BytesIO(self._get(self.encargado, self._url('xlsx'), bloque='primer_turno').content)).active
        self.assertEqual(hoja['A3'].value, 'Puestos: 1 · Cupos: 2 · Asignados: 2 · Sin cubrir: 0')

    # ---------------------------------------------------------------- orden

    def test_trabajadores_ordenados_por_apellido_sin_importar_tildes(self):
        esperado = ['Zoe Álvarez', 'Carla Muñoz', 'Juan Pérez']
        data = self._get(self.encargado, self._url('datos'), bloque='primer_turno').data
        self.assertEqual(self._nombres_json(data), esperado)
        filas = self._filas_xlsx(self._get(self.encargado, self._url('xlsx'), bloque='primer_turno'))
        indice = _encabezado_xlsx(self._get(self.encargado, self._url('xlsx'))).index('Nombre')
        self.assertEqual([f[indice] for f in filas], esperado)
        with _sin_compresion():
            pdf = self._get(self.encargado, self._url('pdf'), bloque='primer_turno').content
        posiciones = [pdf.find(t) for t in (b'Zoe', b'Carla', b'Juan')]
        self.assertNotIn(-1, posiciones)
        self.assertEqual(posiciones, sorted(posiciones))

    # ---------------------------------------------------------------- permisos y datos personales

    def test_encargado_y_admin_ven_rut_y_correo(self):
        for usuario in (self.encargado, self.admin):
            with self.subTest(usuario=usuario.correo):
                resp = self._get(usuario, self._url('datos'))
                self.assertEqual(resp.status_code, 200)
                self.assertIn('RUT', resp.data['columnas'])
                self.assertIn('Correo', resp.data['columnas'])
                contenido = json.dumps(resp.data, ensure_ascii=False)
                self.assertIn(self.companero.rut, contenido)
                self.assertIn(self.companero.correo, contenido)

    def test_trabajador_ve_la_malla_sin_rut_ni_correo_en_ningun_formato(self):
        resp = self._get(self.trabajador, self._url('datos'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn('RUT', resp.data['columnas'])
        self.assertNotIn('Correo', resp.data['columnas'])
        contenido = json.dumps(resp.data, ensure_ascii=False)
        self.assertIn('Carla Muñoz', contenido)
        textos = ' '.join(_textos_xlsx(self._get(self.trabajador, self._url('xlsx'))))
        with _sin_compresion():
            pdf = self._get(self.trabajador, self._url('pdf')).content
        for u in (self.companero, self.alvarez, self.nocturno, self.trabajador):
            for dato in (u.rut, u.correo):
                self.assertNotIn(dato, contenido)
                self.assertNotIn(dato, textos)
                self.assertNotIn(dato.encode(), pdf)

    def test_sin_sesion_responde_401(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self._url('datos')).status_code, 401)

    # ---------------------------------------------------------------- errores

    def test_malla_inexistente_responde_404(self):
        self.assertEqual(self._get(self.encargado, self._url('datos', 999999)).status_code, 404)

    def test_malla_borrador_responde_400(self):
        borrador = Malla.objects.create(fecha=date(2026, 11, 21))
        self.assertEqual(self._get(self.encargado, self._url('datos', borrador.pk)).status_code, 400)

    def test_bloque_invalido_responde_400_en_los_tres_formatos(self):
        for formato in ('datos', 'pdf', 'xlsx'):
            with self.subTest(formato=formato):
                resp = self._get(self.encargado, self._url(formato), bloque='cuarto_turno')
                self.assertEqual(resp.status_code, 400)
                self.assertIn('bloque', resp.data['detail'])

    def test_bloque_vacio_equivale_a_todos(self):
        data = self._get(self.encargado, self._url('datos'), bloque='').data
        self.assertIsNone(data['bloque'])
        self.assertEqual(len(data['bloques']), 3)


class ReporteInasistenciasTests(_BaseReportes):
    """RF-20 (rango de fechas) y RF-21 (reporte descargable)."""

    URL_PDF = '/api/reportes/inasistencias/pdf/'
    URL_XLSX = '/api/reportes/inasistencias/xlsx/'
    RANGO = {'desde': '2026-11-10', 'hasta': '2026-11-20'}

    def setUp(self):
        super().setUp()
        self._aviso(self.companero, 'Dentro del rango', date(2026, 11, 12), date(2026, 11, 14))
        self._aviso(self.trabajador, 'Cruza el inicio', date(2026, 11, 5), date(2026, 11, 11))
        self._aviso(self.trabajador, 'Un solo dia', date(2026, 11, 20),
                    estado=NotificacionInasistencia.PENDIENTE)
        self._aviso(self.companero, 'Antes del rango', date(2026, 11, 1), date(2026, 11, 9))
        self._aviso(self.companero, 'Despues del rango', date(2026, 11, 21), date(2026, 11, 25))
        self._aviso(self.companero, 'Dia suelto previo', date(2026, 11, 9))

    def _aviso(self, usuario, motivo, inicio, fin=None, estado=NotificacionInasistencia.APROBADO):
        return NotificacionInasistencia.objects.create(
            id_usuario=usuario, motivo=motivo, fecha_inicio=inicio, fecha_fin=fin, estado=estado)

    def test_xlsx_muestra_los_turnos_del_aviso(self):
        aviso = self._aviso(self.trabajador, 'Por turnos', date(2026, 11, 15))
        aviso.bloques.set(BloqueTurno.objects.filter(orden_secuencia__in=[3, 1]))
        resp = self._get(self.encargado, self.URL_XLSX, **self.RANGO)
        encabezado = _encabezado_xlsx(resp)
        self.assertIn('Turnos', encabezado)
        self.assertNotIn('Turno', encabezado)
        hoja = load_workbook(BytesIO(resp.content)).active
        filas = {
            fila[encabezado.index('Motivo')]: fila[encabezado.index('Turnos')]
            for fila in hoja.iter_rows(min_row=5, values_only=True) if fila[0]
        }
        self.assertEqual(filas['Por turnos'], '1°, 3°')
        self.assertEqual(filas['Dentro del rango'], 'Todo el día')

    def test_pdf_muestra_los_turnos_del_aviso(self):
        aviso = self._aviso(self.trabajador, 'Por turnos', date(2026, 11, 15))
        aviso.bloques.set(BloqueTurno.objects.filter(orden_secuencia=2))
        with _sin_compresion():
            resp = self._get(self.encargado, self.URL_PDF, **self.RANGO)
        self.assertEqual(resp.status_code, 200)
        # Helvetica/WinAnsi: í = í y ° = ° en el contenido del PDF.
        self.assertIn(b'(Turnos)', resp.content)
        self.assertIn(rb'(Todo el d\355a)', resp.content)
        self.assertIn(rb'(2\260)', resp.content)

    def test_pdf_responde_200_con_content_type_pdf(self):
        resp = self._get(self.encargado, self.URL_PDF, **self.RANGO)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], CONTENT_TYPE_PDF)
        self.assertTrue(resp.content.startswith(b'%PDF'))

    def test_xlsx_responde_200_con_content_type_xlsx(self):
        resp = self._get(self.encargado, self.URL_XLSX, **self.RANGO)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], CONTENT_TYPE_XLSX)

    def test_xlsx_incluye_nombre_rut_y_correo(self):
        textos = _textos_xlsx(self._get(self.encargado, self.URL_XLSX, **self.RANGO))
        self.assertIn('Carla Muñoz', textos)
        self.assertIn(self.companero.rut, textos)
        self.assertIn(self.companero.correo, textos)
        self.assertNotIn('ID usuario', textos)

    def test_filtro_de_fechas_excluye_fuera_del_rango_xlsx(self):
        textos = _textos_xlsx(self._get(self.encargado, self.URL_XLSX, **self.RANGO))
        for motivo in ('Dentro del rango', 'Cruza el inicio', 'Un solo dia'):
            self.assertIn(motivo, textos)
        for motivo in ('Antes del rango', 'Despues del rango', 'Dia suelto previo'):
            self.assertNotIn(motivo, textos)

    def test_filtro_de_fechas_excluye_fuera_del_rango_pdf(self):
        with _sin_compresion():
            contenido = self._get(self.encargado, self.URL_PDF, **self.RANGO).content
        self.assertIn(b'Dentro del rango', contenido)
        self.assertIn(self.companero.rut.encode(), contenido)
        for motivo in (b'Antes del rango', b'Despues del rango', b'Dia suelto previo'):
            self.assertNotIn(motivo, contenido)

    def test_filtro_por_estado_igual_en_xlsx(self):
        textos = _textos_xlsx(self._get(
            self.encargado, self.URL_XLSX, estado=NotificacionInasistencia.PENDIENTE, **self.RANGO))
        self.assertIn('Un solo dia', textos)
        self.assertNotIn('Dentro del rango', textos)

    def test_rango_invalido_400_en_ambos_formatos(self):
        for url in (self.URL_PDF, self.URL_XLSX):
            with self.subTest(url=url):
                self.assertEqual(self._get(self.encargado, url, desde='2026-11-20', hasta='2026-11-10').status_code, 400)
                self.assertEqual(self._get(self.encargado, url, desde='x').status_code, 400)

    def test_administrador_recibe_200_no_403(self):
        for url, content_type in ((self.URL_PDF, CONTENT_TYPE_PDF), (self.URL_XLSX, CONTENT_TYPE_XLSX)):
            with self.subTest(url=url):
                resp = self._get(self.admin, url, **self.RANGO)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp['Content-Type'], content_type)

    def test_trabajador_no_descarga_inasistencias_ajenas(self):
        for url in (self.URL_PDF, self.URL_XLSX):
            with self.subTest(url=url):
                self.assertEqual(self._get(self.trabajador, url, **self.RANGO).status_code, 403)


class VistaPreviaInasistenciasTests(_BaseReportes):
    """
    RF-20/RF-21: vista previa en pantalla (JSON) con los mismos datos que el PDF
    y el Excel, validación del rango, permisos, datos personales y período.
    """

    URL_JSON = '/api/reportes/inasistencias/datos/'
    URL_PDF = ReporteInasistenciasTests.URL_PDF
    URL_XLSX = ReporteInasistenciasTests.URL_XLSX
    URLS = (URL_JSON, URL_PDF, URL_XLSX)
    RANGO = ReporteInasistenciasTests.RANGO
    _aviso = ReporteInasistenciasTests._aviso

    def setUp(self):
        super().setUp()
        # Dentro del rango: 2 aprobados, 1 pendiente y 1 rechazado.
        self._aviso(self.companero, 'Dentro del rango', date(2026, 11, 12), date(2026, 11, 14))
        self._aviso(self.trabajador, 'Cruza el inicio', date(2026, 11, 5), date(2026, 11, 11))
        self._aviso(self.trabajador, 'Un solo dia', date(2026, 11, 20),
                    estado=NotificacionInasistencia.PENDIENTE)
        self._aviso(self.companero, 'Rechazado en rango', date(2026, 11, 16),
                    estado=NotificacionInasistencia.RECHAZADO)
        # Fuera del rango.
        self._aviso(self.companero, 'Antes del rango', date(2026, 11, 1), date(2026, 11, 9))
        self._aviso(self.companero, 'Despues del rango', date(2026, 11, 21), date(2026, 11, 25))
        self._aviso(self.companero, 'Dia suelto previo', date(2026, 11, 9))

    def _motivos_xlsx(self, resp):
        encabezado = _encabezado_xlsx(resp)
        hoja = load_workbook(BytesIO(resp.content)).active
        return [
            fila[encabezado.index('Motivo')]
            for fila in hoja.iter_rows(min_row=5, values_only=True) if fila[0]
        ]

    # --- Mismos datos en la vista y en los archivos ---

    def test_json_trae_los_mismos_registros_que_pdf_y_excel(self):
        todos = ('Dentro del rango', 'Cruza el inicio', 'Un solo dia', 'Rechazado en rango',
                 'Antes del rango', 'Despues del rango', 'Dia suelto previo')
        for filtro in ({}, {'estado': NotificacionInasistencia.APROBADO},
                       {'estado': NotificacionInasistencia.RECHAZADO}):
            with self.subTest(filtro=filtro):
                params = {**self.RANGO, **filtro}
                vista = self._get(self.encargado, self.URL_JSON, **params)
                self.assertEqual(vista.status_code, 200, vista.data)
                motivos_json = [f['Motivo'] for f in vista.data['filas']]
                self.assertTrue(motivos_json)

                motivos_xlsx = self._motivos_xlsx(self._get(self.encargado, self.URL_XLSX, **params))
                self.assertEqual(motivos_json, motivos_xlsx)

                with _sin_compresion():
                    pdf = self._get(self.encargado, self.URL_PDF, **params).content
                for motivo in todos:
                    self.assertEqual(motivo.encode() in pdf, motivo in motivos_json, motivo)

    def test_json_mismas_columnas_y_valores_que_excel(self):
        vista = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        resp_xlsx = self._get(self.encargado, self.URL_XLSX, **self.RANGO)
        self.assertEqual(vista['columnas'], _encabezado_xlsx(resp_xlsx))
        hoja = load_workbook(BytesIO(resp_xlsx.content)).active
        filas_xlsx = [f for f in hoja.iter_rows(min_row=5, values_only=True) if f[0]]
        self.assertEqual(len(vista['filas']), len(filas_xlsx))

        def comparable(columna, valor):
            # Excel guarda fechas como datetime (con ms); el JSON, en ISO.
            if columna == 'Fecha registro':
                texto = valor.isoformat() if hasattr(valor, 'isoformat') else valor
                return texto[:16]  # hasta el minuto
            if columna in ('Desde', 'Hasta'):
                texto = valor.isoformat() if hasattr(valor, 'isoformat') else valor
                return texto[:10]
            return valor

        for fila_json, fila_xlsx in zip(vista['filas'], filas_xlsx):
            for i, columna in enumerate(vista['columnas']):
                self.assertEqual(
                    comparable(columna, fila_json[columna]), comparable(columna, fila_xlsx[i]), columna)

    def test_json_formato_periodo_e_ids(self):
        datos = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        self.assertEqual(datos['periodo'], {
            'desde': '2026-11-10', 'hasta': '2026-11-20', 'texto': '10-11-2026 al 20-11-2026'})
        self.assertIsNone(datos['estado'])
        self.assertIn('RUT', datos['columnas'])
        self.assertTrue(all('id_notificacion' in f for f in datos['filas']))
        primera = datos['filas'][0]
        self.assertEqual(primera['Motivo'], 'Cruza el inicio')
        self.assertEqual(primera['Desde'], '2026-11-05')

    def test_resumen_cuenta_las_filas_filtradas(self):
        datos = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        self.assertEqual(datos['resumen'], {'total': 4, 'aprobados': 2, 'pendientes': 1, 'rechazados': 1})
        self.assertEqual(datos['resumen']['total'], len(datos['filas']))

        pendientes = self._get(
            self.encargado, self.URL_JSON, estado=NotificacionInasistencia.PENDIENTE, **self.RANGO).data
        self.assertEqual(pendientes['resumen'], {'total': 1, 'aprobados': 0, 'pendientes': 1, 'rechazados': 0})

    def test_rango_sin_avisos(self):
        datos = self._get(self.encargado, self.URL_JSON, desde='2025-01-01', hasta='2025-01-31').data
        self.assertEqual(datos['filas'], [])
        self.assertEqual(datos['resumen']['total'], 0)

    # --- Validación ---

    def test_validacion_da_400_en_los_tres_endpoints(self):
        casos = {
            'falta desde': {'hasta': '2026-11-20'},
            'falta hasta': {'desde': '2026-11-10'},
            'desde vacío': {'desde': '', 'hasta': '2026-11-20'},
            'formato inválido': {'desde': '10-11-2026', 'hasta': '2026-11-20'},
            'fecha imposible': {'desde': '2026-02-30', 'hasta': '2026-03-05'},
            'desde > hasta': {'desde': '2026-11-21', 'hasta': '2026-11-20'},
            'estado inválido': {**self.RANGO, 'estado': 'aprobada'},
        }
        for url in self.URLS:
            for nombre, params in casos.items():
                with self.subTest(url=url, caso=nombre):
                    resp = self._get(self.encargado, url, **params)
                    self.assertEqual(resp.status_code, 400)
                    self.assertIn('detail', resp.json())

    def test_desde_igual_a_hasta_es_valido(self):
        datos = self._get(self.encargado, self.URL_JSON, desde='2026-11-20', hasta='2026-11-20').data
        self.assertEqual([f['Motivo'] for f in datos['filas']], ['Un solo dia'])

    # --- Permisos y datos personales ---

    def test_permisos_de_la_vista_previa(self):
        self.assertEqual(self._get(self.trabajador, self.URL_JSON, **self.RANGO).status_code, 403)
        self.assertEqual(self._get(self.admin, self.URL_JSON, **self.RANGO).status_code, 200)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.URL_JSON, self.RANGO).status_code, 401)

    def test_sin_ver_datos_personales_no_hay_rut_ni_correo(self):
        from usuarios.permissions import PERMISOS_POR_ROL, Permisos
        sin_datos = PERMISOS_POR_ROL[Roles.PLANIFICADOR] - {Permisos.VER_DATOS_PERSONALES}
        with mock.patch.dict(PERMISOS_POR_ROL, {Roles.PLANIFICADOR: sin_datos}):
            datos = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
            textos_xlsx = _textos_xlsx(self._get(self.encargado, self.URL_XLSX, **self.RANGO))
            with _sin_compresion():
                pdf = self._get(self.encargado, self.URL_PDF, **self.RANGO).content

        self.assertNotIn('RUT', datos['columnas'])
        self.assertNotIn('Correo', datos['columnas'])
        valores = [str(v) for f in datos['filas'] for v in f.values()]
        for dato in (self.companero.rut, self.companero.correo, self.trabajador.rut):
            self.assertNotIn(dato, valores)
            self.assertNotIn(dato, textos_xlsx)
            self.assertNotIn(dato.encode(), pdf)
        self.assertNotIn('RUT', textos_xlsx)
        # Sigue mostrando el resto de los datos.
        self.assertIn('Carla Muñoz', textos_xlsx)
        self.assertIn(b'Dentro del rango', pdf)

    def test_con_ver_datos_personales_hay_rut_y_correo(self):
        datos = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        valores = [f.get('RUT') for f in datos['filas']] + [f.get('Correo') for f in datos['filas']]
        self.assertIn(self.companero.rut, valores)
        self.assertIn(self.companero.correo, valores)

    # --- Período en los archivos ---

    def test_pdf_incluye_periodo_y_resumen(self):
        with _sin_compresion():
            pdf = self._get(self.encargado, self.URL_PDF, **self.RANGO).content
        # Helvetica/WinAnsi: í = \355.
        self.assertIn(rb'Per\355odo: 10-11-2026 al 20-11-2026', pdf)
        self.assertIn(b'Total de avisos: 4', pdf)
        self.assertIn(b'Aprobados: 2', pdf)

    def test_pdf_incluye_estado_filtrado(self):
        with _sin_compresion():
            pdf = self._get(self.encargado, self.URL_PDF,
                            estado=NotificacionInasistencia.PENDIENTE, **self.RANGO).content
        self.assertIn(b'Estado: Pendiente', pdf)

    def test_excel_incluye_periodo_y_resumen_en_las_primeras_filas(self):
        hoja = load_workbook(BytesIO(self._get(self.encargado, self.URL_XLSX, **self.RANGO).content)).active
        self.assertEqual(hoja['A1'].value, 'Reporte de inasistencias')
        self.assertEqual(hoja['A2'].value, 'Período: 10-11-2026 al 20-11-2026')
        self.assertEqual(
            hoja['A3'].value,
            'Total de avisos: 4 · Aprobados: 2 · Pendientes: 1 · Rechazados: 1')
        self.assertEqual(_encabezado_xlsx(self._get(self.encargado, self.URL_XLSX, **self.RANGO))[0],
                         'Fecha registro')

    def test_excel_incluye_estado_filtrado(self):
        resp = self._get(self.encargado, self.URL_XLSX, estado=NotificacionInasistencia.RECHAZADO, **self.RANGO)
        hoja = load_workbook(BytesIO(resp.content)).active
        self.assertEqual(hoja['A2'].value, 'Período: 10-11-2026 al 20-11-2026 · Estado: Rechazado')
        self.assertTrue(hoja['A3'].value.startswith('Total de avisos: 1'))


class BandejaReporteInasistenciasTests(_BaseReportes):
    """
    La bandeja del encargado usa la misma vista previa del reporte: cada fila trae
    el bloque `aviso` (estado, adjunto, teléfono) y la respuesta avisa de los
    pendientes que quedan fuera del período.
    """

    URL_JSON = '/api/reportes/inasistencias/datos/'
    RANGO = {'desde': '2026-11-10', 'hasta': '2026-11-20'}
    _aviso = ReporteInasistenciasTests._aviso

    def setUp(self):
        super().setUp()
        self.companero.telefono = '912345678'
        self.companero.save()
        self.dentro = self._aviso(self.companero, 'Dentro', date(2026, 11, 12), date(2026, 11, 14),
                                  estado=NotificacionInasistencia.PENDIENTE)
        self.aprobado = self._aviso(self.trabajador, 'Aprobado dentro', date(2026, 11, 15))
        # Pendientes fuera del período (uno antes, uno después) y uno aprobado fuera.
        self._aviso(self.companero, 'Pendiente antes', date(2026, 10, 28), date(2026, 11, 2),
                    estado=NotificacionInasistencia.PENDIENTE)
        self._aviso(self.trabajador, 'Pendiente despues', date(2026, 11, 25), date(2026, 11, 27),
                    estado=NotificacionInasistencia.PENDIENTE)
        self._aviso(self.trabajador, 'Aprobado fuera', date(2026, 12, 3))

    def _fila(self, datos, motivo):
        return next(f for f in datos['filas'] if f['Motivo'] == motivo)

    def test_filas_traen_el_bloque_aviso(self):
        datos = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        fila = self._fila(datos, 'Dentro')
        self.assertEqual(fila['id_notificacion'], self.dentro.pk)
        self.assertEqual(fila['aviso'], {'estado': 'pendiente', 'url_adjunto': None, 'telefono': '912345678'})
        self.assertEqual(self._fila(datos, 'Aprobado dentro')['aviso']['estado'], 'aprobado')

    def test_url_adjunto_absoluta_como_en_la_bandeja(self):
        import shutil
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        with override_settings(MEDIA_ROOT=carpeta):
            self.dentro.url_adjunto = SimpleUploadedFile(
                'respaldo.pdf', b'%PDF-1.4', content_type='application/pdf')
            self.dentro.save()
            url_json = self._fila(self._get(self.encargado, self.URL_JSON, **self.RANGO).data,
                                  'Dentro')['aviso']['url_adjunto']
            url_bandeja = next(
                a['url_adjunto'] for a in self._get(self.encargado, '/api/inasistencias/').data
                if a['id_notificacion'] == self.dentro.pk)
        self.assertTrue(url_json.startswith('http'))
        self.assertEqual(url_json, url_bandeja)

    def test_sin_ver_datos_personales_no_hay_telefono(self):
        from usuarios.permissions import PERMISOS_POR_ROL, Permisos
        sin_datos = PERMISOS_POR_ROL[Roles.PLANIFICADOR] - {Permisos.VER_DATOS_PERSONALES}
        with mock.patch.dict(PERMISOS_POR_ROL, {Roles.PLANIFICADOR: sin_datos}):
            datos = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        self.assertIsNone(self._fila(datos, 'Dentro')['aviso']['telefono'])
        self.assertNotIn('912345678', str(datos))

    def test_pendientes_fuera_del_periodo(self):
        datos = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        self.assertEqual(datos['pendientes_fuera_del_periodo'], {
            'cantidad': 2, 'desde_mas_antiguo': '2026-10-28', 'hasta_mas_reciente': '2026-11-27'})

    def test_ampliar_al_periodo_sugerido_los_incluye(self):
        fuera = self._get(self.encargado, self.URL_JSON, **self.RANGO).data['pendientes_fuera_del_periodo']
        datos = self._get(self.encargado, self.URL_JSON, estado='pendiente',
                          desde=fuera['desde_mas_antiguo'], hasta=fuera['hasta_mas_reciente']).data
        self.assertCountEqual([f['Motivo'] for f in datos['filas']],
                              ['Dentro', 'Pendiente antes', 'Pendiente despues'])
        self.assertEqual(datos['pendientes_fuera_del_periodo']['cantidad'], 0)
        self.assertIsNone(datos['pendientes_fuera_del_periodo']['desde_mas_antiguo'])

    def test_sin_pendientes_fuera(self):
        datos = self._get(self.encargado, self.URL_JSON, desde='2026-10-01', hasta='2026-11-30').data
        self.assertEqual(datos['pendientes_fuera_del_periodo']['cantidad'], 0)

    def test_tras_aprobar_el_resumen_refleja_el_cambio(self):
        antes = self._get(self.encargado, self.URL_JSON, **self.RANGO).data['resumen']
        self.assertEqual(antes, {'total': 2, 'aprobados': 1, 'pendientes': 1, 'rechazados': 0})

        resp = self.client.patch(f'/api/inasistencias/{self.dentro.pk}/estado/',
                                 {'estado': 'aprobado'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)

        despues = self._get(self.encargado, self.URL_JSON, **self.RANGO).data
        self.assertEqual(despues['resumen'], {'total': 2, 'aprobados': 2, 'pendientes': 0, 'rechazados': 0})
        self.assertEqual(self._fila(despues, 'Dentro')['aviso']['estado'], 'aprobado')
        self.assertEqual(self._fila(despues, 'Dentro')['Estado'], 'Aprobado')
        # Con el filtro "pendiente" (el de la bandeja) el aviso ya no aparece.
        pendientes = self._get(self.encargado, self.URL_JSON, estado='pendiente', **self.RANGO).data
        self.assertEqual(pendientes['filas'], [])

    def test_pdf_y_excel_no_incluyen_el_bloque_aviso(self):
        resp_xlsx = self._get(self.encargado, ReporteInasistenciasTests.URL_XLSX, **self.RANGO)
        self.assertNotIn('aviso', _encabezado_xlsx(resp_xlsx))
        self.assertNotIn('912345678', _textos_xlsx(resp_xlsx))
