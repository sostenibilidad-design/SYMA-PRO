"""Ítem 1 · Conciliación con la hoja «Cargos»: nadie se borra; el estado sale de la novedad «Retiro».

La sincronización con Drive se simula (mock): ningún test abre Drive ni la hoja Cargos real.
"""
import io
import tempfile
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from django.conf import settings
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from personal.google_drive_utils import fetch_and_store_empleados
from personal.models import Empleado
from personal.retiros import conciliar_con_cargos
from registro_asistencia.models import RegistroEntradaSalida
from registro_asistencia.servicios.disponibilidad import faltantes_sin_retiro

from .base import BaseConBD

HOY = date(2026, 12, 11)
RETIRO = date(2026, 10, 7)


class ConciliarConCargosTests(BaseConBD):

    def setUp(self):
        super().setUp()
        self.proyecto = self.crear_proyecto()
        self.ana = self.crear_empleado('100', 'Ana')        # sigue en Cargos
        self.beto = self.crear_empleado('200', 'Beto')      # sale de Cargos

    def test_falta_con_retiro_queda_inactivo_con_la_fecha_del_retiro(self):
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'})
        resultado = conciliar_con_cargos(['100'], HOY)

        self.beto.refresh_from_db()
        self.assertFalse(self.beto.activo)
        self.assertEqual(self.beto.fecha_retiro, RETIRO)
        self.assertIsNone(self.beto.falta_en_cargos_desde)
        self.assertEqual(resultado, {'inactivados': 1, 'reactivados': 0})

    def test_falta_sin_retiro_sigue_activo_y_queda_en_el_aviso(self):
        conciliar_con_cargos(['100'], HOY)
        conciliar_con_cargos(['100'], HOY + timedelta(days=3))     # la fecha del aviso no se mueve

        self.beto.refresh_from_db()
        self.assertTrue(self.beto.activo)
        self.assertIsNone(self.beto.fecha_retiro)
        self.assertEqual(self.beto.falta_en_cargos_desde, HOY)
        self.assertEqual(list(faltantes_sin_retiro()), [self.beto])

    def test_retiro_registrado_despues_lo_saca_del_aviso_y_lo_inactiva(self):
        conciliar_con_cargos(['100'], HOY)
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'})
        self.assertEqual(list(faltantes_sin_retiro()), [])        # el aviso desaparece aunque no se sincronice

        conciliar_con_cargos(['100'], HOY + timedelta(days=1))
        self.beto.refresh_from_db()
        self.assertFalse(self.beto.activo)
        self.assertEqual(self.beto.fecha_retiro, RETIRO)
        self.assertIsNone(self.beto.falta_en_cargos_desde)

    def test_retiro_en_borrador_no_cuenta(self):
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'}, estado='Borrador')
        conciliar_con_cargos(['100'], HOY)

        self.beto.refresh_from_db()
        self.assertTrue(self.beto.activo)
        self.assertEqual(self.beto.falta_en_cargos_desde, HOY)

    def test_vuelve_a_cargos_se_reactiva_queda_en_el_log_y_no_toca_el_retiro(self):
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'})
        conciliar_con_cargos(['100'], HOY)

        with self.assertLogs('personal.retiros', level='INFO') as log:
            resultado = conciliar_con_cargos(['100', '200'], HOY + timedelta(days=5))

        self.beto.refresh_from_db()
        self.assertTrue(self.beto.activo)
        self.assertIsNone(self.beto.fecha_retiro)
        self.assertEqual(self.beto.fecha_reactivacion, HOY + timedelta(days=5))
        self.assertEqual(resultado, {'inactivados': 0, 'reactivados': 1})
        self.assertIn('200 reactivado', log.output[0])
        self.assertTrue(RegistroEntradaSalida.objects.filter(empleado=self.beto, novedad='Retiro').exists())

    def test_reactivado_que_vuelve_a_faltar_sin_nuevo_retiro_va_al_aviso(self):
        """El retiro viejo quedó anulado por la reactivación: no vuelve a inactivarlo."""
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'})
        conciliar_con_cargos(['100'], HOY)
        conciliar_con_cargos(['100', '200'], HOY + timedelta(days=1))
        conciliar_con_cargos(['100'], HOY + timedelta(days=2))

        self.beto.refresh_from_db()
        self.assertTrue(self.beto.activo)
        self.assertEqual(self.beto.falta_en_cargos_desde, HOY + timedelta(days=2))

    def test_reactivado_con_un_retiro_nuevo_se_inactiva_con_la_fecha_nueva(self):
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'})
        conciliar_con_cargos(['100'], HOY)
        conciliar_con_cargos(['100', '200'], HOY)                  # reactivado el 11/12
        nuevo_retiro = HOY + timedelta(days=4)
        self.registrar_dia(self.proyecto, nuevo_retiro, {self.beto: 'Retiro'})
        conciliar_con_cargos(['100'], HOY + timedelta(days=6))

        self.beto.refresh_from_db()
        self.assertFalse(self.beto.activo)
        self.assertEqual(self.beto.fecha_retiro, nuevo_retiro)

    def test_nunca_borra_empleados_ni_su_asistencia(self):
        self.registrar_dia(self.proyecto, date(2026, 10, 5), {self.ana: 'Asistencia', self.beto: 'Asistencia'})
        conciliar_con_cargos([], HOY)                              # «Cargos» vacía

        self.assertEqual(Empleado.objects.count(), 2)
        self.assertEqual(RegistroEntradaSalida.objects.count(), 2)

    def test_quien_sigue_en_cargos_no_cambia(self):
        conciliar_con_cargos(['100'], HOY)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.activo)
        self.assertIsNone(self.ana.falta_en_cargos_desde)
        self.assertIsNone(self.ana.fecha_reactivacion)


