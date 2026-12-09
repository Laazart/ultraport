"""RF-22: filtros del listado de usuarios por cargo (?puesto=<id>, uno o varios),
contrato (?contrato=<id>|ninguno) y rol (?rol=<id>)."""
from rest_framework.test import APITestCase

from .models import Puesto, Rol, Usuario, UsuarioPuesto
from .permissions import Roles
from .tests import PASSWORD, USUARIOS_URL, contrato_de_tipo, rut_valido

INVALIDOS = ('abc', '0', '-1', '1.5', '²', '99999', '9999999999999999999999')


def nuevo_usuario(cuerpo_rut, nombres, apellidos, rol=Roles.TRABAJADOR, puestos=(), contrato=None):
    usuario = Usuario.objects.create_user(
        f'u{cuerpo_rut}@test.cl', rut_valido(cuerpo_rut), nombres, apellidos, PASSWORD,
        id_rol=Rol.objects.get(pk=rol), id_contrato=contrato,
    )
    for puesto in puestos:
        UsuarioPuesto.objects.create(id_usuario=usuario, id_puesto=puesto)
    return usuario


class FiltroListadoBase(APITestCase):
    def setUp(self):
        self.capataz, _ = Puesto.objects.get_or_create(nombre_puesto='Capataz FP')
        self.operador, _ = Puesto.objects.get_or_create(nombre_puesto='Operador FP')
        self.sin_asignar, _ = Puesto.objects.get_or_create(nombre_puesto='Sin asignar FP')
        self.admin = nuevo_usuario(10000001, 'Ana', 'Admin', rol=Roles.ADMINISTRADOR)
        self.client.force_authenticate(self.admin)

    def _listar(self, **params):
        resp = self.client.get(USUARIOS_URL, params)
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp

    def _ids(self, resp):
        return [u['id_usuario'] for u in resp.data['results']]


class FiltroPuestoTests(FiltroListadoBase):
    def setUp(self):
        super().setUp()
        self.solo_capataz = nuevo_usuario(10000002, 'Bruno', 'Capataz', puestos=[self.capataz])
        self.solo_operador = nuevo_usuario(10000003, 'Carla', 'Operadora', puestos=[self.operador])
        self.ambos = nuevo_usuario(10000004, 'Diego', 'Doble', puestos=[self.capataz, self.operador])
        self.ninguno = nuevo_usuario(10000005, 'Elena', 'Libre')

    def test_filtra_solo_usuarios_con_ese_puesto(self):
        resp = self._listar(puesto=self.capataz.pk)
        self.assertCountEqual(self._ids(resp), [self.solo_capataz.pk, self.ambos.pk])
        self.assertEqual(resp.data['count'], 2)

    def test_usuario_con_dos_puestos_aparece_una_vez(self):
        for params in ({'puesto': self.capataz.pk}, {'puesto': self.operador.pk}, {}):
            with self.subTest(params=params):
                ids = self._ids(self._listar(**params))
                self.assertEqual(ids.count(self.ambos.pk), 1)
                self.assertEqual(len(ids), len(set(ids)))

    def test_puesto_sin_usuarios_devuelve_lista_vacia(self):
        resp = self._listar(puesto=self.sin_asignar.pk)
        self.assertEqual(resp.data['count'], 0)
        self.assertEqual(resp.data['results'], [])

    def test_combina_con_la_busqueda(self):
        resp = self._listar(puesto=self.capataz.pk, search='diego')
        self.assertEqual(self._ids(resp), [self.ambos.pk])
        resp = self._listar(puesto=self.capataz.pk, search='carla')
        self.assertEqual(self._ids(resp), [])

    def test_sin_filtro_o_vacio_devuelve_todos(self):
        todos = Usuario.objects.count()
        for params in ({}, {'puesto': ''}, {'puesto': '  '}):
            with self.subTest(params=params):
                self.assertEqual(self._listar(**params).data['count'], todos)

    def test_id_invalido_o_inexistente_da_400(self):
        for valor in INVALIDOS:
            with self.subTest(puesto=valor):
                resp = self.client.get(USUARIOS_URL, {'puesto': valor})
                self.assertEqual(resp.status_code, 400)
                self.assertIn('puesto', resp.data)

    def test_listado_incluye_los_puestos_de_cada_usuario(self):
        resp = self._listar(puesto=self.operador.pk)
        por_id = {u['id_usuario']: u for u in resp.data['results']}
        self.assertEqual(
            por_id[self.ambos.pk]['puestos'],
            [{'id_puesto': self.capataz.pk, 'nombre_puesto': 'Capataz FP'},
             {'id_puesto': self.operador.pk, 'nombre_puesto': 'Operador FP'}],
        )
        detalle = self.client.get(f'{USUARIOS_URL}{self.ninguno.pk}/')
        self.assertEqual(detalle.data['puestos'], [])


