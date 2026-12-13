import logging

from django.shortcuts import render, redirect
from django.contrib import messages
from usuario.decoradores import permiso_requerido
from registro_asistencia.servicios.disponibilidad import faltantes_sin_retiro
from .google_drive_utils import fetch_and_store_empleados

from .models import Empleado
from .forms import Personalform

logger = logging.getLogger(__name__)


def datos_faltantes():
    """Personas que faltan en «Cargos» sin retiro, para la ventana de Avisos (va a JS con json_script)."""
    return [
        {'nombre': e.nombre_completo, 'cedula': e.cedula, 'desde': f"{e.falta_en_cargos_desde:%d/%m/%Y}"}
        for e in faltantes_sin_retiro()
    ]


@permiso_requerido('personal', 'personal', 'ver')
def personal(request):
    empleados = Empleado.objects.all().order_by('nombre_completo')
    # cantidad de filas vacías para mantener formato en tabla
    cantidad_filas_vacias = max (0, 20 - empleados.count())

    #contexto de los datos que se utilizan para filtrar o buscar en la barra
    contexto = {
        "empleados": empleados,
        "filas_vacias": range(cantidad_filas_vacias),
        "app_name": "personal",
        # Ventana de aviso al entrar, hasta que se registre su Retiro o vuelvan a aparecer en «Cargos»
        "faltantes": datos_faltantes(),
    }

    return render(request, 'personal/personal.html', contexto)

# --- NUEVA FUNCIÓN ---
@permiso_requerido('personal', 'personal', 'drive')
def sincronizar_personal(request):
    if request.method == 'POST':
        try:
            # La carpeta de Drive sale de settings.DRIVE_CARGOS_FOLDER_ID
            resultado = fetch_and_store_empleados()

            messages.success(request, f"Sincronización exitosa: {resultado}")
            # Los faltantes en «Cargos» los muestra la ventana de aviso de Personal al volver
        except Exception as e:
            logger.exception("Falló la sincronización de personal con Drive")
            messages.error(request, "Error al extraer datos de Drive. Revisa los registros del servidor.")

    return redirect('personal')