class SincronizacionDriveSimuladaTests(BaseConBD):
    """fetch_and_store_empleados con Drive y el Excel simulados: la hoja «Cargos» trae solo a Ana."""

    def setUp(self):
        super().setUp()
        self.proyecto = self.crear_proyecto()
        self.beto = self.crear_empleado('200', 'Beto')
        self.registrar_dia(self.proyecto, date(2026, 10, 5), {self.beto: 'Asistencia'})

    def sincronizar(self, cedulas=('100',)):
        hoja = pd.DataFrame({'CC': list(cedulas), 'Nombre': [f'Persona {i}' for i in range(len(cedulas))],
                             'Cargo': 'Ayudante', 'Salario': 1000000, 'Ubicación': 'Guayabal', 'Cuadrilla': '1'})
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        modulo = 'personal.google_drive_utils'
        with patch(f'{modulo}.get_drive_service'), \
                patch(f'{modulo}.find_year_folder', return_value={'id': 'anio'}), \
                patch(f'{modulo}.find_month_folder', return_value={'id': 'mes'}), \
                patch(f'{modulo}.list_folder', return_value=[]), \
                patch(f'{modulo}.pick_quincena_file', return_value={'id': 'archivo'}), \
                patch(f'{modulo}.download_file'), \
                patch(f'{modulo}.pd.read_excel', return_value=hoja), \
                patch(f'{modulo}.procesar_actividades_excel'), \
                patch(f'{modulo}.tempfile.gettempdir', return_value=carpeta.name), \
                redirect_stdout(io.StringIO()):
            return fetch_and_store_empleados('carpeta-de-prueba')

    def test_quien_no_esta_en_cargos_no_se_borra(self):
        resumen = self.sincronizar()

        self.assertTrue(Empleado.objects.filter(cedula='100').exists())          # nuevo
        self.beto.refresh_from_db()                                              # sigue existiendo
        self.assertTrue(self.beto.activo)
        self.assertEqual(self.beto.falta_en_cargos_desde, timezone.localdate())
        self.assertEqual(self.beto.registros_asistencia.count(), 1)              # y su asistencia también
        self.assertIn('0 inactivados por retiro', resumen)

    def cedulas_nuevas(self):
        return set(Empleado.objects.exclude(cedula='200').values_list('cedula', flat=True))

    def test_cedula_leida_como_decimal_no_gana_un_cero(self):
        """Con una celda vacía pandas lee la columna como decimal (9001.0): antes se guardaba '90010'."""
        self.sincronizar([9001, 9002, float('nan')])
        self.assertEqual(self.cedulas_nuevas(), {'9001', '9002'})

    def test_cedula_escrita_como_texto_con_puntos_queda_solo_con_digitos(self):
        self.sincronizar(['1.036.555.444', 'C.C. 9003'])
        self.assertEqual(self.cedulas_nuevas(), {'1036555444', '9003'})

    def test_cedula_decimal_no_entera_se_descarta(self):
        self.sincronizar([9001.5, 9002.0])
        self.assertEqual(self.cedulas_nuevas(), {'9002'})

    def test_con_retiro_queda_inactivo(self):
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'})
        resumen = self.sincronizar()

        self.beto.refresh_from_db()
        self.assertFalse(self.beto.activo)
        self.assertEqual(self.beto.fecha_retiro, RETIRO)
        self.assertIn('1 inactivados por retiro', resumen)


