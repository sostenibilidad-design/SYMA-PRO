"""Concilia el estado de los empleados con la hoja «Cargos» de Drive.

«Cargos» solo administra el personal; el retiro solo existe si hay una novedad «Retiro» en el registro de asistencia.
Flujo normal: primero se registra el Retiro en SYMA y después gerencia quita a la persona de «Cargos».
"""
import logging
from registro_asistencia.servicios.estado_empleado import aplicar_regla_de_ausentes
from .models import Empleado

logger = logging.getLogger(__name__)


def conciliar_con_cargos(cedulas_en_cargos, hoy):
    """Aplica las reglas a quien ya no está en «Cargos» y a quien vuelve. Devuelve {'inactivados': n, 'reactivados': n}.

    - Ya no está y tiene Retiro vigente → inactivo, con la fecha de esa novedad.
    - Ya no está y NO tiene Retiro → sigue activo; queda en el aviso «falta en Cargos sin retiro» desde hoy.
    - Vuelve a estar → sale del aviso; si estaba inactivo se reactiva (fecha de reactivación = hoy) y queda en el log.
      La novedad «Retiro» no se toca.
    """
    cedulas = set(cedulas_en_cargos)
    reactivados = 0

    for emp in Empleado.objects.filter(cedula__in=cedulas).exclude(activo=True, falta_en_cargos_desde__isnull=True):
        if not emp.activo:
            emp.fecha_reactivacion = hoy
            emp.fecha_retiro = None
            reactivados += 1
            logger.info("Empleado %s reactivado: volvió a aparecer en Cargos el %s", emp.cedula, hoy)
        emp.activo = True
        emp.falta_en_cargos_desde = None
        emp.save(update_fields=['activo', 'fecha_retiro', 'fecha_reactivacion', 'falta_en_cargos_desde'])

    # Quien no está: la regla de ausentes (la misma que usan las vistas de asistencia al guardar o borrar)
    inactivados = aplicar_regla_de_ausentes(Empleado.objects.exclude(cedula__in=cedulas), hoy)

    return {'inactivados': inactivados, 'reactivados': reactivados}
