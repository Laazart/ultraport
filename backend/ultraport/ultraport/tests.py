from unittest import mock

from django.db import OperationalError
from django.urls import reverse
from rest_framework.test import APITestCase


class HealthCheckTests(APITestCase):
    def test_responde_200_sin_token(self):
        respuesta = self.client.get(reverse('health'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {'status': 'ok', 'database': 'ok'})

    def test_responde_503_si_falla_la_base(self):
        with mock.patch('ultraport.health.connection.cursor', side_effect=OperationalError('detalle secreto')):
            with self.assertLogs('ultraport.health', level='ERROR') as logs:
                respuesta = self.client.get(reverse('health'))

        self.assertEqual(respuesta.status_code, 503)
        self.assertEqual(respuesta.json(), {'status': 'error', 'database': 'error'})
        self.assertNotIn('detalle secreto', respuesta.content.decode())
        self.assertIn('detalle secreto', '\n'.join(logs.output))
