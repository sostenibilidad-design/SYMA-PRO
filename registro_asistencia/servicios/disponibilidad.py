"""Disponibilidad de empleados según la novedad «Retiro».

La hoja «Cargos» de Drive no retira a nadie: solo administra el personal. Lo usan el registro de asistencia,
la medición de rendimiento, la creación de usuarios y la sincronización con «Cargos» (personal/retiros.py).
Nunca se usa en informes ni históricos: ahí se muestran todos los empleados.
"""
from django.db.models import Exists, F, OuterRef, Subquery

from personal.models import Empleado
from registro_asistencia.liquidacion import RETIRO
from registro_asistencia.models import RegistroEntradaSalida


def _retiro_vigente(antes_de=None):
    """Subconsulta de los retiros del empleado guardados y NO anulados por una reactivación.

    Un retiro en la fecha R queda anulado si el empleado se reactivó en una fecha X > R. Con `antes_de`=F solo cuentan
    los retiros con R < F, y la reactivación solo los anula si X <= F (en F ya había vuelto).
    """
    retiros = RegistroEntradaSalida.objects.filter(
        empleado=OuterRef('pk'), novedad=RETIRO, maestro__estado='Completado')
    anulado = {'empleado__fecha_reactivacion__gt': F('maestro__fecha')}
    if antes_de is not None:
        retiros = retiros.filter(maestro__fecha__lt=antes_de)
        anulado['empleado__fecha_reactivacion__lte'] = antes_de
    return retiros.exclude(**anulado)


def empleados_disponibles_en(fecha, empleados=None):
    """
    No aparece quien tiene un retiro vigente anterior a `fecha`. El mismo día del retiro sí aparece, para poder
    registrarle la novedad.
    """
    empleados = Empleado.objects.all() if empleados is None else empleados
    return empleados.exclude(Exists(_retiro_vigente(antes_de=fecha)))


def faltantes_sin_retiro():
    """Personas que faltan en «Cargos» sin un retiro registrado (el aviso de la lista de Personal)."""
    return (Empleado.objects.filter(falta_en_cargos_desde__isnull=False)
            .exclude(Exists(_retiro_vigente())).order_by('nombre_completo'))


def con_fecha_de_retiro(empleados):
    """Anota `fecha_retiro_vigente`: la fecha de su último retiro vigente, o None si no tiene."""
    ultimo = _retiro_vigente().order_by('-maestro__fecha').values('maestro__fecha')[:1]
    return empleados.annotate(fecha_retiro_vigente=Subquery(ultimo))
