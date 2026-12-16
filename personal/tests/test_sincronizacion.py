"""Entregas B y C2 · sincronizar_si_toca: candado, intervalo de 60 s y modifiedTime por quincena, archivo de la quincena
de la fecha que se registra, solo_crear fuera de la quincena actual y ultima_exitosa.

Drive se reemplaza con mocks SOLO aquí; el sistema real sigue consultando la API.
"""
from datetime import timedelta
from unittest.mock import patch

from django.db import connection, connections
from django.test import TestCase
from django.utils import timezone

from personal import sincronizacion as s
from personal.models import SincronizacionDrive

HOY = timezone.localdate()
PASADA = HOY - timedelta(days=40)          # siempre otra quincena
MODIFICADO = '2026-12-16T13:00:00.000Z'


class SincronizarSiTocaTests(TestCase):

    def setUp(self):
        self.revisiones = {}                 # quincena -> modifiedTime que «tiene» Drive
        self.fechas_pedidas = []

        def ubicar(fecha=None):
            self.fechas_pedidas.append(fecha)
            q = s.quincena_de(fecha)
            return 'servicio', {'id': f'archivo-{q}', 'mimeType': 'xlsx', 'modifiedTime': self.revisiones.get(q, MODIFICADO)}

        self.ubicar = patch.object(s, 'ubicar_archivo_quincena', side_effect=ubicar).start()
        self.descargar = patch.object(s, 'fetch_and_store_empleados', return_value='ok').start()
        self.addCleanup(patch.stopall)

    def estado(self, fecha=HOY):
        return SincronizacionDrive.objects.get(quincena=s.quincena_de(fecha))

    def hace(self, segundos, fecha=HOY):
        SincronizacionDrive.objects.filter(quincena=s.quincena_de(fecha)).update(
            ultimo_intento=timezone.now() - timedelta(seconds=segundos))

    # ---------- Intervalo, modifiedTime y candado (entrega B) ----------
    def test_la_primera_vez_descarga_y_sube_la_version(self):
        self.assertEqual(s.sincronizar_si_toca(), s.SINCRONIZADO)
        q = s.quincena_de(HOY)
        self.descargar.assert_called_once_with(
            archivo=('servicio', {'id': f'archivo-{q}', 'mimeType': 'xlsx', 'modifiedTime': MODIFICADO}), solo_crear=False)
        estado = self.estado()
        self.assertEqual((estado.version, estado.ultima_revision_drive, estado.ultimo_error),
                         (1, f'archivo-{q}:{MODIFICADO}', ''))
        self.assertIsNotNone(estado.ultima_exitosa)

    def test_antes_de_60_s_no_consulta_drive(self):
        s.sincronizar_si_toca()
        self.hace(59)
        self.assertEqual(s.sincronizar_si_toca(), s.RECIENTE)
        self.assertEqual((self.ubicar.call_count, self.descargar.call_count), (1, 1))

    def test_sin_cambios_en_drive_no_descarga_pero_cuenta_como_exitosa(self):
        s.sincronizar_si_toca()
        self.hace(61)
        antes = self.estado().ultima_exitosa
        self.assertEqual(s.sincronizar_si_toca(), s.SIN_CAMBIOS)
        self.assertEqual((self.ubicar.call_count, self.descargar.call_count), (2, 1))
        self.assertEqual(self.estado().version, 1)
        self.assertGreater(self.estado().ultima_exitosa, antes)

    def test_con_cambios_en_drive_descarga_otra_vez(self):
        s.sincronizar_si_toca()
        self.hace(61)
        self.revisiones[s.quincena_de(HOY)] = '2026-12-16T13:05:00.000Z'
        self.assertEqual(s.sincronizar_si_toca(), s.SINCRONIZADO)
        self.assertEqual((self.descargar.call_count, self.estado().version), (2, 2))

    def test_forzar_no_mira_el_intervalo_ni_el_modifiedtime(self):
        s.sincronizar_si_toca()
        self.assertEqual(s.sincronizar_si_toca(forzar=True), s.SINCRONIZADO)
        self.assertEqual(self.descargar.call_count, 2)

    def test_si_drive_falla_guarda_el_error_no_cambia_ultima_exitosa_y_no_insiste(self):
        s.sincronizar_si_toca()
        exitosa = self.estado().ultima_exitosa
        self.hace(61)
        self.ubicar.side_effect = ConnectionError('Drive caído')
        with self.assertRaises(ConnectionError):
            s.sincronizar_si_toca()
        estado = self.estado()
        self.assertEqual((estado.version, estado.ultimo_error, estado.ultima_exitosa), (1, 'Drive caído', exitosa))
        self.assertEqual(s.sincronizar_si_toca(), s.RECIENTE)
        with connection.cursor() as cursor:                                   # el candado quedó libre
            cursor.execute('SELECT IS_FREE_LOCK(%s)', [s.CANDADO])
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_despues_de_un_error_una_sincronizacion_buena_lo_limpia(self):
        SincronizacionDrive.objects.create(quincena=s.quincena_de(HOY), ultimo_error='Drive caído')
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
            with patch.object(s, 'ESPERA_FORZADA', 1):           # forzar espera, pero el test no espera 20 s
                self.assertEqual(s.sincronizar_si_toca(forzar=True), s.OCUPADO)
            self.assertEqual(s.sincronizar_si_toca(), s.OCUPADO)
        finally:
            with otra.cursor() as cursor:
                cursor.execute('SELECT RELEASE_LOCK(%s)', [s.CANDADO])
        self.ubicar.assert_not_called()
        self.descargar.assert_not_called()

    def test_forzar_espera_el_candado_y_sin_forzar_no(self):
        with patch.object(s, 'candado_mysql', side_effect=s.CandadoOcupado(s.CANDADO)) as candado:
            s.sincronizar_si_toca(forzar=True)
            s.sincronizar_si_toca()
        self.assertEqual([c.kwargs['espera'] for c in candado.call_args_list], [s.ESPERA_FORZADA, 0])
        self.assertEqual(s.ESPERA_FORZADA, 20)

    # ---------- Por quincena (C2) ----------
    def test_usa_el_archivo_de_la_quincena_de_la_fecha(self):
        s.sincronizar_si_toca(PASADA)
        self.assertEqual(self.fechas_pedidas, [PASADA])
        self.assertTrue(SincronizacionDrive.objects.filter(quincena=s.quincena_de(PASADA)).exists())

    def test_quincena_pasada_solo_crea(self):
        s.sincronizar_si_toca(PASADA)
        self.assertTrue(self.descargar.call_args.kwargs['solo_crear'])

    def test_quincena_futura_solo_crea(self):
        s.sincronizar_si_toca(HOY + timedelta(days=40))
        self.assertTrue(self.descargar.call_args.kwargs['solo_crear'])

    def test_dos_quincenas_alternadas_no_descargan_en_cada_consulta(self):
        s.sincronizar_si_toca(HOY)
        s.sincronizar_si_toca(PASADA)
        for _ in range(3):
            self.hace(61, HOY)
            self.hace(61, PASADA)
            self.assertEqual(s.sincronizar_si_toca(HOY), s.SIN_CAMBIOS)
            self.assertEqual(s.sincronizar_si_toca(PASADA), s.SIN_CAMBIOS)
        self.assertEqual(self.descargar.call_count, 2)

    def test_el_intervalo_es_por_quincena(self):
        s.sincronizar_si_toca(HOY)
        self.assertEqual(s.sincronizar_si_toca(PASADA), s.SINCRONIZADO)      # la otra quincena no espera 60 s

    def test_version_lleva_el_id_de_la_fila(self):
        s.sincronizar_si_toca(HOY)
        estado = self.estado()
        self.assertEqual(s.version_de(estado), f'{estado.pk}.1')

    def test_quincena_de(self):
        from datetime import date
        self.assertEqual([s.quincena_de(date(2026, 12, 15)), s.quincena_de(date(2026, 12, 16)), s.quincena_de(date(2027, 1, 1))],
                         ['2026-12-1Q', '2026-12-2Q', '2027-01-1Q'])
