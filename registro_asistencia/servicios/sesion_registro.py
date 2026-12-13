"""Borrador del asistente de registro (pasos 1-5 y herramientas opcionales) guardado en la sesión.

Cada registro (proyecto + fecha) tiene su propia entrada en la sesión, así que abandonar un registro y abrir otro
(otra fecha, otro proyecto u otra pestaña) no mezcla sus datos. La entrada recuerda el id de su MaestroAsistencia
en Borrador: si ese borrador ya no existe (venció a las 24 h, se borró o el día ya se guardó), los datos se descartan.

Datos que guarda: paso1..paso4, comidas, multiples, comentarios e historicas (los mismos de antes, sin el prefijo datos_).
"""
from datetime import datetime

from registro_asistencia.models import MaestroAsistencia

PREFIJO = 'registro:'

# Claves globales de antes de este cambio: se ignoran y se borran (sesiones abiertas al desplegar)
CLAVES_VIEJAS = ('datos_paso1', 'datos_paso2', 'datos_paso3', 'datos_paso4', 'datos_comidas', 'datos_multiples',
                'datos_comentarios', 'datos_historicas', 'fecha_asistencia')


def _id_del_borrador(id_proyecto, fecha):
    return (MaestroAsistencia.objects.filter(proyecto_id=id_proyecto, fecha=fecha, estado='Borrador')
            .values_list('id', flat=True).first())


class BorradorSesion:
    """Datos en curso de un registro (proyecto + fecha). `fecha` es 'AAAA-MM-DD' ya validada."""

    def __init__(self, session, id_proyecto, fecha):
        self.session = session
        fecha = datetime.strptime(fecha, "%Y-%m-%d").date().isoformat()   # '2026-1-5' y '2026-01-05' son el mismo
        self.clave = f"{PREFIJO}{int(id_proyecto)}:{fecha}"
        maestro = _id_del_borrador(id_proyecto, fecha)
        entrada = session.get(self.clave)
        if not isinstance(entrada, dict) or entrada.get('maestro') != maestro:
            entrada = {'maestro': maestro, 'datos': {}}     # sin borrador vigente no hay datos que conservar
        self._entrada = entrada

    def obtener(self, nombre, defecto=None):
        return self._entrada['datos'].get(nombre, {} if defecto is None else defecto)

    def guardar(self, nombre, valor):
        self._entrada['datos'][nombre] = valor
        self.session[self.clave] = self._entrada
        self.session.modified = True

    def limpiar(self):
        self.session.pop(self.clave, None)


def purgar_sesion(session):
    """Borra de la sesión los registros cuyo borrador ya no existe y las claves globales viejas."""
    for clave in CLAVES_VIEJAS:
        session.pop(clave, None)
    entradas = {clave: entrada for clave, entrada in session.items() if clave.startswith(PREFIJO)}
    if not entradas:
        return
    vigentes = set(MaestroAsistencia.objects.filter(
        id__in=[e.get('maestro') for e in entradas.values() if isinstance(e, dict)], estado='Borrador',
    ).values_list('id', flat=True))
    for clave, entrada in entradas.items():
        if not isinstance(entrada, dict) or entrada.get('maestro') not in vigentes:
            session.pop(clave, None)
