from django.contrib import admin
from .models import RegistroEntradaSalida, MaestroAsistencia, Festivo, AnioFestivos


class SoloLecturaAdmin(admin.ModelAdmin):
    """Solo consulta: la asistencia se crea, cambia y borra desde el módulo, que valida los datos y recalcula
    el estado del empleado (servicios/estado_empleado.py). Desde el admin se saltaría todo eso."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False      # se puede abrir y ver, pero ningún campo es editable

    def has_delete_permission(self, request, obj=None):
        return False      # sin botón «Eliminar» ni acción «Eliminar seleccionados»


@admin.register(MaestroAsistencia)
class MaestroAsistenciaAdmin(SoloLecturaAdmin):
    list_display = ('proyecto', 'fecha', 'estado', 'usuario_creador', 'creado_en')
    list_filter = ('estado', 'proyecto')
    date_hierarchy = 'fecha'


@admin.register(RegistroEntradaSalida)
class RegistroEntradaSalidaAdmin(SoloLecturaAdmin):
    list_display = ('empleado', 'maestro', 'novedad', 'hora_inicio', 'hora_fin', 'actividad')
    list_filter = ('novedad',)
    search_fields = ('empleado__cedula', 'empleado__nombre_completo')
    list_select_related = ('empleado', 'maestro__proyecto')


admin.site.register(Festivo)
admin.site.register(AnioFestivos)
