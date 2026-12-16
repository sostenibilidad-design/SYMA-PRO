"""Ítem 1 · El estado del empleado (Personal) se recalcula en el momento en que se pone, quita o borra un «Retiro»,
por cualquier vía, sin esperar a la siguiente sincronización con «Cargos».

Regla: solo cambia a quien ya NO está en «Cargos» (inactivo o con aviso de faltante). Quien sigue en la hoja
no pasa a inactivo por el Retiro.
"""
import json
from datetime import date

from django.contrib import admin
from django.urls import reverse
from django.utils import timezone

from personal.models import Empleado
from registro_asistencia.models import MaestroAsistencia, RegistroEntradaSalida
from registro_asistencia.servicios.disponibilidad import faltantes_sin_retiro
from registro_asistencia.servicios.estado_empleado import recalcular_estado
from registro_asistencia.servicios.sesion_registro import BorradorSesion

from .base import BaseConBD

DIA = date(2026, 10, 7)
FALTA_DESDE = date(2026, 12, 1)


class BaseEstado(BaseConBD):

    def setUp(self):
        super().setUp()
        self.proyecto = self.crear_proyecto()
        # Ana ya no está en «Cargos» (aviso de faltante); Beto sigue en la hoja
        self.ana = self.crear_empleado('100', 'Ana', falta_en_cargos_desde=FALTA_DESDE)
        self.beto = self.crear_empleado('200', 'Beto')

    def estado(self, empleado):
        empleado.refresh_from_db()
        return empleado.activo, empleado.fecha_retiro, empleado.falta_en_cargos_desde

    def inactiva_con_retiro(self):
        return (False, DIA, None)


class RecalcularEstadoTests(BaseEstado):
    """El servicio solo."""

    def test_con_retiro_queda_inactivo_y_sale_del_aviso(self):
        self.registrar_dia(self.proyecto, DIA, {self.ana: 'Retiro'})
        recalcular_estado(['100'], date(2026, 12, 13))

        self.assertEqual(self.estado(self.ana), self.inactiva_con_retiro())
        self.assertEqual(list(faltantes_sin_retiro()), [])

    def test_sin_retiro_vuelve_a_activo_y_al_aviso_desde_hoy(self):
        Empleado.objects.filter(pk='100').update(activo=False, fecha_retiro=DIA, falta_en_cargos_desde=None)
        recalcular_estado(['100'], date(2026, 12, 13))

        self.assertEqual(self.estado(self.ana), (True, None, date(2026, 12, 13)))

    def test_quien_sigue_en_cargos_no_pasa_a_inactivo(self):
        self.registrar_dia(self.proyecto, DIA, {self.beto: 'Retiro'})
        recalcular_estado(['200'], date(2026, 12, 13))

        self.assertEqual(self.estado(self.beto), (True, None, None))

    def test_un_retiro_en_borrador_no_cuenta(self):
        self.registrar_dia(self.proyecto, DIA, {self.ana: 'Retiro'}, estado='Borrador')
        recalcular_estado(['100'], date(2026, 12, 13))

        self.assertEqual(self.estado(self.ana), (True, None, FALTA_DESDE))


