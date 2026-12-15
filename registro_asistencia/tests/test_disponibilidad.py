"""Ítem 1 · Quién se puede elegir en una fecha: se oculta desde el día siguiente a su «Retiro» (salvo reactivación).

Se oculta solo donde se eligen empleados (paso 1, Medición, crear usuario); nunca en informes.
"""
import json
from datetime import date, timedelta

from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from medicion_rendimiento.forms import MedicionInicioForm
from medicion_rendimiento.models import HistorialCambiosCuadrilla, MedicionCuadrilla
from registro_asistencia.servicios.disponibilidad import (
    con_fecha_de_retiro, empleados_disponibles_en, faltantes_sin_retiro,
)
from registro_asistencia.servicios.sesion_registro import BorradorSesion

from .base import BaseConBD

RETIRO = date(2026, 10, 7)


class EmpleadosDisponiblesTests(BaseConBD):

    def setUp(self):
        super().setUp()
        self.proyecto = self.crear_proyecto()
        self.ana = self.crear_empleado('100', 'Ana')
        self.beto = self.crear_empleado('200', 'Beto')
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro'})

    def disponibles(self, fecha):
        return set(empleados_disponibles_en(fecha).values_list('cedula', flat=True))

    def test_antes_y_el_mismo_dia_del_retiro_aparece(self):
        self.assertEqual(self.disponibles(RETIRO - timedelta(days=1)), {'100', '200'})
        self.assertEqual(self.disponibles(RETIRO), {'100', '200'})

    def test_desde_el_dia_siguiente_al_retiro_no_aparece(self):
        self.assertEqual(self.disponibles(RETIRO + timedelta(days=1)), {'100'})

    def test_el_retiro_en_otro_proyecto_tambien_lo_oculta(self):
        otro = self.crear_proyecto('Ciudadela Andina')
        self.registrar_dia(otro, RETIRO, {self.ana: 'Retiro'})
        self.assertEqual(self.disponibles(RETIRO + timedelta(days=1)), set())

    def test_un_retiro_en_borrador_no_lo_oculta(self):
        self.registrar_dia(self.proyecto, date(2026, 10, 8), {self.ana: 'Retiro'}, estado='Borrador')
        self.assertIn('100', self.disponibles(date(2026, 10, 20)))

    def test_la_reactivacion_lo_vuelve_a_mostrar_desde_su_fecha(self):
        reactivacion = date(2026, 11, 3)
        self.beto.fecha_reactivacion = reactivacion
        self.beto.save()

        self.assertNotIn('200', self.disponibles(reactivacion - timedelta(days=1)))   # entre retiro y reactivación
        self.assertIn('200', self.disponibles(reactivacion))
        self.assertIn('200', self.disponibles(reactivacion + timedelta(days=30)))

    def test_respeta_el_queryset_que_recibe(self):
        solo_beto = empleados_disponibles_en(RETIRO, self.ana.__class__.objects.filter(cedula='200'))
        self.assertEqual(list(solo_beto), [self.beto])

    def test_con_fecha_de_retiro_anota_el_ultimo_retiro_vigente(self):
        segundo = date(2026, 11, 20)
        self.registrar_dia(self.proyecto, segundo, {self.beto: 'Retiro'})
        fechas = {e.cedula: e.fecha_retiro_vigente for e in con_fecha_de_retiro(self.ana.__class__.objects.all())}
        self.assertEqual(fechas, {'100': None, '200': segundo})

    def test_faltantes_sin_retiro_excluye_a_quien_tiene_retiro(self):
        hoy = date(2026, 12, 11)
        self.ana.falta_en_cargos_desde = hoy
        self.ana.save()
        self.beto.falta_en_cargos_desde = hoy
        self.beto.save()
        self.assertEqual(list(faltantes_sin_retiro()), [self.ana])


class Paso1NovedadesTests(BaseConBD):
    """Paso 1 del registro: la lista y el POST usan la misma regla."""

    def setUp(self):
        super().setUp()
        self.iniciar_sesion_admin()
        self.proyecto = self.crear_proyecto()
        self.ana = self.crear_empleado('100', 'Ana')
        self.beto = self.crear_empleado('200', 'Beto')
        self.registrar_dia(self.crear_proyecto('Otro'), RETIRO, {self.beto: 'Retiro'})
        self.url = reverse('paso_1_novedades', args=[self.proyecto.pk])

    def cedulas_en_pantalla(self, fecha):
        respuesta = self.client.get(self.url, {'fecha': fecha.isoformat()})
        self.assertEqual(respuesta.status_code, 200)
        return [e.cedula for e in respuesta.context['empleados']]

    def test_el_dia_del_retiro_en_otro_proyecto_no_aparece(self):
        """Ítem 5: el retiro quedó guardado ese día en «Otro», así que ese día ya está ocupado (el mismo día del
        retiro sí aparece si nadie lo ha registrado: lo cubre test_antes_y_el_mismo_dia_del_retiro_aparece)."""
        self.assertEqual(self.cedulas_en_pantalla(RETIRO), ['100'])

    def test_despues_del_retiro_no_aparece(self):
        self.assertEqual(self.cedulas_en_pantalla(RETIRO + timedelta(days=1)), ['100'])

    def test_el_post_ignora_a_un_retirado_aunque_llegue(self):
        fecha = (RETIRO + timedelta(days=1)).isoformat()
        self.client.get(self.url, {'fecha': fecha})            # abre el registro (crea su borrador)
        self.client.post(f"{self.url}?fecha={fecha}", {
            'empleados_confirmados[]': ['100', '200'],
            'novedad_100': 'asistencia_normal', 'novedad_200': 'asistencia_normal',
        })
        borrador = BorradorSesion(self.client.session, self.proyecto.pk, fecha)
        self.assertEqual(borrador.obtener('paso1'), {'100': 'asistencia_normal'})


