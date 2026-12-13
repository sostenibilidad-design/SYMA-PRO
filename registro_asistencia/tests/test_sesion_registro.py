"""Ítem 2 · El borrador del asistente (pasos 1-5 y herramientas opcionales) va separado por proyecto y fecha.

Antes se guardaba en claves globales de la sesión: al abandonar un registro y abrir otro, los datos del anterior
(chips del paso 1, comidas, múltiples, comentarios, históricas) se aplicaban al nuevo para los mismos empleados.
"""
from datetime import date

from django.urls import reverse

from registro_asistencia.models import MaestroAsistencia, RegistroComida, RegistroEntradaSalida
from registro_asistencia.servicios.sesion_registro import PREFIJO, BorradorSesion

from .base import BaseConBD

F1 = date(2026, 10, 5)     # lunes
F2 = date(2026, 10, 6)     # martes


class BaseSesion(BaseConBD):

    def setUp(self):
        super().setUp()
        self.iniciar_sesion_admin()
        self.guayabal = self.crear_proyecto('Guayabal')
        self.ana = self.crear_empleado('100', 'Ana', ubicacion='Guayabal')

    # ---------- Pasos del asistente, como los recorre el navegador ----------
    def url(self, nombre, proyecto, fecha, **extra):
        consulta = '&'.join([f'fecha={fecha.isoformat()}'] + [f'{k}={v}' for k, v in extra.items()])
        return f"{reverse(nombre, args=[proyecto.pk])}?{consulta}"

    def abrir(self, proyecto, fecha):
        return self.client.get(self.url('paso_1_novedades', proyecto, fecha))

    def paso1(self, proyecto, fecha, novedades):
        datos = {'empleados_confirmados[]': list(novedades)}
        datos.update({f'novedad_{ced}': nov for ced, nov in novedades.items()})
        return self.client.post(self.url('paso_1_novedades', proyecto, fecha), datos)

    def paso2(self, proyecto, fecha, horas):
        return self.client.post(self.url('paso_2_hora_inicio', proyecto, fecha),
                                {f'hora_inicio_{ced}': h for ced, h in horas.items()})

    def paso3(self, proyecto, fecha, horas):
        return self.client.post(self.url('paso_3_hora_salida', proyecto, fecha),
                                {f'hora_salida_{ced}': h for ced, h in horas.items()})

    def paso4(self, proyecto, fecha, actividades):
        return self.client.post(self.url('paso_4_actividades', proyecto, fecha),
                                {f'actividad_{ced}': a for ced, a in actividades.items()})

    def herramienta(self, proyecto, fecha, nombre, datos):
        url = f"{reverse('herramienta_opcional', args=[proyecto.pk, nombre])}?fecha={fecha.isoformat()}&paso=3"
        return self.client.post(url, datos)

    def borrador(self, proyecto, fecha):
        return BorradorSesion(self.client.session, proyecto.pk, fecha.isoformat())

    def asignaciones_en_pantalla(self, proyecto, fecha):
        respuesta = self.abrir(proyecto, fecha)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.context['asignaciones_previas']


