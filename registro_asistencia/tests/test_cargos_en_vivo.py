"""Entrega B · El registro sigue a «Cargos» (Drive) mientras se registra.

Reglas a/b para quien falta en «Cargos» sin retiro, el endpoint `estado_registro` que consulta el navegador y la
confirmación que piden los pasos 1 y 5 cuando alguien se quitó de Drive. Drive se simula SOLO aquí.
"""
from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from medicion_rendimiento.models import Cumplimiento
from personal.models import Empleado, SincronizacionDrive
from personal.sincronizacion import quincena_de
from registro_asistencia.models import MaestroAsistencia, RegistroEntradaSalida
from registro_asistencia.servicios.disponibilidad import quitados_de_drive, segun_cargos

from .test_sesion_registro import BaseSesion

LUN5, MAR6 = date(2026, 10, 5), date(2026, 10, 6)
SIN_DRIVE = 'registro_asistencia.views.sincronizar_si_toca'


class Base(BaseSesion):
    def setUp(self):
        super().setUp()
        self.beto = self.crear_empleado('200', 'Beto', ubicacion='Guayabal')
        self.sincronizar = patch(SIN_DRIVE, return_value='reciente').start()
        self.addCleanup(patch.stopall)

    def quitar_de_drive(self, *empleados):
        Empleado.objects.filter(pk__in=[e.pk for e in empleados]).update(falta_en_cargos_desde=LUN5)


class ReglasCargosTests(Base):

    def test_a_sin_registros_no_aparece_y_no_se_borra(self):
        self.quitar_de_drive(self.beto)
        respuesta = self.abrir(self.guayabal, MAR6)
        self.assertEqual([e.pk for e in respuesta.context['empleados']], ['100'])
        self.assertTrue(Empleado.objects.filter(pk='200').exists())

    def test_b_con_registros_en_cualquier_fecha_y_proyecto_aparece_marcado(self):
        otro = self.crear_proyecto('Ciudadela')
        self.registrar_dia(otro, date(2026, 9, 1), {self.beto: 'Ausentismo'})
        self.quitar_de_drive(self.beto)
        empleados = {e.pk: e.retirado_de_drive for e in self.abrir(self.guayabal, MAR6).context['empleados']}
        self.assertEqual(empleados, {'100': False, '200': True})

    def test_vuelve_a_drive_y_aparece_normal(self):
        self.quitar_de_drive(self.beto)
        Empleado.objects.filter(pk='200').update(falta_en_cargos_desde=None)
        empleados = {e.pk: e.retirado_de_drive for e in segun_cargos(Empleado.objects.all())}
        self.assertEqual(empleados, {'100': False, '200': False})

    def test_quitados_de_drive_solo_cuenta_la_regla_a(self):
        self.registrar_dia(self.guayabal, LUN5, {self.ana: 'Asistencia'})
        self.quitar_de_drive(self.ana, self.beto)
        self.assertEqual(quitados_de_drive(['100', '200']), {'200'})


class EstadoRegistroTests(Base):

    def url_estado(self, **extra):
        consulta = '&'.join(f'{k}={v}' for k, v in {'fecha': MAR6.isoformat(), **extra}.items())
        return f"{reverse('estado_registro', args=[self.guayabal.pk])}?{consulta}"

    def test_sin_sesion_responde_401_en_json(self):
        self.client.logout()
        respuesta = self.client.get(self.url_estado())
        self.assertEqual(respuesta.status_code, 401)
        self.assertFalse(respuesta.json()['success'])
        self.sincronizar.assert_not_called()

    def test_devuelve_la_misma_lista_del_paso_1_y_las_actividades(self):
        otro = self.crear_proyecto('Ciudadela')
        self.crear_empleado('300', 'Caro', ubicacion='Guayabal')
        self.registrar_dia(otro, MAR6, {Empleado.objects.get(pk='300'): 'Asistencia'})       # ítem 5: ya está en otro
        self.quitar_de_drive(self.beto)                                                       # regla a
        Cumplimiento.objects.create(proyecto=self.guayabal, actividad='Muros', cumplimiento_presupuestal=5)
        Cumplimiento.objects.create(proyecto=self.guayabal, actividad='Aseo')
        Cumplimiento.objects.create(proyecto=otro, actividad='Otra obra', cumplimiento_presupuestal=5)

        datos = self.client.get(self.url_estado()).json()

        self.sincronizar.assert_called_once_with(MAR6)          # C2: la quincena de la fecha que se registra
        self.assertFalse(datos['sin_cambios'])
        self.assertEqual((datos['nuevos'], datos['quitados']), ([], []))   # sin borrador: paso 1
        self.assertEqual(datos['empleados'], [{'cedula': '100', 'nombre': 'Ana', 'cargo': 'Ayudante', 'retirado_de_drive': False}])
        self.assertEqual(sorted(datos['actividades'], key=lambda a: a['nombre']),
                         [{'nombre': 'Aseo', 'con_cumplimiento': False}, {'nombre': 'Muros', 'con_cumplimiento': True}])

    def test_con_la_misma_version_responde_sin_cambios(self):
        estado = SincronizacionDrive.objects.create(quincena=quincena_de(MAR6), version=7, ultimo_intento=timezone.now())
        datos = self.client.get(self.url_estado(version=f'{estado.pk}.7')).json()
        self.assertEqual((datos['version'], datos['sin_cambios']), (f'{estado.pk}.7', True))
        self.assertNotIn('empleados', datos)
        self.assertTrue(self.client.get(self.url_estado(version=f'{estado.pk}.6')).json()['empleados'])
        self.assertTrue(self.client.get(self.url_estado(version='7')).json()['empleados'])      # formato viejo

    def test_si_drive_falla_responde_con_la_bd_y_lo_avisa(self):
        self.sincronizar.side_effect = ConnectionError('Drive caído')
        SincronizacionDrive.objects.create(quincena=quincena_de(MAR6), ultimo_error='Drive caído')
        with self.assertLogs('registro_asistencia.views', level='ERROR'):
            datos = self.client.get(self.url_estado()).json()
        self.assertTrue(datos['error_drive'])
        self.assertEqual([e['cedula'] for e in datos['empleados']], ['100', '200'])

    def test_fecha_no_valida_responde_400(self):
        respuesta = self.client.get(f"{reverse('estado_registro', args=[self.guayabal.pk])}?fecha=ayer")
        self.assertEqual(respuesta.status_code, 400)


