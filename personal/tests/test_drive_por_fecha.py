"""C2 · El archivo de Drive sale de la quincena de la fecha que se registra (P33) y, fuera de la quincena actual, la
sincronización solo crea empleados nuevos. Drive se reemplaza con mocks SOLO aquí."""
from datetime import date
from unittest.mock import patch

import pandas as pd
from django.test import TestCase
from django.utils import timezone

from personal import google_drive_utils as gdu
from personal.models import Empleado

ARCHIVOS = [{'id': 'a1', 'name': 'Cargos 1Q', 'mimeType': 'xlsx'}, {'id': 'a2', 'name': 'Cargos 2Q', 'mimeType': 'xlsx'}]


@patch.object(gdu, 'list_folder', return_value=ARCHIVOS)
@patch.object(gdu, 'find_month_folder', return_value={'id': 'mes'})
@patch.object(gdu, 'find_year_folder', return_value={'id': 'anio'})
@patch.object(gdu, 'get_drive_service', return_value='servicio')
class ArchivoDeLaFechaTests(TestCase):

    def test_segunda_quincena(self, _servicio, anio, mes, _lista):
        _, meta = gdu.ubicar_archivo_quincena('raiz', fecha=date(2026, 12, 16))
        anio.assert_called_once_with('servicio', 'raiz', 2026)
        mes.assert_called_once_with('servicio', 'anio', 12)
        self.assertEqual(meta['id'], 'a2')

    def test_primera_quincena_de_otro_mes_y_anio(self, _servicio, anio, mes, _lista):
        _, meta = gdu.ubicar_archivo_quincena('raiz', fecha=date(2027, 1, 15))
        anio.assert_called_once_with('servicio', 'raiz', 2027)
        mes.assert_called_once_with('servicio', 'anio', 1)
        self.assertEqual(meta['id'], 'a1')

    def test_sin_fecha_usa_hoy_en_bogota(self, _servicio, anio, mes, _lista):
        hoy = timezone.localdate()
        _, meta = gdu.ubicar_archivo_quincena('raiz')
        anio.assert_called_once_with('servicio', 'raiz', hoy.year)
        mes.assert_called_once_with('servicio', 'anio', hoy.month)
        self.assertEqual(meta['id'], 'a1' if hoy.day <= 15 else 'a2')


@patch.object(gdu, 'procesar_actividades_excel')
@patch.object(gdu, 'conciliar_con_cargos', return_value={'inactivados': 0, 'reactivados': 0})
class SoloCrearTests(TestCase):
    FILAS = [{'cedula': '100', 'nombre': 'Ana Cambiada', 'cargo': 'Oficial'},
             {'cedula': '300', 'nombre': 'Caro', 'cargo': 'Ayudante'}]

    def setUp(self):
        Empleado.objects.create(cedula='100', nombre_completo='Ana', cargo='Ayudante')

    def sincronizar(self, **extra):
        def descargar(service, file_meta, dest):
            pd.DataFrame(self.FILAS).to_excel(dest, sheet_name='Cargos', index=False)
        with patch.object(gdu, 'download_file', side_effect=descargar):
            return gdu.fetch_and_store_empleados(archivo=('servicio', {'id': 'x', 'mimeType': 'xlsx'}), **extra)

    def test_solo_crear_no_modifica_no_concilia_ni_toca_actividades(self, conciliar, actividades):
        self.sincronizar(solo_crear=True)
        ana = Empleado.objects.get(pk='100')
        self.assertEqual((ana.nombre_completo, ana.cargo), ('Ana', 'Ayudante'))
        self.assertTrue(Empleado.objects.filter(pk='300', nombre_completo='Caro').exists())
        conciliar.assert_not_called()
        actividades.assert_not_called()

    def test_quincena_actual_sigue_siendo_completa(self, conciliar, actividades):
        self.sincronizar()
        self.assertEqual(Empleado.objects.get(pk='100').nombre_completo, 'Ana Cambiada')
        conciliar.assert_called_once()
        actividades.assert_called_once()
