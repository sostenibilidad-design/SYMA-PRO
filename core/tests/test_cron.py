"""Ítem 7: endpoint de tareas programadas (Cloud Scheduler) y candado con GET_LOCK de MySQL."""
import os
import time
from unittest.mock import patch

from django.db import connection, connections
from django.test import TestCase
from django.urls import reverse

from core.candados import CandadoOcupado, candado_mysql

TOKEN = 'token-de-prueba'


@patch.dict(os.environ, {'CRON_SECRET_TOKEN': TOKEN})
@patch('core.views.close_old_connections')   # dentro de la transacción del test no se debe cerrar la conexión
class EndpointCronTests(TestCase):
    def url(self, tarea='recordatorio'):
        return reverse('cron_tasks', args=[tarea])

    def post(self, tarea='recordatorio', **extra):
        return self.client.post(self.url(tarea), **extra)

    def test_get_responde_405(self, _cerrar):
        with patch('core.views.alerta_recordatorio_usuario') as tarea:
            r = self.client.get(self.url(), {'token': TOKEN}, HTTP_X_CRON_TOKEN=TOKEN)
        self.assertEqual(r.status_code, 405)
        tarea.assert_not_called()

    def test_sin_token_o_token_malo_responde_401(self, _cerrar):
        casos = {
            'sin encabezado': {},
            'token malo': {'HTTP_X_CRON_TOKEN': 'otro'},
        }
        with patch('core.views.alerta_recordatorio_usuario') as tarea:
            for nombre, extra in casos.items():
                with self.subTest(nombre):
                    self.assertEqual(self.post(**extra).status_code, 401)
            with self.subTest('token en la URL'):
                r = self.client.post(f'{self.url()}?token={TOKEN}')
                self.assertEqual(r.status_code, 401)
        tarea.assert_not_called()

    def test_token_correcto_ejecuta_la_tarea_una_vez(self, _cerrar):
        tareas = {
            'recordatorio': ('core.views.alerta_recordatorio_usuario', {}),
            'control': ('core.views.alerta_incumplimiento_control', {}),
            'drive': ('core.views.sincronizar_si_toca', {'forzar': True}),
        }
        for nombre, (ruta, argumentos) in tareas.items():
            with self.subTest(nombre), patch(ruta, return_value='ok') as tarea:
                r = self.post(nombre, HTTP_X_CRON_TOKEN=TOKEN)
                self.assertEqual(r.status_code, 200)
                tarea.assert_called_once_with(**argumentos)

    def test_drive_con_otra_sincronizacion_en_curso_responde_409(self, _cerrar):
        with patch('core.views.sincronizar_si_toca', return_value='ocupado'):
            r = self.post('drive', HTTP_X_CRON_TOKEN=TOKEN)
        self.assertEqual(r.status_code, 409)

    def test_tarea_inexistente_responde_404(self, _cerrar):
        self.assertEqual(self.post('otra', HTTP_X_CRON_TOKEN=TOKEN).status_code, 404)

    def test_candado_tomado_responde_409_y_no_ejecuta(self, _cerrar):
        with patch('core.views.candado_mysql', side_effect=CandadoOcupado('syma:cron:drive')), \
                patch('core.views.sincronizar_si_toca') as tarea:
            r = self.post('drive', HTTP_X_CRON_TOKEN=TOKEN)
        self.assertEqual(r.status_code, 409)
        tarea.assert_not_called()

    def test_error_en_la_tarea_responde_500(self, _cerrar):
        with patch('core.views.sincronizar_si_toca', side_effect=RuntimeError('Drive caído')), \
                self.assertLogs('core.views', level='ERROR'):
            r = self.post('drive', HTTP_X_CRON_TOKEN=TOKEN)
        self.assertEqual(r.status_code, 500)


class CandadoMysqlTests(TestCase):
    NOMBRE = 'syma:test:candado'

    def setUp(self):
        self.otra = connections.create_connection('default')
        self.assertTrue(self.otra.settings_dict['NAME'].startswith('test_'))
        self.addCleanup(self.otra.close)

    def obtener_desde_otra_conexion(self):
        with self.otra.cursor() as cursor:
            cursor.execute('SELECT GET_LOCK(%s, 0)', [self.NOMBRE])
            obtenido = cursor.fetchone()[0]
            if obtenido == 1:
                cursor.execute('SELECT RELEASE_LOCK(%s)', [self.NOMBRE])
        return obtenido

    def test_otra_conexion_no_obtiene_el_candado_mientras_esta_tomado(self):
        with candado_mysql(self.NOMBRE):
            self.assertEqual(self.obtener_desde_otra_conexion(), 0)
        self.assertEqual(self.obtener_desde_otra_conexion(), 1)

    def test_candado_tomado_por_otra_conexion_lanza_candado_ocupado(self):
        with self.otra.cursor() as cursor:
            cursor.execute('SELECT GET_LOCK(%s, 0)', [self.NOMBRE])
            self.assertEqual(cursor.fetchone()[0], 1)
        try:
            with self.assertRaises(CandadoOcupado):
                with candado_mysql(self.NOMBRE):
                    pass
        finally:
            with self.otra.cursor() as cursor:
                cursor.execute('SELECT RELEASE_LOCK(%s)', [self.NOMBRE])

    def test_con_espera_aguarda_antes_de_rendirse(self):
        with self.otra.cursor() as cursor:
            cursor.execute('SELECT GET_LOCK(%s, 0)', [self.NOMBRE])
        inicio = time.monotonic()
        try:
            with self.assertRaises(CandadoOcupado):
                with candado_mysql(self.NOMBRE, espera=1):
                    pass
        finally:
            with self.otra.cursor() as cursor:
                cursor.execute('SELECT RELEASE_LOCK(%s)', [self.NOMBRE])
        self.assertGreaterEqual(time.monotonic() - inicio, 0.9)

    def test_se_libera_aunque_haya_error(self):
        with self.assertRaises(RuntimeError):
            with candado_mysql(self.NOMBRE):
                raise RuntimeError('falla')
        with connection.cursor() as cursor:
            cursor.execute('SELECT IS_FREE_LOCK(%s)', [self.NOMBRE])
            self.assertEqual(cursor.fetchone()[0], 1)