class ConfirmarQuitadosTests(Base):

    def test_paso_1_sin_confirmacion_no_guarda_y_avisa(self):
        self.abrir(self.guayabal, LUN5)
        self.quitar_de_drive(self.beto)                         # se quita mientras la persona marca
        respuesta = self.paso1(self.guayabal, LUN5, {'100': 'asistencia_normal', '200': 'ausentismo'})

        self.assertRedirects(respuesta, self.url('paso_1_novedades', self.guayabal, LUN5), fetch_redirect_response=False)
        self.assertEqual(self.borrador(self.guayabal, LUN5).obtener('paso1'), {})
        avisos = [(str(m), m.extra_tags) for m in get_messages(respuesta.wsgi_request)]
        self.assertEqual(len(avisos), 1)
        self.assertIn('Beto', avisos[0][0])
        self.assertEqual(avisos[0][1], 'quitados-drive')

    def test_paso_1_con_confirmacion_sigue_sin_el_quitado(self):
        self.abrir(self.guayabal, LUN5)
        self.quitar_de_drive(self.beto)
        datos = {'empleados_confirmados[]': ['100', '200'], 'novedad_100': 'ausentismo', 'novedad_200': 'ausentismo',
                 'confirmar_quitados': '1'}
        self.client.post(self.url('paso_1_novedades', self.guayabal, LUN5), datos)
        self.assertEqual(self.borrador(self.guayabal, LUN5).obtener('paso1'), {'100': 'ausentismo'})

    def preparar_paso_5(self):
        self.abrir(self.guayabal, LUN5)
        self.paso1(self.guayabal, LUN5, {'100': 'ausentismo', '200': 'ausentismo'})
        self.quitar_de_drive(self.beto)                         # se quita antes de guardar
        return {'final_novedad_100': 'ausentismo', 'final_novedad_200': 'ausentismo'}

    def test_paso_5_sin_confirmacion_no_guarda_y_avisa(self):
        respuesta = self.client.post(self.url('paso_5_vista_previa', self.guayabal, LUN5), self.preparar_paso_5())

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(any('Beto' in e and 'Drive' in e for e in respuesta.context['errores']), respuesta.context['errores'])
        self.assertFalse(RegistroEntradaSalida.objects.exists())
        self.assertEqual(MaestroAsistencia.objects.get(proyecto=self.guayabal).estado, 'Borrador')

    def test_paso_5_con_confirmacion_guarda_sin_el_quitado(self):
        datos = {**self.preparar_paso_5(), 'confirmar_quitados': '1'}
        self.client.post(self.url('paso_5_vista_previa', self.guayabal, LUN5), datos)

        self.assertEqual(list(RegistroEntradaSalida.objects.values_list('empleado_id', flat=True)), ['100'])
        self.assertEqual(MaestroAsistencia.objects.get(proyecto=self.guayabal).estado, 'Completado')
        self.assertTrue(Empleado.objects.filter(pk='200').exists())