class FiltroPuestoPaginacionTests(FiltroListadoBase):
    def setUp(self):
        super().setUp()
        self.con_puesto = [
            nuevo_usuario(20000000 + n, f'Nombre{n:02d}', 'Con Puesto', puestos=[self.capataz, self.operador])
            for n in range(25)
        ]
        for n in range(5):
            nuevo_usuario(30000000 + n, f'Otro{n}', 'Sin Puesto')

    def test_paginacion_con_filtro(self):
        primera = self._listar(puesto=self.capataz.pk)
        self.assertEqual(primera.data['count'], 25)
        self.assertEqual(primera.data['total_paginas'], 2)
        self.assertEqual(len(primera.data['results']), 20)

        segunda = self._listar(puesto=self.capataz.pk, page=2)
        self.assertEqual(segunda.data['pagina'], 2)
        self.assertEqual(len(segunda.data['results']), 5)

        ids = self._ids(primera) + self._ids(segunda)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertCountEqual(ids, [u.pk for u in self.con_puesto])

    def test_pagina_fuera_de_rango_da_404(self):
        resp = self.client.get(USUARIOS_URL, {'puesto': self.capataz.pk, 'page': 3})
        self.assertEqual(resp.status_code, 404)


class FiltroRolTests(FiltroListadoBase):
    def setUp(self):
        super().setUp()
        self.trabajador = nuevo_usuario(10000002, 'Bruno', 'Trabajador', puestos=[self.capataz])
        self.otro_trabajador = nuevo_usuario(10000003, 'Carla', 'Trabajadora')
        self.encargado = nuevo_usuario(
            10000004, 'Diego', 'Encargado', rol=Roles.PLANIFICADOR, puestos=[self.capataz])

    def test_filtra_por_cada_rol(self):
        esperados = {
            Roles.TRABAJADOR: [self.trabajador.pk, self.otro_trabajador.pk],
            Roles.PLANIFICADOR: [self.encargado.pk],
            Roles.ADMINISTRADOR: [self.admin.pk],
        }
        for rol, ids in esperados.items():
            with self.subTest(rol=rol):
                self.assertCountEqual(self._ids(self._listar(rol=rol)), ids)

    def test_listado_incluye_nombre_del_rol(self):
        resp = self._listar(rol=Roles.PLANIFICADOR)
        self.assertEqual(resp.data['results'][0]['nombre_rol'], 'Encargado de Planificacion')

    def test_combina_rol_puesto_y_busqueda(self):
        resp = self._listar(rol=Roles.TRABAJADOR, puesto=self.capataz.pk)
        self.assertEqual(self._ids(resp), [self.trabajador.pk])
        resp = self._listar(rol=Roles.PLANIFICADOR, puesto=self.capataz.pk, search='diego')
        self.assertEqual(self._ids(resp), [self.encargado.pk])
        resp = self._listar(rol=Roles.TRABAJADOR, search='diego')
        self.assertEqual(self._ids(resp), [])

    def test_sin_filtro_o_vacio_devuelve_todos(self):
        todos = Usuario.objects.count()
        for params in ({}, {'rol': ''}):
            with self.subTest(params=params):
                self.assertEqual(self._listar(**params).data['count'], todos)

    def test_id_invalido_o_inexistente_da_400(self):
        for valor in INVALIDOS:
            with self.subTest(rol=valor):
                resp = self.client.get(USUARIOS_URL, {'rol': valor})
                self.assertEqual(resp.status_code, 400)
                self.assertIn('rol', resp.data)


