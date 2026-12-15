"""Ítem 4 · Validaciones del paso 5 (vista previa) al guardar el día."""
from datetime import date, time

from registro_asistencia.models import MaestroAsistencia, RegistroEntradaSalida

from .test_sesion_registro import BaseSesion

DIA = date(2026, 10, 5)     # lunes


class Paso5Tests(BaseSesion):

    def setUp(self):
        super().setUp()
        self.abrir(self.guayabal, DIA)

    def guardar(self, **campos):
        """Recorre los pasos 1-4 con Ana en asistencia y envía el paso 5 con los campos dados."""
        self.paso1(self.guayabal, DIA, {'100': 'asistencia_normal'})
        self.paso2(self.guayabal, DIA, {'100': '07:00 AM'})
        self.paso3(self.guayabal, DIA, {'100': '04:30 PM'})
        self.paso4(self.guayabal, DIA, {'100': 'Mampostería'})
        datos = {'final_novedad_100': 'asistencia_normal', 'final_entrada_100': '07:00',
                 'final_salida_100': '16:30', 'final_actividad_100': 'Mampostería'}
        datos.update({f'final_{campo}_100': valor for campo, valor in campos.items()})
        return self.client.post(self.url('paso_5_vista_previa', self.guayabal, DIA), datos)

    def assertNoSeGuardo(self, respuesta, error):
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(error, respuesta.context['errores'])
        self.assertFalse(RegistroEntradaSalida.objects.exists())
        self.assertEqual(MaestroAsistencia.objects.get(fecha=DIA).estado, 'Borrador')

    def test_entrada_igual_a_salida_no_se_guarda(self):
        respuesta = self.guardar(entrada='07:00', salida='07:00')
        self.assertNoSeGuardo(respuesta, "La hora de entrada y la de salida de Ana no pueden ser iguales.")

    def test_turno_que_pasa_la_medianoche_se_guarda(self):
        respuesta = self.guardar(entrada='20:00', salida='02:00')
        self.assertEqual(respuesta.status_code, 302)
        registro = RegistroEntradaSalida.objects.get()
        self.assertEqual((registro.hora_inicio, registro.hora_fin), (time(20, 0), time(2, 0)))

    def test_novedad_distinta_de_asistencia_se_guarda_sin_horas_ni_actividad(self):
        respuesta = self.guardar(novedad='incapacidad_general')     # llega con las horas y la actividad de la tabla
        self.assertEqual(respuesta.status_code, 302)
        registro = RegistroEntradaSalida.objects.get()
        self.assertEqual(registro.novedad, 'Incapacidad general')
        self.assertEqual((registro.hora_inicio, registro.hora_fin, registro.actividad), (None, None, None))

    def test_otra_actividad_manual_no_se_guarda(self):
        respuesta = self.guardar(actividad='Otra actividad manual')
        self.assertNoSeGuardo(respuesta, "Faltan datos obligatorios de Ana: la actividad.")