class RegistrosSeparadosTests(BaseSesion):

    def test_dos_fechas_del_mismo_proyecto_no_se_mezclan(self):
        self.abrir(self.guayabal, F1)
        self.paso1(self.guayabal, F1, {'100': 'asistencia_normal'})

        self.assertEqual(self.asignaciones_en_pantalla(self.guayabal, F2), {})      # F2 empieza vacía
        self.paso1(self.guayabal, F2, {'100': 'ausentismo'})

        self.assertEqual(self.borrador(self.guayabal, F1).obtener('paso1'), {'100': 'asistencia_normal'})
        self.assertEqual(self.borrador(self.guayabal, F2).obtener('paso1'), {'100': 'ausentismo'})
        self.assertEqual(self.asignaciones_en_pantalla(self.guayabal, F1), {'100': 'asistencia_normal'})

    def test_dos_proyectos_el_mismo_dia_no_se_mezclan(self):
        otro = self.crear_proyecto('Ciudadela')
        self.crear_empleado('200', 'Beto', ubicacion='Ciudadela')
        self.abrir(self.guayabal, F1)
        self.paso1(self.guayabal, F1, {'100': 'asistencia_normal'})
        self.abrir(otro, F1)
        self.paso1(otro, F1, {'200': 'vacaciones'})

        self.assertEqual(self.borrador(self.guayabal, F1).obtener('paso1'), {'100': 'asistencia_normal'})
        self.assertEqual(self.borrador(otro, F1).obtener('paso1'), {'200': 'vacaciones'})

    def test_lo_abandonado_en_una_fecha_no_se_guarda_en_otra(self):
        """El caso del error: comidas, comentario y horas de F1 (abandonado) no deben llegar al guardar F2."""
        self.abrir(self.guayabal, F1)
        self.paso1(self.guayabal, F1, {'100': 'asistencia_normal'})
        self.paso2(self.guayabal, F1, {'100': '06:00 AM'})
        self.herramienta(self.guayabal, F1, 'comidas', {'comida__100__almuerzo': '12:00-12:20'})
        self.herramienta(self.guayabal, F1, 'comentarios', {'comentario_100': 'Comentario de F1'})

        # Se abandona F1 y se registra F2 completo con la misma persona
        self.abrir(self.guayabal, F2)
        self.paso1(self.guayabal, F2, {'100': 'asistencia_normal'})
        self.paso2(self.guayabal, F2, {'100': '07:00 AM'})
        self.paso3(self.guayabal, F2, {'100': '04:30 PM'})
        self.paso4(self.guayabal, F2, {'100': 'Mampostería'})
        respuesta = self.client.post(self.url('paso_5_vista_previa', self.guayabal, F2), {
            'final_novedad_100': 'asistencia_normal', 'final_entrada_100': '07:00',
            'final_salida_100': '16:30', 'final_actividad_100': 'Mampostería',
        })

        self.assertEqual(respuesta.status_code, 302)
        registro = RegistroEntradaSalida.objects.get(maestro__fecha=F2)
        self.assertIsNone(registro.comentario)
        self.assertFalse(RegistroComida.objects.filter(registro=registro).exists())
        self.assertEqual(registro.horas_comida, 1)                                  # la habitual, no la de F1
        # F1 sigue intacto para retomarlo, y F2 ya no está en la sesión
        f1 = self.borrador(self.guayabal, F1)
        self.assertEqual(f1.obtener('comidas'), {'100': {'almuerzo': '12:00-12:20'}})
        self.assertEqual(f1.obtener('paso2'), {'100': '06:00 AM'})
        self.assertNotIn(f"{PREFIJO}{self.guayabal.pk}:{F2.isoformat()}", self.client.session.keys())

    def test_la_misma_fecha_se_retoma_con_lo_que_se_dejo(self):
        self.abrir(self.guayabal, F1)
        self.paso1(self.guayabal, F1, {'100': 'asistencia_normal'})
        self.assertEqual(self.asignaciones_en_pantalla(self.guayabal, F1), {'100': 'asistencia_normal'})


class SesionViejaTests(BaseSesion):

    def test_borrador_vencido_y_recreado_no_trae_los_datos_viejos(self):
        self.abrir(self.guayabal, F1)
        self.paso1(self.guayabal, F1, {'100': 'asistencia_normal'})
        MaestroAsistencia.objects.filter(fecha=F1).delete()        # venció (limpiar_borradores_vencidos) o se borró

        self.assertEqual(self.asignaciones_en_pantalla(self.guayabal, F1), {})

    def test_al_abrir_el_paso_1_se_purgan_los_registros_sin_borrador(self):
        self.abrir(self.guayabal, F1)
        self.paso1(self.guayabal, F1, {'100': 'asistencia_normal'})
        MaestroAsistencia.objects.filter(fecha=F1).delete()
        self.abrir(self.guayabal, F2)

        self.assertNotIn(f"{PREFIJO}{self.guayabal.pk}:{F1.isoformat()}", self.client.session.keys())

    def test_las_claves_globales_viejas_se_ignoran_y_se_borran(self):
        sesion = self.client.session
        sesion['datos_paso1'] = {'100': 'asistencia_normal'}
        sesion['datos_comidas'] = {'100': {'almuerzo': '12:00-12:20'}}
        sesion['fecha_asistencia'] = F1.isoformat()
        sesion.save()

        # Sin datos propios de F1, el paso 2 devuelve al paso 1 (no usa los globales)
        respuesta = self.client.get(self.url('paso_2_hora_inicio', self.guayabal, F1))
        self.assertRedirects(respuesta, self.url('paso_1_novedades', self.guayabal, F1), fetch_redirect_response=False)
        self.assertEqual(self.asignaciones_en_pantalla(self.guayabal, F1), {})
        for clave in ('datos_paso1', 'datos_comidas', 'fecha_asistencia'):
            self.assertNotIn(clave, self.client.session.keys())

    def test_sin_fecha_en_la_url_vuelve_a_las_carpetas(self):
        self.abrir(self.guayabal, F1)
        self.paso1(self.guayabal, F1, {'100': 'asistencia_normal'})
        for nombre in ('paso_2_hora_inicio', 'paso_3_hora_salida', 'paso_4_actividades', 'paso_5_vista_previa'):
            with self.subTest(paso=nombre):
                respuesta = self.client.get(reverse(nombre, args=[self.guayabal.pk]))
                self.assertRedirects(respuesta, reverse('registro_anios', args=[self.guayabal.pk]),
                                     fetch_redirect_response=False)