class MedicionYUsuarioTests(BaseConBD):
    """Medición de rendimiento y creación de usuarios: retirado antes de la fecha → no se puede elegir."""

    def setUp(self):
        super().setUp()
        self.iniciar_sesion_admin()
        self.proyecto = self.crear_proyecto()
        self.ana = self.crear_empleado('100', 'Ana', cargo='Oficial')
        self.beto = self.crear_empleado('200', 'Beto Retirado', cargo='Ayudante')
        self.carla = self.crear_empleado('300', 'Carla Retirada', cargo='Ayudante')
        self.registrar_dia(self.proyecto, RETIRO, {self.beto: 'Retiro', self.carla: 'Retiro'})

    def crear_medicion(self, fecha, empleados):
        medicion = MedicionCuadrilla.objects.create(proyecto=self.proyecto, cuadrilla='1', actividad='Mampostería')
        MedicionCuadrilla.objects.filter(pk=medicion.pk).update(fecha=fecha)   # `fecha` es auto_now_add
        medicion.refresh_from_db()
        medicion.empleados.set(empleados)
        return medicion

    def test_formulario_de_medicion_no_ofrece_retirados(self):
        cedulas = set(MedicionInicioForm().fields['empleados'].queryset.values_list('cedula', flat=True))
        self.assertEqual(cedulas, {'100'})

    def test_actualizar_cuadrilla_abre_y_muestra_al_retirado_que_ya_estaba(self):
        """Beto ya estaba en la cuadrilla (se debe poder registrar su salida); Carla no estaba y no aparece."""
        medicion = self.crear_medicion(RETIRO + timedelta(days=5), [self.ana, self.beto])
        respuesta = self.client.get(reverse('actualizar_cuadrilla', args=[medicion.pk]))

        self.assertEqual(respuesta.status_code, 200)
        dentro = {e.cedula for e in respuesta.context['empleados_en_cuadrilla']}
        fuera = {e.cedula for e in respuesta.context['empleados_fuera_cuadrilla']}
        self.assertEqual(dentro, {'100', '200'})
        self.assertEqual(fuera, set())

    def test_actualizar_cuadrilla_antes_del_retiro_ofrece_a_todos(self):
        medicion = self.crear_medicion(RETIRO - timedelta(days=1), [self.ana])
        respuesta = self.client.get(reverse('actualizar_cuadrilla', args=[medicion.pk]))

        self.assertEqual(respuesta.status_code, 200)
        fuera = {e.cedula for e in respuesta.context['empleados_fuera_cuadrilla']}
        self.assertEqual(fuera, {'200', '300'})

    def test_actualizar_cuadrilla_rechaza_que_entre_un_retirado(self):
        medicion = self.crear_medicion(RETIRO + timedelta(days=5), [self.ana])
        cambios = [{'cedula': '300', 'tipo': 'entro', 'hora': '09:00'}]
        respuesta = self.client.post(reverse('actualizar_cuadrilla', args=[medicion.pk]),
                                     {'registro_cambios': json.dumps(cambios)})

        self.assertFalse(medicion.empleados.filter(cedula='300').exists())
        self.assertFalse(HistorialCambiosCuadrilla.objects.filter(medicion=medicion, quien_entro=self.carla).exists())
        textos = [str(m) for m in get_messages(respuesta.wsgi_request)]
        self.assertTrue(any('Carla Retirada' in t for t in textos), textos)

    def test_registrar_usuario_abre_y_no_ofrece_retirados(self):
        respuesta = self.client.get(reverse('registrar_usuario'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual({e.cedula for e in respuesta.context['empleados']}, {'100'})
        opciones = set(respuesta.context['form'].fields['empleado'].queryset.values_list('cedula', flat=True))
        self.assertEqual(opciones, {'100'})

    def test_hoy_es_la_fecha_de_bogota(self):
        """La medición y la creación de usuario filtran con timezone.localdate() (America/Bogota)."""
        self.assertEqual(str(timezone.get_current_timezone()), 'America/Bogota')