class VistasRecalculanEstadoTests(BaseEstado):
    """Cada vía que crea, cambia o borra asistencia deja Personal al día (sin «Extraer Datos»)."""

    def setUp(self):
        super().setUp()
        self.iniciar_sesion_admin()

    def actualizar(self, registro, **campos):
        return self.client.post(reverse('actualizar_registro', args=[self.proyecto.pk, registro.pk]), campos)

    def test_poner_retiro_en_actualizar_registro(self):
        self.registrar_dia(self.proyecto, DIA, {self.ana: 'Asistencia'})
        registro = RegistroEntradaSalida.objects.get(empleado=self.ana)
        respuesta = self.actualizar(registro, novedad='Retiro')

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(self.estado(self.ana), self.inactiva_con_retiro())

    def test_quitar_retiro_en_actualizar_registro(self):
        self.registrar_dia(self.proyecto, DIA, {self.ana: 'Retiro'})
        recalcular_estado(['100'], date(2026, 12, 13))
        registro = RegistroEntradaSalida.objects.get(empleado=self.ana)
        respuesta = self.actualizar(registro, novedad='Asistencia', hora_inicio='07:00', hora_fin='16:30',
                                    actividad='Mampostería')

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        activo, fecha_retiro, falta_desde = self.estado(self.ana)
        self.assertEqual((activo, fecha_retiro), (True, None))
        self.assertEqual(falta_desde, timezone.localdate())          # vuelve al aviso
        self.assertEqual(list(faltantes_sin_retiro()), [self.ana])

    def test_borrar_el_dia_con_retiro(self):
        self.registrar_dia(self.proyecto, DIA, {self.ana: 'Retiro', self.beto: 'Asistencia'})
        recalcular_estado(['100'], date(2026, 12, 13))
        respuesta = self.client.post(reverse('eliminar_dias', args=[self.proyecto.pk]),
                                     json.dumps({'fechas': [DIA.isoformat()]}), content_type='application/json')

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertFalse(MaestroAsistencia.objects.exists())
        self.assertEqual(self.estado(self.ana)[:2], (True, None))
        self.assertEqual(self.estado(self.beto), (True, None, None))   # Beto, que sigue en Cargos, no cambia

    def test_guardar_el_dia_con_retiro_en_el_paso_5(self):
        # Con un registro previo: sin ninguno, quien falta en «Cargos» no aparece en el registro (regla a)
        self.registrar_dia(self.proyecto, date(2026, 10, 6), {self.ana: 'Asistencia'})
        MaestroAsistencia.objects.create(proyecto=self.proyecto, fecha=DIA, estado='Borrador')
        sesion = self.client.session
        BorradorSesion(sesion, self.proyecto.pk, DIA.isoformat()).guardar('paso1', {'100': 'retirado'})
        sesion.save()
        respuesta = self.client.post(f"{reverse('paso_5_vista_previa', args=[self.proyecto.pk])}?fecha={DIA}",
                                     {'final_novedad_100': 'retirado'})

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(MaestroAsistencia.objects.get(fecha=DIA).estado, 'Completado')
        self.assertEqual(self.estado(self.ana), self.inactiva_con_retiro())

    def test_borrar_el_retiro_al_cambiar_la_fecha_de_ingreso(self):
        """Empleado nuevo en la quincena 1 de noviembre: se le corre el ingreso y se borra el día del Retiro."""
        self.registrar_dia(self.proyecto, date(2026, 11, 4), {self.ana: 'Asistencia'})
        self.registrar_dia(self.proyecto, date(2026, 11, 5), {self.ana: 'Retiro'})
        self.registrar_dia(self.proyecto, date(2026, 11, 6), {self.ana: 'Asistencia'})
        recalcular_estado(['100'], date(2026, 12, 13))
        self.assertFalse(self.estado(self.ana)[0])

        url = reverse('fecha_ingreso_eliminar', args=[self.proyecto.pk, 2026, 11, 1, '100'])
        respuesta = self.client.post(url, json.dumps({'nueva': '2026-11-06', 'actual': '2026-11-04'}),
                                     content_type='application/json')

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertFalse(RegistroEntradaSalida.objects.filter(empleado=self.ana, novedad='Retiro').exists())
        self.assertEqual(self.estado(self.ana)[:2], (True, None))


class AdminAsistenciaSoloLecturaTests(BaseConBD):

    def setUp(self):
        super().setUp()
        self.iniciar_sesion_admin()
        proyecto = self.crear_proyecto()
        self.maestro = self.registrar_dia(proyecto, DIA, {self.crear_empleado('100', 'Ana'): 'Asistencia'})
        self.registro = RegistroEntradaSalida.objects.get()

    def test_maestro_y_registro_se_ven_pero_no_se_agregan_ni_borran(self):
        for modelo, objeto in (('maestroasistencia', self.maestro), ('registroentradasalida', self.registro)):
            with self.subTest(modelo=modelo):
                self.assertEqual(self.client.get(reverse(f'admin:registro_asistencia_{modelo}_changelist')).status_code, 200)
                self.assertEqual(self.client.get(reverse(f'admin:registro_asistencia_{modelo}_add')).status_code, 403)
                self.assertEqual(self.client.get(
                    reverse(f'admin:registro_asistencia_{modelo}_delete', args=[objeto.pk])).status_code, 403)

    def test_un_post_al_formulario_de_cambio_no_modifica_nada(self):
        self.client.post(reverse('admin:registro_asistencia_registroentradasalida_change', args=[self.registro.pk]),
                         {'novedad': 'Retiro'})
        self.registro.refresh_from_db()
        self.assertEqual(self.registro.novedad, 'Asistencia')
        self.assertFalse(admin.site._registry[RegistroEntradaSalida].has_change_permission(None))
