from django.shortcuts import render, redirect
from django.shortcuts import get_object_or_404
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import ProtectedError
from registro_asistencia.servicios.borradores import borrar_borradores_del_proyecto
from .models import Proyecto
from .forms import ProyectoForm
from usuario.decoradores import permiso_requerido

@permiso_requerido('proyectos', 'proyectos', 'ver')
def proyectos(request):
    # Traemos todos los proyectos, los más recientes primero
    lista_proyectos = Proyecto.objects.all().order_by('-id_proyectos')
    return render(request, 'proyectos/proyectos.html', {'proyectos': lista_proyectos})

@permiso_requerido('proyectos', 'proyectos', 'registrar')
def formulario_proyectos(request):
    if request.method == 'POST':
        form = ProyectoForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()

            messages.success(request, "Proyecto creado exitosamente.")
            return redirect('proyectos')
        
        else:
            messages.error(request, "Por favor revisa los datos del formulario.")
            return render(request, 'proyectos/formulario_proyectos.html', {'form': form})
    else:
        form = ProyectoForm()
    
    return render(request, 'proyectos/formulario_proyectos.html', {'form': form})

@permiso_requerido('proyectos', 'proyectos', 'eliminar')
@require_POST
def eliminar_proyecto(request, id_proyecto):
    proyecto = get_object_or_404(Proyecto, id_proyectos=id_proyecto)
    try:
        with transaction.atomic():      # si no se puede borrar, los borradores tampoco se borran
            borrar_borradores_del_proyecto(proyecto)
            proyecto.delete()
    except ProtectedError:
        # La asistencia guardada protege al proyecto (on_delete=PROTECT)
        messages.error(request, f"No se puede eliminar el proyecto «{proyecto.nombre}»: tiene asistencia registrada.")
        return redirect('proyectos')
    messages.success(request, "Proyecto eliminado correctamente.")
    return redirect('proyectos')