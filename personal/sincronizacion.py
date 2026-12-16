"""Sincronización Drive → MySQL compartida por el botón del registro, el cron `drive` y la consulta en vivo del formulario.

Una sola a la vez (candado de MySQL, sirve entre instancias de Cloud Run) y, salvo que se fuerce, como máximo una consulta
a Drive cada INTERVALO; antes de descargar se compara el modifiedTime del archivo de la quincena con el ya sincronizado.
"""
import logging
from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from core.candados import CandadoOcupado, candado_mysql
from .google_drive_utils import fetch_and_store_empleados, ubicar_archivo_quincena
from .models import SincronizacionDrive

logger = logging.getLogger(__name__)

INTERVALO = timedelta(seconds=60)
CANDADO = 'syma:drive'

# Resultados de sincronizar_si_toca
SINCRONIZADO = 'sincronizado'   # se descargó el archivo y se actualizó la BD
SIN_CAMBIOS = 'sin_cambios'     # Drive no cambió desde la última sincronización
RECIENTE = 'reciente'           # hubo un intento hace menos de INTERVALO
OCUPADO = 'ocupado'             # otra sincronización está corriendo


def estado_sincronizacion():
    return SincronizacionDrive.objects.get_or_create(pk=1)[0]


def sincronizar_si_toca(forzar=False):
    """Sincroniza si toca y devuelve SINCRONIZADO, SIN_CAMBIOS, RECIENTE u OCUPADO.

    Con `forzar` (botón y cron) no mira el intervalo ni el modifiedTime, pero respeta el candado. Si Drive falla, guarda
    el error en `ultimo_error` y vuelve a lanzar la excepción; el intento cuenta para el intervalo, así no se insiste.
    """
    try:
        with candado_mysql(CANDADO):
            estado = estado_sincronizacion()
            ahora = timezone.now()
            if not forzar and estado.ultimo_intento and ahora - estado.ultimo_intento < INTERVALO:
                return RECIENTE
            estado.ultimo_intento = ahora
            estado.save(update_fields=['ultimo_intento'])
            try:
                service, file_meta = ubicar_archivo_quincena()
                revision = f"{file_meta['id']}:{file_meta.get('modifiedTime', '')}"
                if not forzar and revision == estado.ultima_revision_drive:
                    resultado = SIN_CAMBIOS
                else:
                    fetch_and_store_empleados(archivo=(service, file_meta))
                    estado.ultima_revision_drive = revision
                    estado.version = F('version') + 1
                    resultado = SINCRONIZADO
            except Exception as error:
                estado.ultimo_error = str(error)[:1000]
                estado.save(update_fields=['ultimo_error'])
                raise
            estado.ultimo_error = ''
            estado.save(update_fields=['ultima_revision_drive', 'version', 'ultimo_error'])
            return resultado
    except CandadoOcupado:
        logger.info("Sincronización con Drive omitida: otra está en curso")
        return OCUPADO
