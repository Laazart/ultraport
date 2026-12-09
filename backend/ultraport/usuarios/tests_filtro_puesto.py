"""RF-22: filtros del listado de usuarios por cargo (?puesto=<id>) y por rol (?rol=<id>)."""
from rest_framework.test import APITestCase

from .models import Puesto, Rol, Usuario, UsuarioPuesto
from .permissions import Roles
from .tests import PASSWORD, USUARIOS_URL, rut_valido

INVALIDOS = ('abc', '0', '-1', '1.5', '²', '99999', '9999999999999999999999')


def nuevo_usuario(cuerpo_rut, nombres, apellidos, rol=Roles.TRABAJADOR, puestos=()):
    usuario = Usuario.objects.create_user(
        f'u{cuerpo_rut}@test.cl', rut_valido(cuerpo_rut), nombres, apellidos, PASSWORD,
        id_rol=Rol.objects.get(pk=rol),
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
