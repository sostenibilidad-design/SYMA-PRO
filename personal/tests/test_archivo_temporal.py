"""Entrega A: cada sincronización con Drive usa su propio archivo temporal y lo borra aunque falle.

Drive se reemplaza con mocks SOLO aquí; el sistema real sigue consultando la API.
"""
import os
import tempfile
from unittest.mock import patch

import pandas as pd
from django.test import TestCase

from personal import google_drive_utils as gdu
from personal.models import Empleado

RUTA_FIJA_ANTERIOR = os.path.join(tempfile.gettempdir(), "empleados.xlsx")


@patch.object(gdu, 'procesar_actividades_excel')
@patch.object(gdu, 'pick_quincena_file', return_value={'id': 'archivo', 'mimeType': 'xlsx'})
@patch.object(gdu, 'list_folder', return_value=[])
@patch.object(gdu, 'find_month_folder', return_value={'id': 'mes'})
@patch.object(gdu, 'find_year_folder', return_value={'id': 'anio'})
@patch.object(gdu, 'get_drive_service')
class ArchivoTemporalTests(TestCase):
    def setUp(self):
        self.rutas = []

    def descarga_que_escribe(self, filas):
        def descargar(service, file_meta, dest):
            self.rutas.append(dest)
            pd.DataFrame(filas).to_excel(dest, sheet_name='Cargos', index=False)
        return descargar

    def descarga_que_falla(self, service, file_meta, dest):
        self.rutas.append(dest)
        with open(dest, 'wb') as f:
            f.write(b'a medias')
        raise ConnectionError('Drive se cayó a mitad de la descarga')

    def test_cada_ejecucion_usa_un_archivo_distinto_y_lo_borra(self, *_):
        filas = [{'cedula': '100', 'nombre': 'Ana', 'cargo': 'Oficial'}]
        with patch.object(gdu, 'download_file', side_effect=self.descarga_que_escribe(filas)):
            gdu.fetch_and_store_empleados(root_folder_id='raiz')
            gdu.fetch_and_store_empleados(root_folder_id='raiz')
        self.assertEqual(len(self.rutas), 2)
        self.assertNotEqual(self.rutas[0], self.rutas[1])
        self.assertNotIn(RUTA_FIJA_ANTERIOR, self.rutas)
        for ruta in self.rutas:
            self.assertFalse(os.path.exists(ruta), ruta)
        self.assertTrue(Empleado.objects.filter(cedula='100', nombre_completo='Ana').exists())

    def test_si_falla_la_descarga_el_archivo_igual_se_borra(self, *_):
        with patch.object(gdu, 'download_file', side_effect=self.descarga_que_falla):
            with self.assertRaises(ConnectionError):
                gdu.fetch_and_store_empleados(root_folder_id='raiz')
        self.assertEqual(len(self.rutas), 1)
        self.assertFalse(os.path.exists(self.rutas[0]))

    def test_si_falla_la_lectura_el_archivo_igual_se_borra(self, *_):
        filas = [{'nombre': 'Sin columna de cédula'}]
        with patch.object(gdu, 'download_file', side_effect=self.descarga_que_escribe(filas)):
            with self.assertRaisesMessage(Exception, 'No se encontró columna de Cédula'):
                gdu.fetch_and_store_empleados(root_folder_id='raiz')
        self.assertFalse(os.path.exists(self.rutas[0]))
