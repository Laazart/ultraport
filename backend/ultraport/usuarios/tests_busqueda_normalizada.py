"""Búsqueda del listado sin importar tildes ni mayúsculas (campo nombre_busqueda)."""
from importlib import import_module

from django.apps import apps
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from .models import Rol, Usuario
from .permissions import Roles
from .tests import PASSWORD, USUARIOS_URL, rut_valido
from .texto import normalizar_texto

migracion_0012 = import_module('usuarios.migrations.0012_usuario_nombre_busqueda')


def nuevo_usuario(cuerpo_rut, nombres, apellidos, rol=Roles.TRABAJADOR):
    return Usuario.objects.create_user(
        f'u{cuerpo_rut}@test.cl', rut_valido(cuerpo_rut), nombres, apellidos, PASSWORD,
        id_rol=Rol.objects.get(pk=rol),
    )


class NormalizarTextoTests(SimpleTestCase):
    def test_quita_tildes_y_mayusculas(self):
        casos = {
            'María': 'maria',
            'MARÍA': 'maria',
            'Núñez': 'nunez',
            'ÑANDÚ': 'nandu',
            'José Ángel  Pérez ': 'jose angel perez',
            'Müller': 'muller',
            'Ignacio Ñuñoa': 'ignacio nunoa',
            '': '',
            None: '',
        }
        for entrada, esperado in casos.items():
            with self.subTest(entrada=entrada):
                self.assertEqual(normalizar_texto(entrada), esperado)

    def test_la_migracion_normaliza_igual(self):
        for texto in ('María José Núñez', 'ÑANDÚ  Pérez', 'Müller'):
            with self.subTest(texto=texto):
                self.assertEqual(migracion_0012._normalizar(texto), normalizar_texto(texto))


class BusquedaNormalizadaTests(APITestCase):
    def setUp(self):
        self.admin = nuevo_usuario(10000001, 'Ana', 'Admin', rol=Roles.ADMINISTRADOR)
        self.maria = nuevo_usuario(10000002, 'María', 'González')
        self.maria_sin_tilde = nuevo_usuario(10000003, 'Maria', 'Soto')
        self.nunez = nuevo_usuario(10000004, 'Pedro', 'Núñez Ibáñez')
        self.nunez_sin_tilde = nuevo_usuario(10000005, 'Luis', 'Nunez')
        self.otro = nuevo_usuario(10000006, 'Carlos', 'Rojas')
        self.con_k = Usuario.objects.create_user(
            'k@test.cl', '10000013-K', 'Karla', 'Kuster', PASSWORD, id_rol=Rol.objects.get(pk=Roles.TRABAJADOR))
        self.client.force_authenticate(self.admin)

    def _buscar(self, termino):
        resp = self.client.get(USUARIOS_URL, {'search': termino})
        self.assertEqual(resp.status_code, 200, resp.data)
        return [u['id_usuario'] for u in resp.data['results']]

    def test_sin_tilde_encuentra_con_tilde_y_al_reves(self):
        ambas = [self.maria.pk, self.maria_sin_tilde.pk]
        for termino in ('maria', 'MARIA', 'María', 'MARÍA', 'maría'):
            with self.subTest(termino=termino):
                self.assertCountEqual(self._buscar(termino), ambas)

    def test_enie_y_tildes_en_apellidos(self):
        ambos = [self.nunez.pk, self.nunez_sin_tilde.pk]
        for termino in ('nunez', 'NÚÑEZ', 'Núñez', 'nuñez'):
            with self.subTest(termino=termino):
                self.assertCountEqual(self._buscar(termino), ambos)
        self.assertEqual(self._buscar('ibanez'), [self.nunez.pk])

    def test_nombre_completo_y_espacios(self):
        self.assertEqual(self._buscar('maria gonzalez'), [self.maria.pk])
        self.assertEqual(self._buscar('  MARÍA   GONZÁLEZ  '), [self.maria.pk])
        self.assertEqual(self._buscar('pedro nunez ibanez'), [self.nunez.pk])

    def test_sin_coincidencias(self):
        self.assertEqual(self._buscar('xyz'), [])

    def test_busqueda_por_rut_sigue_igual(self):
        rut = self.maria.rut  # '10000002-X'
        cuerpo = rut.split('-')[0]
        con_puntos = f'{cuerpo[:2]}.{cuerpo[2:5]}.{cuerpo[5:]}'
        for termino in (rut, cuerpo, con_puntos, f'{con_puntos}-{rut[-1]}'):
            with self.subTest(termino=termino):
                self.assertIn(self.maria.pk, self._buscar(termino))
        for termino in ('10000013-k', '10.000.013-K', '013-k'):
            with self.subTest(termino=termino):
                self.assertIn(self.con_k.pk, self._buscar(termino))


class CampoNombreBusquedaTests(APITestCase):
    def setUp(self):
        self.admin = nuevo_usuario(10000001, 'Ana', 'Admin', rol=Roles.ADMINISTRADOR)
        self.usuario = nuevo_usuario(10000002, 'María', 'Núñez')
        self.client.force_authenticate(self.admin)

    def _campo(self):
        self.usuario.refresh_from_db()
        return self.usuario.nombre_busqueda

    def test_se_llena_al_crear(self):
        self.assertEqual(self._campo(), 'maria nunez')

    def test_se_actualiza_al_editar_el_nombre_por_la_api(self):
        resp = self.client.patch(
            f'{USUARIOS_URL}{self.usuario.pk}/', {'nombres': 'José Ángel'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self._campo(), 'jose angel nunez')
        self.assertEqual(self.client.get(USUARIOS_URL, {'search': 'jose angel'}).data['count'], 1)
        self.assertEqual(self.client.get(USUARIOS_URL, {'search': 'maria'}).data['count'], 0)

    def test_se_actualiza_con_update_fields(self):
        self.usuario.apellidos = 'Peña'
        self.usuario.save(update_fields=['apellidos'])
        self.assertEqual(self._campo(), 'maria pena')

    def test_update_fields_sin_nombre_no_lo_toca(self):
        self.usuario.estado = 'inactivo'
        self.usuario.save(update_fields=['estado'])
        self.assertEqual(self._campo(), 'maria nunez')

    def test_no_se_expone_en_la_api(self):
        resp = self.client.get(f'{USUARIOS_URL}{self.usuario.pk}/')
        self.assertNotIn('nombre_busqueda', resp.data)
        resp = self.client.patch(
            f'{USUARIOS_URL}{self.usuario.pk}/', {'nombre_busqueda': 'otro'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self._campo(), 'maria nunez')

    def test_la_migracion_rellena_usuarios_existentes(self):
        # Simula usuarios previos a la migración (campo vacío) y la vuelve a correr.
        Usuario.objects.update(nombre_busqueda='')
        migracion_0012.rellenar_nombre_busqueda(apps, None)
        self.assertEqual(self._campo(), 'maria nunez')
        self.assertFalse(Usuario.objects.filter(nombre_busqueda='').exists())