class BotonSincronizarTests(Base):

    def url_boton(self):
        return reverse('sincronizar_drive_inicial', args=[self.guayabal.pk])

    def test_sin_fecha_fuerza_la_quincena_de_hoy(self):
        respuesta = self.client.post(self.url_boton())
        self.assertEqual(respuesta.status_code, 200)
        self.sincronizar.assert_called_once_with(timezone.localdate(), forzar=True)

    def test_con_fecha_fuerza_la_quincena_de_esa_fecha(self):
        self.client.post(self.url_boton(), {'fecha': '2026-10-06'})
        self.sincronizar.assert_called_once_with(MAR6, forzar=True)

    def test_fecha_no_valida_responde_400(self):
        self.assertEqual(self.client.post(self.url_boton(), {'fecha': 'ayer'}).status_code, 400)
        self.sincronizar.assert_not_called()

    def test_si_drive_falla_deja_continuar_con_la_hora_de_los_datos(self):
        """P36: 200 con drive_error y la hora de la última sincronización buena de esa quincena."""
        self.sincronizar.side_effect = ConnectionError('Drive caído')
        hace_rato = timezone.now() - timedelta(hours=2)
        SincronizacionDrive.objects.create(quincena=quincena_de(timezone.localdate()), ultima_exitosa=hace_rato)
        with self.assertLogs('registro_asistencia.views', level='ERROR'):
            datos = self.client.post(self.url_boton()).json()
        self.assertEqual((datos['success'], datos['drive_error']), (True, True))
        self.assertEqual(datos['datos_de'], f"{timezone.localtime(hace_rato):%H:%M}" if timezone.localtime(hace_rato).date()
                         == timezone.localdate() else f"{timezone.localtime(hace_rato):%d/%m/%Y %H:%M}")

    def test_si_drive_nunca_respondio_datos_de_es_none(self):
        self.sincronizar.side_effect = ConnectionError('Drive caído')
        with self.assertLogs('registro_asistencia.views', level='ERROR'):
            datos = self.client.post(self.url_boton(), {'fecha': '2026-10-06'}).json()
        self.assertEqual((datos['drive_error'], datos['datos_de']), (True, None))

    def test_otro_dia_muestra_la_fecha_completa(self):
        from registro_asistencia.views import texto_hora_sincronizacion
        ayer = timezone.now() - timedelta(days=1)
        self.assertEqual(texto_hora_sincronizacion(ayer), f"{timezone.localtime(ayer):%d/%m/%Y %H:%M}")
        self.assertIsNone(texto_hora_sincronizacion(None))


class NuevosYQuitadosTests(Base):
    """C2: el endpoint compara con el borrador del paso 1 (pasos 2 a 5) y el paso 5 da los datos para su aviso y marca."""

    def url_estado(self):
        return f"{reverse('estado_registro', args=[self.guayabal.pk])}?fecha={LUN5.isoformat()}"

    def test_nuevos_y_quitados_respecto_del_borrador(self):
        self.abrir(self.guayabal, LUN5)
        self.paso1(self.guayabal, LUN5, {'100': 'ausentismo', '200': 'ausentismo'})
        self.crear_empleado('300', 'Caro', ubicacion='Guayabal')           # Drive lo agrega a mitad del registro
        self.quitar_de_drive(self.beto)                                    # y quita a Beto (sin registros)

        datos = self.client.get(self.url_estado()).json()

        self.assertEqual(datos['nuevos'], [{'cedula': '300', 'nombre': 'Caro'}])
        self.assertEqual(datos['quitados'], ['200'])

    def test_paso_5_rechazado_da_los_nombres_y_la_marca(self):
        otro = self.crear_proyecto('Ciudadela')
        self.registrar_dia(otro, date(2026, 9, 1), {self.ana: 'Ausentismo'})   # Ana con registros: regla b
        self.abrir(self.guayabal, LUN5)
        self.paso1(self.guayabal, LUN5, {'100': 'ausentismo', '200': 'ausentismo'})
        self.quitar_de_drive(self.ana, self.beto)

        respuesta = self.client.post(self.url('paso_5_vista_previa', self.guayabal, LUN5),
                                     {'final_novedad_100': 'ausentismo', 'final_novedad_200': 'ausentismo'})

        self.assertEqual(respuesta.context['quitados_drive'], ['Beto'])
        marcas = {f['empleado'].pk: f['retirado_de_drive'] for f in respuesta.context['consolidado']}
        self.assertEqual(marcas, {'100': True, '200': True})

    def test_paso_5_sin_quitados_no_trae_nombres(self):
        self.abrir(self.guayabal, LUN5)
        self.paso1(self.guayabal, LUN5, {'100': 'ausentismo'})
        respuesta = self.client.get(self.url('paso_5_vista_previa', self.guayabal, LUN5))
        self.assertEqual(respuesta.context['quitados_drive'], [])
        self.assertEqual([f['retirado_de_drive'] for f in respuesta.context['consolidado']], [False])
