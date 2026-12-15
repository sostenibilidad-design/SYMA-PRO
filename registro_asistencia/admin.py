from django.contrib import admin
from . import festivos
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


@admin.register(Festivo)
class FestivoAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'nombre', 'ajuste')
    list_filter = ('ajuste',)
    date_hierarchy = 'fecha'

    def save_model(self, request, obj, form, change):
        if not change and not obj.ajuste:
            obj.ajuste = Festivo.AGREGADO      # lo creado aquí es a mano: la próxima descarga no lo borra
        super().save_model(request, obj, form, change)
        festivos._memoria.clear()              # que el cambio cuente ya, sin esperar la hora de memoria

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        festivos._memoria.clear()

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        festivos._memoria.clear()


admin.site.register(AnioFestivos)
