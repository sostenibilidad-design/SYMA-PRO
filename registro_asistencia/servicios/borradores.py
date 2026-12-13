"""Borradores del registro: días abiertos en el paso 1 que todavía no tienen nada guardado.

Un Borrador nunca tiene asistencia: los registros de empleados solo se crean en el paso 5, en la misma transacción
que pasa el día a «Completado», o en días ya completados (fecha_ingreso.py).
"""
from registro_asistencia.models import MaestroAsistencia


def borrar_borradores_del_proyecto(proyecto):
    """Borra los días en Borrador del proyecto. Devuelve cuántos borró."""
    borrados, _ = MaestroAsistencia.objects.filter(proyecto=proyecto, estado='Borrador').delete()
    return borrados
