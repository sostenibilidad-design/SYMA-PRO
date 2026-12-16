"""Candados con GET_LOCK de MySQL: los guarda el servidor de base de datos, así que sirven entre procesos e instancias
de Cloud Run sin depender de Redis."""
from contextlib import contextmanager

from django.db import connection


class CandadoOcupado(Exception):
    """Otra conexión ya tiene el candado."""


@contextmanager
def candado_mysql(nombre, espera=0):
    """Toma el candado `nombre` con la misma conexión de Django; si otra lo tiene, espera hasta `espera` segundos
    (por defecto no espera).

    Lanza CandadoOcupado si otra conexión lo tiene. Se libera al salir, aunque haya error; si la conexión se cierra
    antes, MySQL lo libera solo.
    """
    with connection.cursor() as cursor:
        cursor.execute('SELECT GET_LOCK(%s, %s)', [nombre, espera])
        obtenido = cursor.fetchone()[0]
    if obtenido != 1:
        raise CandadoOcupado(nombre)
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute('SELECT RELEASE_LOCK(%s)', [nombre])
