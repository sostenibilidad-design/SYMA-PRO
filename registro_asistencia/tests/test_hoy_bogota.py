"""Ítem 3 · «Hoy» en hora de Bogotá: a las 8 p. m. del 15/12 en Bogotá ya es 16/12 a la 1 a. m. en UTC.

timezone.now() devuelve UTC (USE_TZ=True): timezone.now().date() daba «mañana» desde las 7 p. m.
"""
import io
from contextlib import redirect_stdout
from datetime import date, datetime, timezone as tz
from unittest.mock import patch

from medicion_rendimiento.models import MedicionCuadrilla
from medicion_rendimiento.tasks import alerta_recordatorio_usuario
from usuario.models import Usuario

from .base import BaseConBD

OCHO_PM_BOGOTA = datetime(2026, 12, 16, 1, 0, tzinfo=tz.utc)     # 15/12/2026 8:00 p. m. en Bogotá
HOY_BOGOTA = date(2026, 12, 15)


class AlertaPendientesTests(BaseConBD):

    def test_a_las_8_pm_la_alerta_encuentra_las_mediciones_abiertas_de_hoy(self):
        usuario = Usuario.objects.create_user(correo='lider@prueba.com', password='x', nombre_completo='Líder')
        medicion = MedicionCuadrilla.objects.create(proyecto=self.crear_proyecto(), cuadrilla='1',
                                                    actividad='Mampostería', usuario=usuario)
        MedicionCuadrilla.objects.filter(pk=medicion.pk).update(fecha=HOY_BOGOTA, hora_fin=None)

        # close_old_connections cerraría la conexión de la transacción del test
        with patch('django.utils.timezone.now', return_value=OCHO_PM_BOGOTA), \
                patch('medicion_rendimiento.tasks.close_old_connections'), \
                patch('medicion_rendimiento.tasks.send_mail') as enviar, redirect_stdout(io.StringIO()):
            alerta_recordatorio_usuario()

        enviar.assert_called_once()
        self.assertEqual(enviar.call_args.args[3], ['lider@prueba.com'])
