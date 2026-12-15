"""Ítem 5 · Una misma persona no puede quedar registrada en dos proyectos el mismo día (cualquier novedad ocupa el día)."""
import json
from datetime import date

from django.urls import reverse

from registro_asistencia.models import MaestroAsistencia, RegistroEntradaSalida

from .test_sesion_registro import BaseSesion

LUN5, MAR6 = date(2026, 10, 5), date(2026, 10, 6)


class DuplicadosEntreProyectosTests(BaseSesion):

    def setUp(self):
        super().setUp()
        self.ciudadela = self.crear_proyecto('Ciudadela')

    def test_el_paso_1_no_muestra_ni_acepta_a_quien_ya_esta_en_otro_proyecto(self):
        self.registrar_dia(self.ciudadela, LUN5, {self.ana: 'Incapacidad general'})     # no solo la asistencia

        respuesta = self.abrir(self.guayabal, LUN5)
        self.assertNotIn(self.ana, respuesta.context['empleados'])
        self.assertEqual(respuesta.context['ya_registrados'], ['Ana (Ciudadela)'])
        self.paso1(self.guayabal, LUN5, {'100': 'asistencia_normal'})                  # se envía igual
        self.assertEqual(self.borrador(self.guayabal, LUN5).obtener('paso1'), {})

    def test_el_paso_5_no_guarda_si_mientras_tanto_quedo_en_otro_proyecto(self):
        self.abrir(self.guayabal, LUN5)
        self.paso1(self.guayabal, LUN5, {'100': 'ausentismo'})
        self.registrar_dia(self.ciudadela, LUN5, {self.ana: 'Asistencia'})            # otro usuario guarda primero

        respuesta = self.client.post(self.url('paso_5_vista_previa', self.guayabal, LUN5), {'final_novedad_100': 'ausentismo'})

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Ana ya está registrado el 05/10/2026 en Ciudadela.', respuesta.context['errores'])
        self.assertFalse(RegistroEntradaSalida.objects.filter(maestro__proyecto=self.guayabal).exists())
        self.assertEqual(MaestroAsistencia.objects.get(proyecto=self.guayabal).estado, 'Borrador')

    def test_editar_fecha_de_ingreso_no_crea_un_dia_ocupado_en_otro_proyecto(self):
        self.registrar_dia(self.guayabal, LUN5, {})                                    # día guardado sin Ana
        self.registrar_dia(self.guayabal, MAR6, {self.ana: 'Asistencia'})              # su ingreso actual
        self.registrar_dia(self.ciudadela, LUN5, {self.ana: 'Asistencia'})

        url = reverse('fecha_ingreso_agregar', args=[self.guayabal.pk, 2026, 10, 1, '100'])
        cuerpo = {'nueva': '2026-10-05', 'actual': '2026-10-06',
                  'dias': {'2026-10-05': {'novedad': ['Incapacidad general']}}}
        respuesta = self.client.post(url, json.dumps(cuerpo), content_type='application/json')

        self.assertEqual(respuesta.status_code, 400, respuesta.content)
        self.assertIn('Ya está registrado ese día en Ciudadela.', respuesta.json()['errores'][0])
        self.assertFalse(RegistroEntradaSalida.objects.filter(maestro__proyecto=self.guayabal, maestro__fecha=LUN5).exists())
