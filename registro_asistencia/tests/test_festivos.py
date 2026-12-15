"""Ítem 3b: los ajustes de festivos hechos a mano no se pierden al volver a descargar de la API.

La API se reemplaza SOLO aquí (mock de `_descargar`): el sistema real sigue consultándola.
"""
from datetime import date, timedelta
from unittest.mock import patch

from django.contrib import admin
from django.utils import timezone

from registro_asistencia import festivos
from registro_asistencia.admin import FestivoAdmin
from registro_asistencia.models import AnioFestivos, Festivo

from .base import BaseConBD

ANIO = timezone.localdate().year          # año actual: su copia se vuelve a descargar si tiene más de 30 días
DE_LA_API = date(ANIO, 1, 1)
QUITADO = date(ANIO, 3, 3)                # (fecha de prueba) viene de la API, pero se marca a mano como no festivo
AGREGADO = date(ANIO, 3, 4)               # (fecha de prueba) no viene de la API: se agrega a mano
API = [(DE_LA_API, 'Año Nuevo'), (QUITADO, 'Festivo de la API')]


class AjustesDeFestivosTests(BaseConBD):

    def setUp(self):
        super().setUp()
        Festivo.objects.filter(fecha__year=ANIO).delete()
        Festivo.objects.bulk_create([
            Festivo(fecha=DE_LA_API, nombre='Año Nuevo'),
            Festivo(fecha=QUITADO, nombre='Festivo de la API', ajuste=Festivo.QUITADO),
            Festivo(fecha=AGREGADO, nombre='Festivo a mano', ajuste=Festivo.AGREGADO),
        ])

    def vencer_copia(self):
        AnioFestivos.objects.filter(anio=ANIO).update(actualizado_en=timezone.now() - timedelta(days=31))
        festivos._memoria.clear()

    def test_volver_a_descargar_conserva_los_ajustes_a_mano(self):
        with patch('registro_asistencia.festivos._descargar', return_value=API):
            festivos.sincronizar_festivos(ANIO)
        guardados = dict(Festivo.objects.filter(fecha__year=ANIO).values_list('fecha', 'ajuste'))
        self.assertEqual(guardados, {DE_LA_API: '', QUITADO: Festivo.QUITADO, AGREGADO: Festivo.AGREGADO})

    def test_es_festivo_cuenta_el_agregado_y_no_el_quitado(self):
        self.assertTrue(festivos.es_festivo(DE_LA_API))
        self.assertTrue(festivos.es_festivo(AGREGADO))
        self.assertFalse(festivos.es_festivo(QUITADO))

    def test_si_la_api_falla_los_ajustes_se_mantienen(self):
        self.vencer_copia()
        error = festivos.FestivosNoDisponibles('API caída')
        with patch('registro_asistencia.festivos._descargar', side_effect=error) as descargar:
            self.assertTrue(festivos.es_festivo(AGREGADO))
            self.assertFalse(festivos.es_festivo(QUITADO))
        descargar.assert_called_once()

    def test_cambio_en_el_admin_cuenta_de_inmediato(self):
        self.assertTrue(festivos.es_festivo(DE_LA_API))        # queda en la memoria de 1 hora
        festivo = Festivo.objects.get(fecha=DE_LA_API)
        festivo.ajuste = Festivo.QUITADO
        FestivoAdmin(Festivo, admin.site).save_model(None, festivo, None, change=True)
        self.assertFalse(festivos.es_festivo(DE_LA_API))
