"""Estado guardado del empleado (activo, fecha de retiro, aviso «falta en Cargos») según su novedad «Retiro».

Única regla para quien NO está en «Cargos». La usan la sincronización (personal/retiros.py) y toda vía que crea,
cambia o borra asistencia (paso 5, actualizar registro, eliminar días, fecha de ingreso): así Personal se actualiza
en el momento, sin esperar a la siguiente sincronización.
"""
import logging

from personal.models import Empleado
from registro_asistencia.servicios.disponibilidad import con_fecha_de_retiro

logger = logging.getLogger(__name__)


def aplicar_regla_de_ausentes(empleados, hoy):
    """Aplica la regla a `empleados` (queryset), que NO están en «Cargos». Devuelve cuántos quedaron inactivos.

    - Con Retiro vigente → inactivo, con la fecha de esa novedad; sale del aviso.
    - Sin Retiro vigente → activo, sin fecha de retiro; queda en el aviso (desde la fecha que tenía o desde hoy).
    """
    inactivados = 0
    for emp in con_fecha_de_retiro(empleados):
        if emp.fecha_retiro_vigente:
            if emp.activo or emp.fecha_retiro != emp.fecha_retiro_vigente or emp.falta_en_cargos_desde:
                if emp.activo:
                    inactivados += 1
                    logger.info("Empleado %s inactivado: no está en Cargos y tiene Retiro del %s",
                                emp.cedula, emp.fecha_retiro_vigente)
                emp.activo = False
                emp.fecha_retiro = emp.fecha_retiro_vigente
                emp.falta_en_cargos_desde = None
                emp.save(update_fields=['activo', 'fecha_retiro', 'falta_en_cargos_desde'])
        elif not emp.activo or emp.falta_en_cargos_desde is None:
            # Sin retiro no se inactiva (si estaba inactivo es porque su Retiro se quitó): sigue activo y se avisa
            if not emp.activo:
                logger.info("Empleado %s vuelve a activo: su Retiro ya no existe", emp.cedula)
            emp.activo = True
            emp.fecha_retiro = None
            emp.falta_en_cargos_desde = emp.falta_en_cargos_desde or hoy
            emp.save(update_fields=['activo', 'fecha_retiro', 'falta_en_cargos_desde'])
    return inactivados


def recalcular_estado(cedulas, hoy):
    """Recalcula el estado de esas cédulas después de crear, cambiar o borrar asistencia.

    Solo toca a quien NO está en «Cargos» según la última sincronización (inactivo o con aviso de faltante).
    A quien sí está no lo toca: sigue activo hasta que gerencia lo quite de la hoja (el Retiro ya lo oculta
    para elegir desde el día siguiente; ver disponibilidad.py).
    """
    ausentes = Empleado.objects.filter(cedula__in=set(cedulas)).exclude(activo=True, falta_en_cargos_desde__isnull=True)
    aplicar_regla_de_ausentes(ausentes, hoy)
