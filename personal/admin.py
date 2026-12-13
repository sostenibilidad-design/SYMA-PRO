from django.contrib import admin

from .models import Empleado


@admin.register(Empleado)
class EmpleadoAdmin(admin.ModelAdmin):
    """Solo consulta: «Cargos» es la fuente de los datos y el retiro solo sale de la novedad «Retiro»."""
    list_display = ('cedula', 'nombre_completo', 'cargo', 'ubicacion', 'activo', 'fecha_retiro',
                    'fecha_reactivacion', 'falta_en_cargos_desde')
    list_filter = ('activo', 'ubicacion')
    search_fields = ('cedula', 'nombre_completo')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False      # se puede abrir y ver, pero ningún campo es editable

    def has_delete_permission(self, request, obj=None):
        return False      # sin botón «Eliminar» ni acción «Eliminar seleccionados»
