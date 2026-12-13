"""Ítem 1 · La asistencia guardada nunca se pierde: PROTECT en empleado y proyecto, admin de solo lectura,
y los informes muestran también a los inactivos.
"""
from datetime import date

from django.contrib import admin
from django.contrib.messages import get_messages
from django.db.models import ProtectedError
from django.test import RequestFactory
from django.urls import reverse

from medicion_rendimiento.models import ConsumoAlimento, MedicionCuadrilla
from personal.models import Empleado
from proyectos.models import Proyecto
from registro_asistencia.models import MaestroAsistencia
from registro_asistencia.views import filas_del_informe

from .base import BaseConBD


class EliminarProyectoTests(BaseConBD):

    def setUp(self):
        super().setUp()
        self.iniciar_sesion_admin()
        self.proyecto = self.crear_proyecto()
        self.ana = self.crear_empleado('100', 'Ana')
        self.url = reverse('eliminar_proyecto', args=[self.proyecto.pk])

    def test_con_solo_borradores_se_elimina(self):
        MaestroAsistencia.objects.create(proyecto=self.proyecto, fecha=date(2026, 12, 10), estado='Borrador')
        respuesta = self.client.post(self.url)

        self.assertRedirects(respuesta, reverse('proyectos'), fetch_redirect_response=False)
        self.assertFalse(Proyecto.objects.filter(pk=self.proyecto.pk).exists())
        self.assertFalse(MaestroAsistencia.objects.exists())

    def test_con_asistencia_guardada_no_se_elimina_ni_se_borran_sus_borradores(self):
        self.registrar_dia(self.proyecto, date(2026, 10, 5), {self.ana: 'Asistencia'})
        MaestroAsistencia.objects.create(proyecto=self.proyecto, fecha=date(2026, 12, 10), estado='Borrador')
        respuesta = self.client.post(self.url)

        self.assertTrue(Proyecto.objects.filter(pk=self.proyecto.pk).exists())
        self.assertEqual(MaestroAsistencia.objects.filter(estado='Borrador').count(), 1)    # se deshizo todo
        textos = [str(m) for m in get_messages(respuesta.wsgi_request)]
        self.assertTrue(any('tiene asistencia registrada' in t for t in textos), textos)

    def test_borrar_el_proyecto_directo_tambien_esta_protegido(self):
        self.registrar_dia(self.proyecto, date(2026, 10, 5), {self.ana: 'Asistencia'})
        with self.assertRaises(ProtectedError):
            self.proyecto.delete()


class EmpleadoProtegidoTests(BaseConBD):

    def setUp(self):
        super().setUp()
        self.proyecto = self.crear_proyecto()
        self.ana = self.crear_empleado('100', 'Ana')

    def test_empleado_con_asistencia_no_se_puede_borrar(self):
        self.registrar_dia(self.proyecto, date(2026, 10, 5), {self.ana: 'Asistencia'})
        with self.assertRaises(ProtectedError):
            self.ana.delete()

    def test_empleado_con_consumo_de_alimento_no_se_puede_borrar(self):
        medicion = MedicionCuadrilla.objects.create(proyecto=self.proyecto, cuadrilla='1', actividad='Mampostería')
        ConsumoAlimento.objects.create(medicion=medicion, empleado=self.ana, almuerzo=True)
        with self.assertRaises(ProtectedError):
            self.ana.delete()

    def test_el_informe_de_una_quincena_pasada_incluye_al_inactivo(self):
        self.registrar_dia(self.proyecto, date(2026, 10, 5), {self.ana: 'Asistencia'})
        self.registrar_dia(self.proyecto, date(2026, 10, 7), {self.ana: 'Retiro'})
        Empleado.objects.filter(pk='100').update(activo=False, fecha_retiro=date(2026, 10, 7))

        filas, _ = filas_del_informe(self.proyecto, date(2026, 10, 1), date(2026, 10, 15))
        self.assertEqual([f['empleado'].cedula for f in filas], ['100'])
        self.assertEqual(filas[0]['fecha_retiro'], date(2026, 10, 7))


class AdminEmpleadoSoloLecturaTests(BaseConBD):

    def setUp(self):
        super().setUp()
        self.usuario = self.iniciar_sesion_admin()
        self.ana = self.crear_empleado('100', 'Ana')

    def test_el_listado_abre(self):
        respuesta = self.client.get(reverse('admin:personal_empleado_changelist'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Ana')

    def test_no_se_puede_agregar_ni_borrar(self):
        self.assertEqual(self.client.get(reverse('admin:personal_empleado_add')).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin:personal_empleado_delete', args=['100'])).status_code, 403)

    def test_no_se_puede_cambiar(self):
        modelo_admin = admin.site._registry[Empleado]
        peticion = RequestFactory().get('/')
        peticion.user = self.usuario
        self.assertFalse(modelo_admin.has_add_permission(peticion))
        self.assertFalse(modelo_admin.has_change_permission(peticion, self.ana))
        self.assertFalse(modelo_admin.has_delete_permission(peticion, self.ana))

        # Un POST al formulario de cambio no modifica nada (vista de solo lectura)
        self.client.post(reverse('admin:personal_empleado_change', args=['100']), {'nombre_completo': 'Otro'})
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.nombre_completo, 'Ana')
