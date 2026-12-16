"""Sincronización Drive → MySQL compartida por el calendario del registro, el cron `drive` y la consulta en vivo del
formulario.

Cada quincena tiene su archivo en Drive y su fila en SincronizacionDrive: el intervalo y el modifiedTime van por
quincena, así dos personas registrando quincenas distintas no se obligan a descargar en cada consulta. Una sola
sincronización a la vez (candado de MySQL, sirve entre instancias de Cloud Run).

- Quincena actual (la de hoy en Bogotá): sincronización completa (crea, actualiza, concilia con «Cargos», actividades).
- Otra quincena (pasada o futura): solo se crean los empleados que no existen. Límite conocido: como no se concilia,
  quitar a alguien del archivo de una quincena pasada no lo oculta del registro.
"""
import logging
from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from core.candados import CandadoOcupado, candado_mysql
from .google_drive_utils import determine_quincena, fetch_and_store_empleados, ubicar_archivo_quincena
from .models import SincronizacionDrive

logger = logging.getLogger(__name__)

INTERVALO = timedelta(seconds=60)
CANDADO = 'syma:drive'
ESPERA_FORZADA = 20     # segundos que espera el candado cuando se fuerza (calendario y cron)

# Resultados de sincronizar_si_toca
SINCRONIZADO = 'sincronizado'   # se descargó el archivo y se actualizó la BD
SIN_CAMBIOS = 'sin_cambios'     # Drive no cambió desde la última sincronización de esa quincena
RECIENTE = 'reciente'           # hubo un intento de esa quincena hace menos de INTERVALO
OCUPADO = 'ocupado'             # otra sincronización está corriendo


def quincena_de(fecha):
    return f"{fecha:%Y-%m}-{determine_quincena(fecha)}"


def es_quincena_actual(fecha):
    return quincena_de(fecha) == quincena_de(timezone.localdate())


def estado_sincronizacion(fecha=None):
    """Fila de SincronizacionDrive de la quincena de `fecha` (por defecto, hoy en Bogotá)."""
    return SincronizacionDrive.objects.get_or_create(quincena=quincena_de(fecha or timezone.localdate()))[0]


def version_de(estado):
    """Versión que ve el navegador: con el id de la fila, una fila nueva nunca coincide con una versión anterior."""
    return f"{estado.pk}.{estado.version}"


def sincronizar_si_toca(fecha=None, forzar=False):
    """Sincroniza el archivo de la quincena de `fecha` si toca; devuelve SINCRONIZADO, SIN_CAMBIOS, RECIENTE u OCUPADO.

    Con `forzar` (calendario y cron) no mira el intervalo ni el modifiedTime, y espera el candado hasta ESPERA_FORZADA
    segundos. Si Drive falla, guarda el error en `ultimo_error` y vuelve a lanzar la excepción; el intento cuenta para
    el intervalo (no se insiste) y `ultima_exitosa` no cambia.
    """
    fecha = fecha or timezone.localdate()
    try:
        with candado_mysql(CANDADO, espera=ESPERA_FORZADA if forzar else 0):
            estado = estado_sincronizacion(fecha)
            ahora = timezone.now()
            if not forzar and estado.ultimo_intento and ahora - estado.ultimo_intento < INTERVALO:
                return RECIENTE
            estado.ultimo_intento = ahora
            estado.save(update_fields=['ultimo_intento'])
            try:
                service, file_meta = ubicar_archivo_quincena(fecha=fecha)
                revision = f"{file_meta['id']}:{file_meta.get('modifiedTime', '')}"
                if not forzar and revision == estado.ultima_revision_drive:
                    resultado = SIN_CAMBIOS
                else:
                    fetch_and_store_empleados(archivo=(service, file_meta), solo_crear=not es_quincena_actual(fecha))
                    estado.ultima_revision_drive = revision
                    estado.version = F('version') + 1
                    resultado = SINCRONIZADO
            except Exception as error:
                estado.ultimo_error = str(error)[:1000]
                estado.save(update_fields=['ultimo_error'])
                raise
            estado.ultimo_error = ''
            estado.ultima_exitosa = ahora
            estado.save(update_fields=['ultima_revision_drive', 'version', 'ultimo_error', 'ultima_exitosa'])
            return resultado
    except CandadoOcupado:
        logger.info("Sincronización con Drive omitida: otra está en curso")
        return OCUPADO