class AvisoFaltantesEnPantallasTests(BaseConBD):

    def setUp(self):
        super().setUp()
        self.iniciar_sesion_admin()
        self.proyecto = self.crear_proyecto()
        self.beto = self.crear_empleado('200', 'Beto Faltante', falta_en_cargos_desde=date(2026, 12, 1))
        self.carla = self.crear_empleado('300', 'Carla Retirada', activo=False, fecha_retiro=RETIRO)

    def test_lista_de_personal_trae_la_ventana_de_faltantes_y_el_estado(self):
        respuesta = self.client.get(reverse('personal'))

        self.assertEqual(respuesta.status_code, 200)
        # Datos de la ventana (json_script) y botón para volver a abrirla, en singular
        self.assertEqual(respuesta.context['faltantes'],
                         [{'nombre': 'Beto Faltante', 'cedula': '200', 'desde': '01/12/2026'}])
        self.assertContains(respuesta, '<script id="datos-faltantes" type="application/json">')
        self.assertContains(respuesta, 'id="btn-faltantes"')
        self.assertContains(respuesta, '1 faltante en Cargos')
        self.assertContains(respuesta, 'js/avisos.js')
        self.assertContains(respuesta, 'personal/js/faltantes.js')
        self.assertNotContains(respuesta, 'aviso-faltantes')                    # ya no hay recuadro fijo
        # Estado del empleado
        self.assertContains(respuesta, 'class="estado-inactivo"')
        self.assertContains(respuesta, '07/10/2026')                             # fecha de retiro de Carla
        # Sin estilos en línea en la plantilla de Personal (base.html tiene uno propio, fuera de este ítem)
        plantilla = Path(settings.BASE_DIR, 'personal', 'templates', 'personal', 'personal.html')
        self.assertNotIn('style=', plantilla.read_text(encoding='utf-8'))

    def test_el_boton_usa_plural_con_varios_faltantes(self):
        self.crear_empleado('400', 'Dora Faltante', falta_en_cargos_desde=date(2026, 12, 2))
        self.crear_empleado('500', 'Eva Faltante', falta_en_cargos_desde=date(2026, 12, 2))
        respuesta = self.client.get(reverse('personal'))

        self.assertContains(respuesta, '3 faltantes en Cargos')

    def test_sin_faltantes_no_hay_ventana_ni_boton(self):
        self.beto.falta_en_cargos_desde = None
        self.beto.save()
        respuesta = self.client.get(reverse('personal'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'datos-faltantes')
        self.assertNotContains(respuesta, 'btn-faltantes')
        self.assertNotContains(respuesta, 'personal/js/faltantes.js')

    def test_sincronizar_personal_no_duplica_el_aviso_en_mensajes(self):
        """Los faltantes los muestra la ventana al volver a Personal: no van también como mensaje."""
        with patch('personal.views.fetch_and_store_empleados', return_value='ok'):
            respuesta = self.client.post(reverse('sincronizar_personal'))

        self.assertRedirects(respuesta, reverse('personal'), fetch_redirect_response=False)
        textos = [str(m) for m in get_messages(respuesta.wsgi_request)]
        self.assertFalse(any('Beto Faltante' in t for t in textos), textos)

    def test_sincronizar_desde_registro_devuelve_los_faltantes(self):
        with patch('registro_asistencia.views.fetch_and_store_empleados', return_value='ok'), \
                patch('registro_asistencia.views.time.sleep'):
            respuesta = self.client.post(reverse('sincronizar_drive_inicial', args=[self.proyecto.pk]))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['faltantes_en_cargos'], [{'nombre': 'Beto Faltante', 'cedula': '200'}])