class FiltroVariosPuestosTests(FiltroListadoBase):
    """?puesto=1&puesto=3: usuarios con AL MENOS UNO de los cargos (unión)."""

    def setUp(self):
        super().setUp()
        self.grua, _ = Puesto.objects.get_or_create(nombre_puesto='Grúa FP')
        self.solo_capataz = nuevo_usuario(10000002, 'Bruno', 'Capataz', puestos=[self.capataz])
        self.solo_operador = nuevo_usuario(10000003, 'Carla', 'Operadora', puestos=[self.operador])
        self.ambos = nuevo_usuario(10000004, 'Diego', 'Doble', puestos=[self.capataz, self.operador])
        self.solo_grua = nuevo_usuario(10000005, 'Elena', 'Grúa', puestos=[self.grua])
        self.ninguno = nuevo_usuario(10000006, 'Fabián', 'Libre')

    def _listar_puestos(self, *ids, **params):
        # Una lista en `data` se envía como ?puesto=1&puesto=3.
        return self.client.get(USUARIOS_URL, {'puesto': [str(i) for i in ids], **params})

    def test_union_de_cargos(self):
        resp = self._listar_puestos(self.capataz.pk, self.operador.pk)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertCountEqual(
            self._ids(resp), [self.solo_capataz.pk, self.solo_operador.pk, self.ambos.pk])
        self.assertEqual(resp.data['count'], 3)

    def test_union_sin_duplicados(self):
        resp = self._listar_puestos(self.capataz.pk, self.operador.pk, self.grua.pk)
        ids = self._ids(resp)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids.count(self.ambos.pk), 1)
        self.assertNotIn(self.ninguno.pk, ids)
        self.assertEqual(resp.data['count'], 4)

    def test_mismo_cargo_repetido_cuenta_una_vez(self):
        resp = self._listar_puestos(self.capataz.pk, self.capataz.pk)
        self.assertCountEqual(self._ids(resp), [self.solo_capataz.pk, self.ambos.pk])

    def test_un_valor_invalido_entre_varios_da_400(self):
        for malo in ('abc', '0', '99999', '²'):
            with self.subTest(valor=malo):
                resp = self._listar_puestos(self.capataz.pk, malo)
                self.assertEqual(resp.status_code, 400)
                self.assertIn('puesto', resp.data)

    def test_valores_vacios_se_ignoran(self):
        resp = self._listar_puestos(self.grua.pk, '')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self._ids(resp), [self.solo_grua.pk])


class FiltroVariosPuestosPaginacionTests(FiltroListadoBase):
    def test_paginacion_con_varios_cargos(self):
        con_capataz = [nuevo_usuario(20000000 + n, f'Cap{n:02d}', 'Uno', puestos=[self.capataz])
                       for n in range(12)]
        con_ambos = [nuevo_usuario(21000000 + n, f'Amb{n:02d}', 'Dos', puestos=[self.capataz, self.operador])
                     for n in range(8)]
        con_operador = [nuevo_usuario(22000000 + n, f'Ope{n:02d}', 'Tres', puestos=[self.operador])
                        for n in range(5)]
        for n in range(4):
            nuevo_usuario(23000000 + n, f'Sin{n}', 'Cuatro')

        filtro = {'puesto': [self.capataz.pk, self.operador.pk]}
        primera = self.client.get(USUARIOS_URL, filtro)
        segunda = self.client.get(USUARIOS_URL, {**filtro, 'page': 2})
        self.assertEqual(primera.data['count'], 25)
        self.assertEqual(primera.data['total_paginas'], 2)
        self.assertEqual(len(primera.data['results']), 20)
        self.assertEqual(len(segunda.data['results']), 5)
        ids = self._ids(primera) + self._ids(segunda)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertCountEqual(ids, [u.pk for u in con_capataz + con_ambos + con_operador])


