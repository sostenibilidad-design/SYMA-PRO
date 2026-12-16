"""Entrega B · sincronizar_si_toca: candado, intervalo de 60 s y revisión del modifiedTime antes de descargar.

Drive se reemplaza con mocks SOLO aquí; el sistema real sigue consultando la API.
"""
from datetime import timedelta
from unittest.mock import patch

from django.db import connection, connections
from django.test import TestCase
from django.utils import timezone

from personal import sincronizacion as s
from personal.models import SincronizacionDrive

ARCHIVO = {'id': 'archivo-1Q', 'mimeType': 'xlsx', 'modifiedTime': '2026-12-16T13:00:00.000Z'}


class SincronizarSiTocaTests(TestCase):

    def setUp(self):
        self.meta = dict(ARCHIVO)
        self.ubicar = patch.object(s, 'ubicar_archivo_quincena', side_effect=lambda: ('servicio', dict(self.meta))).start()
        self.descargar = patch.object(s, 'fetch_and_store_empleados', return_value='ok').start()
        self.addCleanup(patch.stopall)

    def estado(self):
        return SincronizacionDrive.objects.get(pk=1)

    def hace(self, segundos):
        SincronizacionDrive.objects.filter(pk=1).update(ultimo_intento=timezone.now() - timedelta(seconds=segundos))

    def test_la_primera_vez_descarga_y_sube_la_version(self):
        self.assertEqual(s.sincronizar_si_toca(), s.SINCRONIZADO)
        self.descargar.assert_called_once_with(archivo=('servicio', ARCHIVO))
        estado = self.estado()
        self.assertEqual((estado.version, estado.ultima_revision_drive, estado.ultimo_error),
                         (1, 'archivo-1Q:2026-12-16T13:00:00.000Z', ''))

    def test_antes_de_60_s_no_consulta_drive(self):
        s.sincronizar_si_toca()
        self.hace(59)
        self.assertEqual(s.sincronizar_si_toca(), s.RECIENTE)
        self.assertEqual((self.ubicar.call_count, self.descargar.call_count), (1, 1))

    def test_sin_cambios_en_drive_no_descarga(self):
        s.sincronizar_si_toca()
        self.hace(61)
        self.assertEqual(s.sincronizar_si_toca(), s.SIN_CAMBIOS)
        self.assertEqual((self.ubicar.call_count, self.descargar.call_count), (2, 1))
        self.assertEqual(self.estado().version, 1)

    def test_con_cambios_en_drive_descarga_otra_vez(self):
        s.sincronizar_si_toca()
        self.hace(61)
        self.meta['modifiedTime'] = '2026-12-16T13:05:00.000Z'
        self.assertEqual(s.sincronizar_si_toca(), s.SINCRONIZADO)
        self.assertEqual((self.descargar.call_count, self.estado().version), (2, 2))

    def test_otro_archivo_de_quincena_cuenta_como_cambio(self):
        s.sincronizar_si_toca()
        self.hace(61)
        self.meta['id'] = 'archivo-2Q'
        self.assertEqual(s.sincronizar_si_toca(), s.SINCRONIZADO)

    def test_forzar_no_mira_el_intervalo_ni_el_modifiedtime(self):
        s.sincronizar_si_toca()
        self.assertEqual(s.sincronizar_si_toca(forzar=True), s.SINCRONIZADO)
        self.assertEqual(self.descargar.call_count, 2)

    def test_si_drive_falla_guarda_el_error_y_no_insiste_antes_de_60_s(self):
        self.ubicar.side_effect = ConnectionError('Drive caído')
        with self.assertRaises(ConnectionError):
            s.sincronizar_si_toca()
        estado = self.estado()
        self.assertEqual((estado.version, estado.ultimo_error), (0, 'Drive caído'))
        self.assertIsNotNone(estado.ultimo_intento)
        self.assertEqual(s.sincronizar_si_toca(), s.RECIENTE)
        with connection.cursor() as cursor:                                   # el candado quedó libre
            cursor.execute('SELECT IS_FREE_LOCK(%s)', [s.CANDADO])
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_despues_de_un_error_una_sincronizacion_buena_lo_limpia(self):
        SincronizacionDrive.objects.create(pk=1, ultimo_error='Drive caído')
        s.sincronizar_si_toca()
        self.assertEqual(self.estado().ultimo_error, '')

    def test_con_el_candado_ocupado_sale_sin_error_y_sin_consultar_drive(self):
        otra = connections.create_connection('default')
        self.assertTrue(otra.settings_dict['NAME'].startswith('test_'))
        self.addCleanup(otra.close)
        with otra.cursor() as cursor:
            cursor.execute('SELECT GET_LOCK(%s, 0)', [s.CANDADO])
            self.assertEqual(cursor.fetchone()[0], 1)
        try:
            self.assertEqual(s.sincronizar_si_toca(forzar=True), s.OCUPADO)
        finally:
            with otra.cursor() as cursor:
                cursor.execute('SELECT RELEASE_LOCK(%s)', [s.CANDADO])
        self.ubicar.assert_not_called()
        self.descargar.assert_not_called()
