"""RF-02 y RF-23: la contraseña no se muestra al ver/editar y solo cambia si se envía una nueva."""
from django.contrib.auth.hashers import check_password
from rest_framework.test import APITestCase

from .models import Usuario
from .permissions import Roles
from .tests import LOGIN_URL, PASSWORD, USUARIOS_URL, crear_usuario

NUEVA = 'Muelle-Norte-9x'


def _claves_y_valores(dato):
    """Recorre una respuesta JSON y entrega todas sus claves y valores de texto."""
    if isinstance(dato, dict):
        for clave, valor in dato.items():
            yield clave
            yield from _claves_y_valores(valor)
    elif isinstance(dato, list):
        for valor in dato:
            yield from _claves_y_valores(valor)
    elif isinstance(dato, str):
        yield dato


class EdicionPasswordTests(APITestCase):
    def setUp(self):
        self.admin = crear_usuario('admin@test.cl', '11111111-1', rol=Roles.ADMINISTRADOR)
        self.usuario = crear_usuario('trabajador@test.cl', '22222222-2')
        self.detalle_url = f'{USUARIOS_URL}{self.usuario.pk}/'
        self.client.force_authenticate(self.admin)

    def _password_actual_es(self, password):
        self.usuario.refresh_from_db()
        return check_password(password, self.usuario.password)

    def test_editar_sin_password_la_mantiene(self):
        resp = self.client.patch(self.detalle_url, {'nombres': 'Pedro'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(self._password_actual_es(PASSWORD))
        self.assertEqual(self.usuario.nombres, 'Pedro')

    def test_editar_con_password_en_blanco_la_mantiene(self):
        for vacia in ('', '   '):
            with self.subTest(password=repr(vacia)):
                resp = self.client.patch(
                    self.detalle_url, {'nombres': 'Pedro', 'password': vacia}, format='json')
                self.assertEqual(resp.status_code, 200, resp.data)
                self.assertTrue(self._password_actual_es(PASSWORD))

    def test_editar_con_password_nueva_la_cambia(self):
        resp = self.client.patch(self.detalle_url, {'password': NUEVA}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(self._password_actual_es(NUEVA))
        self.assertFalse(self._password_actual_es(PASSWORD))

    def test_editar_con_password_corta_se_rechaza(self):
        resp = self.client.patch(self.detalle_url, {'password': 'corta'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('password', resp.data)
        self.assertTrue(self._password_actual_es(PASSWORD))

    def test_crear_sin_password_es_obligatoria(self):
        datos = {
            'rut': '12.345.678-5', 'nombres': 'Ana', 'apellidos': 'Soto',
            'correo': 'ana@test.cl', 'id_rol': Roles.TRABAJADOR,
        }
        for extra in ({}, {'password': ''}):
            with self.subTest(extra=extra):
                resp = self.client.post(USUARIOS_URL, {**datos, **extra}, format='json')
                self.assertEqual(resp.status_code, 400)
                self.assertIn('password', resp.data)
        self.assertFalse(Usuario.objects.filter(correo='ana@test.cl').exists())

    def test_ninguna_respuesta_incluye_la_password(self):
        respuestas = {
            'detalle': self.client.get(self.detalle_url),
            'listado': self.client.get(USUARIOS_URL),
            'editar': self.client.patch(self.detalle_url, {'password': NUEVA}, format='json'),
            'crear': self.client.post(USUARIOS_URL, {
                'rut': '12.345.678-5', 'nombres': 'Ana', 'apellidos': 'Soto',
                'correo': 'ana@test.cl', 'id_rol': Roles.TRABAJADOR, 'password': NUEVA,
            }, format='json'),
        }
        self.client.force_authenticate(None)
        respuestas['login'] = self.client.post(
            LOGIN_URL, {'identificador': 'trabajador@test.cl', 'password': NUEVA}, format='json')

        self.usuario.refresh_from_db()
        hashes = {self.usuario.password, Usuario.objects.get(correo='ana@test.cl').password}
        for nombre, resp in respuestas.items():
            with self.subTest(respuesta=nombre):
                self.assertLess(resp.status_code, 300, resp.data)
                for elemento in _claves_y_valores(resp.data):
                    self.assertNotIn('password', elemento.lower())
                    self.assertNotIn(elemento, hashes)
                    self.assertNotEqual(elemento, NUEVA)
