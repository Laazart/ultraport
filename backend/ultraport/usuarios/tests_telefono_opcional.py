"""El teléfono es opcional al crear y editar; si viene con valor se valida (^9\\d{8}$)."""
from rest_framework.test import APITestCase

from .models import Usuario
from .permissions import Roles
from .tests import PASSWORD, USUARIOS_URL, crear_usuario

INVALIDOS = ('812345678', '9123', '91234567890', 'abc', '9 1234567')


class TelefonoOpcionalTests(APITestCase):
    def setUp(self):
        self.admin = crear_usuario('admin@test.cl', '11111111-1', rol=Roles.ADMINISTRADOR)
        self.usuario = crear_usuario('trabajador@test.cl', '22222222-2', telefono='912345678')
        self.detalle_url = f'{USUARIOS_URL}{self.usuario.pk}/'
        self.client.force_authenticate(self.admin)

    def _crear(self, correo='ana@test.cl', rut='12.345.678-5', **extra):
        datos = {
            'rut': rut, 'nombres': 'Ana', 'apellidos': 'Soto', 'correo': correo,
            'id_rol': Roles.TRABAJADOR, 'password': PASSWORD, **extra,
        }
        return self.client.post(USUARIOS_URL, datos, format='json')

    def _telefono_actual(self):
        self.usuario.refresh_from_db()
        return self.usuario.telefono

    # --- Crear ---

    def test_crear_sin_telefono(self):
        resp = self._crear()
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertIsNone(resp.data['telefono'])
        self.assertIsNone(Usuario.objects.get(correo='ana@test.cl').telefono)

    def test_crear_con_telefono_vacio_o_espacios_o_null(self):
        casos = [('', 'a@test.cl', '12.345.678-5'), ('   ', 'b@test.cl', '5.126.663-3'),
                 (None, 'c@test.cl', '7.654.321-6')]
        for telefono, correo, rut in casos:
            with self.subTest(telefono=repr(telefono)):
                resp = self._crear(correo=correo, rut=rut, telefono=telefono)
                self.assertEqual(resp.status_code, 201, resp.data)
                self.assertIsNone(Usuario.objects.get(correo=correo).telefono)

    def test_varios_usuarios_sin_telefono_no_chocan_por_unico(self):
        self.assertEqual(self._crear(correo='a@test.cl', rut='12.345.678-5').status_code, 201)
        resp = self._crear(correo='b@test.cl', rut='5.126.663-3', telefono='')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(Usuario.objects.filter(telefono__isnull=True).count(), 3)  # + admin

    def test_crear_con_telefono_valido_lo_guarda(self):
        resp = self._crear(telefono='987654321')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['telefono'], '987654321')

    def test_crear_con_telefono_invalido_da_400(self):
        for telefono in INVALIDOS:
            with self.subTest(telefono=telefono):
                resp = self._crear(telefono=telefono)
                self.assertEqual(resp.status_code, 400)
                self.assertIn('telefono', resp.data)
        self.assertFalse(Usuario.objects.filter(correo='ana@test.cl').exists())

    # --- Editar ---

    def test_editar_sin_enviar_telefono_lo_mantiene(self):
        resp = self.client.patch(self.detalle_url, {'nombres': 'Pedro'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self._telefono_actual(), '912345678')

    def test_editar_con_telefono_vacio_lo_borra(self):
        for vacio in ('', '   ', None):
            with self.subTest(telefono=repr(vacio)):
                self.usuario.telefono = '912345678'
                self.usuario.save()
                resp = self.client.patch(self.detalle_url, {'telefono': vacio}, format='json')
                self.assertEqual(resp.status_code, 200, resp.data)
                self.assertIsNone(self._telefono_actual())

    def test_editar_con_telefono_invalido_da_400_y_no_cambia(self):
        for telefono in INVALIDOS:
            with self.subTest(telefono=telefono):
                resp = self.client.patch(self.detalle_url, {'telefono': telefono}, format='json')
                self.assertEqual(resp.status_code, 400)
                self.assertIn('telefono', resp.data)
                self.assertEqual(self._telefono_actual(), '912345678')