class FiltroContratoTests(FiltroListadoBase):
    def setUp(self):
        super().setUp()
        self.bono = contrato_de_tipo('bono_turno')
        self.cppt = contrato_de_tipo('cppt')
        self.eventual = contrato_de_tipo('eventual')
        self.con_bono = nuevo_usuario(10000002, 'Bruno', 'Bono', contrato=self.bono)
        self.con_cppt = nuevo_usuario(10000003, 'Carla', 'Cppt', contrato=self.cppt, puestos=[self.capataz])
        self.otro_cppt = nuevo_usuario(10000004, 'Diego', 'Cppt', contrato=self.cppt)
        self.sin_contrato = nuevo_usuario(10000005, 'Elena', 'Libre', puestos=[self.capataz])

    def test_filtra_por_cada_contrato(self):
        esperados = {
            self.bono.pk: [self.con_bono.pk],
            self.cppt.pk: [self.con_cppt.pk, self.otro_cppt.pk],
            self.eventual.pk: [],
        }
        for id_contrato, ids in esperados.items():
            with self.subTest(contrato=id_contrato):
                self.assertCountEqual(self._ids(self._listar(contrato=id_contrato)), ids)

    def test_sin_contrato(self):
        for valor in ('ninguno', 'NINGUNO', ' ninguno '):
            with self.subTest(valor=valor):
                resp = self._listar(contrato=valor)
                # El admin del setUp tampoco tiene contrato.
                self.assertCountEqual(self._ids(resp), [self.admin.pk, self.sin_contrato.pk])
                self.assertTrue(all(u['id_contrato'] is None for u in resp.data['results']))

    def test_sin_filtro_o_vacio_devuelve_todos(self):
        todos = Usuario.objects.count()
        for params in ({}, {'contrato': ''}):
            with self.subTest(params=params):
                self.assertEqual(self._listar(**params).data['count'], todos)

    def test_id_invalido_o_inexistente_da_400(self):
        for valor in INVALIDOS + ('ninguna', 'null'):
            with self.subTest(contrato=valor):
                resp = self.client.get(USUARIOS_URL, {'contrato': valor})
                self.assertEqual(resp.status_code, 400)
                self.assertIn('contrato', resp.data)


class FiltrosCombinadosTests(FiltroListadoBase):
    """Cargos + contrato + búsqueda (+ rol) a la vez."""

    def setUp(self):
        super().setUp()
        cppt = contrato_de_tipo('cppt')
        self.cppt = cppt
        self.maria_capataz_cppt = nuevo_usuario(
            10000002, 'María José', 'Núñez', contrato=cppt, puestos=[self.capataz])
        self.maria_operador_cppt = nuevo_usuario(
            10000003, 'Maria', 'Soto', contrato=cppt, puestos=[self.operador])
        self.maria_capataz_sin = nuevo_usuario(10000004, 'María', 'Pérez', puestos=[self.capataz])
        self.pedro_capataz_cppt = nuevo_usuario(
            10000005, 'Pedro', 'Núñez', contrato=cppt, puestos=[self.capataz])
        self.maria_encargada = nuevo_usuario(
            10000006, 'María', 'Rojas', rol=Roles.PLANIFICADOR, contrato=cppt, puestos=[self.capataz])

    def _get(self, **params):
        resp = self.client.get(USUARIOS_URL, params)
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp

    def test_cargos_contrato_y_busqueda(self):
        resp = self._get(puesto=[self.capataz.pk, self.operador.pk], contrato=self.cppt.pk, search='maria')
        self.assertCountEqual(self._ids(resp), [
            self.maria_capataz_cppt.pk, self.maria_operador_cppt.pk, self.maria_encargada.pk])

    def test_un_cargo_sin_contrato_y_busqueda(self):
        resp = self._get(puesto=self.capataz.pk, contrato='ninguno', search='MARÍA')
        self.assertEqual(self._ids(resp), [self.maria_capataz_sin.pk])

    def test_todos_los_filtros_y_rol(self):
        resp = self._get(puesto=self.capataz.pk, contrato=self.cppt.pk, search='maria', rol=Roles.TRABAJADOR)
        self.assertEqual(self._ids(resp), [self.maria_capataz_cppt.pk])

    def test_busqueda_por_apellido_sin_tilde_con_filtros(self):
        resp = self._get(puesto=self.capataz.pk, contrato=self.cppt.pk, search='nunez')
        self.assertCountEqual(self._ids(resp), [self.maria_capataz_cppt.pk, self.pedro_capataz_cppt.pk])

    def test_un_filtro_invalido_da_400_aunque_los_demas_sean_validos(self):
        resp = self.client.get(USUARIOS_URL, {'puesto': self.capataz.pk, 'contrato': 'abc', 'search': 'maria'})
        self.assertEqual(resp.status_code, 400)
        self.assertIn('contrato', resp.data)
