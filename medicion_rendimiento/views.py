import json
import re
import calendar
import openpyxl
import io
import os
import threading

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from django.conf import settings
from django.shortcuts import render, redirect,  get_object_or_404
from django.contrib import messages
from django.contrib.auth import get_user_model
from datetime import datetime, date, timedelta, time
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN
from django.http import JsonResponse, HttpResponseRedirect,HttpResponse
from django.db.models import Avg, Count, Case, When, Value, IntegerField
from django.db.models.functions import Coalesce,  ExtractMonth
from django.core.paginator import Paginator

from .forms import MedicionInicioForm, MedicionFinForm, HistorialCambiosCuadrillaForm, ConfiguracionAlertaForm
from .models import MedicionCuadrilla, Cumplimiento, HistorialCambiosCuadrilla, ConsumoAlimento, ConfiguracionAlerta
from personal.models import Empleado
from personal.tasks import fetch_empleados_task
from registro_asistencia.servicios.disponibilidad import empleados_disponibles_en
from usuario.models import Usuario
from proyectos.models import Proyecto
from core.excel import texto_excel
from usuario.decoradores import permiso_requerido
from medicion_rendimiento.reporte import (
    rendimiento_real_mensual, rendimiento_real_diario_por_cuadrilla, 
    costo_por_unidad_diario_por_cuadrilla, demanda_empleados_por_actividad,
    diagnostico_rendimiento_real, diagnostico_costo_por_unidad,
    comparativo_rendimiento_cuadrillas, cronograma_actividades,
    )



def json_para_script(objeto, **opciones):
    """json.dumps para incrustar dentro de un <script>: «<», «>» y «&» van escapados para que un texto
    con «</script>» no pueda cerrar la etiqueta (sigue siendo JSON y JavaScript válidos)."""
    texto = json.dumps(objeto, **opciones)
    return texto.replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


# Filas por página en la tabla de medición por cuadrilla: mostrarlas todas obligaba a firmar 2 URLs de foto por fila
MEDICIONES_POR_PAGINA = 50


def formato_colombia(valor):
    return "$ {:,.0f}".format(valor).replace(",", "X").replace(".", ",").replace("X", ".")
# --- Medición de rendimiento por cuadrilla ---

def calcular_valor_hora_empleado(emp):
    """
    Calcula el valor de la hora de un empleado dinámicamente:
    Fórmula: (salario / 15) / 7.33
    """
    salario = emp.salario if emp.salario else Decimal("0.00")
    
    if salario > 0:
        valor_dia = salario / Decimal("15")
        valor_hora = valor_dia / Decimal("7.33")
        return valor_hora.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        
    return Decimal("0.00")

#  --- FUNCIÓN AUXILIAR DE FILTRO GENERAL ---
def filtrar_mediciones(request, queryset):
    filtros = Q()
    data = request.GET or request.POST

    fecha_inicio = data.get('fecha_inicio', '').strip()
    fecha_fin = data.get('fecha_fin', '').strip()
    actividad = data.get('actividad', '').strip()
    ubicacion = data.get('ubicacion', '').strip()
    cuadrilla = data.get('Cuadrilla', '').strip()
    cedula = data.get('cedula', '').strip()
    nombre = data.get('nombre', '').strip()
    rendimiento_real = data.get('rendimiento_real', '').strip()

    if fecha_inicio and fecha_fin:
        try:
            f_inicio = datetime.strptime(fecha_inicio, "%Y-%m-%d").date()
            f_fin = datetime.strptime(fecha_fin, "%Y-%m-%d").date()

            filtros &= Q(fecha__gte=f_inicio, fecha__lte=f_fin)
        except ValueError:
            pass
    elif fecha_inicio: 
        try:
            f_inicio = datetime.strptime(fecha_inicio, "%Y-%m-%d").date()
            filtros &= Q(fecha=f_inicio)
        except ValueError:
            pass
    elif fecha_fin: 
        try:
            f_fin = datetime.strptime(fecha_fin, "%Y-%m-%d").date()
            filtros &= Q(fecha__lte=f_fin)
        except ValueError:
            pass

    if actividad:
        filtros &= Q(actividad__icontains=actividad)

    if ubicacion:
        filtros &= Q(ubicacion__icontains=ubicacion)

    if cuadrilla:
        filtros &= Q(cuadrilla__icontains=cuadrilla)

    if cedula:
        filtros &= Q(empleado_cedula__icontains=cedula)

    if nombre:
        filtros &= Q(nombre_empleado__icontains=nombre)

    if rendimiento_real:
        try:
            valor = float(rendimiento_real)
            filtros &= Q(rendimiento_real__gte=valor)
        except ValueError:
            pass

    return queryset.filter(filtros)

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'ver', json=True)
def obtener_cumplimiento(request):
    """Retorna los datos de cumplimiento para una actividad dada."""
    actividad = request.GET.get('actividad')
    if not actividad:
        return JsonResponse({'error': 'Actividad no especificada'}, status=400)

    cumplimiento = Cumplimiento.objects.filter(actividad__iexact=actividad).first()
    if cumplimiento:
        data = {
            'unidad_medida': cumplimiento.unidad_medida,
            'cumplimiento_presupuestal': float(cumplimiento.cumplimiento_presupuestal or 0),
            'cumplimiento_programado': float(cumplimiento.cumplimiento_programado or 0),
        }
        return JsonResponse(data)
    else:
        return JsonResponse({'error': 'No se encontró cumplimiento para esta actividad'}, status=404)

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'ver')
def selector_rendimiento(request):
    proyectos = Proyecto.objects.all()
    context = {
        'proyectos': proyectos,
        'url_destino': 'actividad_cuadrilla', # Apunta a la URL de la tabla
    }
    return render(request, 'medicion_rendimiento/selector_rendimiento_cuadrilla.html', context)

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'ver')
def medicion_por_cuadrilla(request, id_proyecto):
    proyecto_actual = get_object_or_404(Proyecto, id_proyectos=id_proyecto)

    # Tarea en segundo plano
    if request.method == "GET":
        try:
            # Creamos un hilo para que vaya a Drive sin congelar la página
            hilo_sincronizacion = threading.Thread(target=fetch_empleados_task)
            hilo_sincronizacion.start() # Arranca la tarea oculta
            print("🚀 Tarea de sincronización a Drive iniciada en segundo plano...")
        except Exception as e:
            print("Error al iniciar la sincronización oculta:", e)

    # --- PRIMERO manejar borrado ---
    if request.method == "POST":
        seleccion = request.POST.get("elemento")
        accion = request.POST.get("accion")
        ids = [int(x) for x in seleccion.split(",") if x.strip().isdigit()] if seleccion else []

        if accion == "actualizar" and ids:
            pk = ids[0]
            return redirect("actualizar_cuadrilla", id=pk)

        if accion == "borrar" and ids:
            MedicionCuadrilla.objects.filter(pk__in=ids).delete()
            messages.success(request, "Rendimiento(s) eliminado(s) correctamente.")
            return redirect("actividad_cuadrilla", id_proyecto=id_proyecto)  

    # --- LUEGO cargar mediciones ---
    mediciones = MedicionCuadrilla.objects.filter(proyecto=proyecto_actual).annotate(
        estado_orden=Case(
            When(hora_fin__isnull=True, then=Value(0)), 
            default=Value(1),                           
            output_field=IntegerField()
        )
    ).order_by('estado_orden', '-fecha', '-hora_inicio', '-id')   # '-id' desempata: sin él las páginas pueden repetir filas

    mediciones = filtrar_mediciones(request, mediciones)

    cumplimientos_dict = {
        c.actividad.lower(): c.unidad_medida for c in Cumplimiento.objects.filter(proyecto=proyecto_actual)
    }

    # Solo se cargan las filas de la página pedida (?pagina=N); los filtros siguen en la URL
    pagina = Paginator(mediciones, MEDICIONES_POR_PAGINA).get_page(request.GET.get('pagina'))

    for m in pagina:
        m.unidad_medida = cumplimientos_dict.get(m.actividad.lower(), '')

    filas_vacias = max(0, 20 - len(pagina))

    # Para armar cuadrillas solo se elige a quien no se ha retirado
    empleados = empleados_disponibles_en(timezone.localdate(), Empleado.objects.filter(
        (Q(cargo__icontains='oficial') | Q(cargo__icontains='ayudante') | Q(cargo__icontains='contratista')) &
        Q(ubicacion__icontains=proyecto_actual.nombre)
    )).order_by('nombre_completo')

    # Agrupar por la columna "Cuadrilla" de Drive (vacía = sin cuadrilla)
    grupos_cuadrilla = {}
    empleados_sin_cuadrilla = []
    for emp in empleados:
        nombre_cuadrilla = (emp.cuadrilla or "").strip()
        if nombre_cuadrilla:
            grupos_cuadrilla.setdefault(nombre_cuadrilla, []).append(emp)
        else:
            empleados_sin_cuadrilla.append(emp)

    cuadrillas = [
        {"id": i, "nombre": nombre, "empleados": integrantes}
        for i, (nombre, integrantes) in enumerate(
            sorted(grupos_cuadrilla.items(), key=lambda g: g[0].lower()), start=1
        )
    ]

    usuarios = Usuario.objects.all().order_by('nombre_completo')

    form = MedicionInicioForm()

    ultimo = Cumplimiento.objects.filter(proyecto=proyecto_actual).last()
    
    cumplimientos = Cumplimiento.objects.filter(
        Q(cumplimiento_presupuestal__gt=0) | Q(cumplimiento_programado__gt=0),
        proyecto=proyecto_actual
    ).order_by('actividad')

    context = {
        "proyecto_actual": proyecto_actual,
        "Cuadrillas": pagina,
        "filas_vacias": range(filas_vacias),
        "empleados": empleados,
        "cuadrillas": cuadrillas,
        "empleados_sin_cuadrilla": empleados_sin_cuadrilla,
        "usuarios": usuarios,
        "form": form,
        "ultimo": ultimo,
        "Cumplimientos": cumplimientos,
        "alertas_configuradas": ConfiguracionAlerta.objects.all(),
    }
    return render(request, 'medicion_rendimiento/medicion_por_cuadrilla.html', context)

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'registrar')
def registrar_inicio_medicion(request, id_proyecto):
    proyecto_actual = get_object_or_404(Proyecto, id_proyectos=id_proyecto)

    if request.method == 'POST':
        form = MedicionInicioForm(request.POST, request.FILES)
        if form.is_valid():
            medicion = form.save(commit=False)
            medicion.proyecto = proyecto_actual 

            actividad = medicion.actividad
            empleados_qs = form.cleaned_data.get('empleados')
            empleados_ids_actuales = set(str(emp.cedula) for emp in empleados_qs)

            # 1. Buscamos el histórico de cuadrillas de ESTA actividad
            historico = MedicionCuadrilla.objects.filter(
                proyecto=proyecto_actual, 
                actividad=actividad
            ).prefetch_related('empleados').order_by('-fecha', '-hora_inicio')[:30]

            composicion_cuadrillas = {}
            max_cuadrilla_historica = 0

            # 2. Guardamos la "última foto" de quiénes conformaban cada cuadrilla
            for h in historico:
                if not h.cuadrilla:
                    continue
                
                # Extraer el número de la cuadrilla de forma segura
                numeros = re.findall(r'\d+', str(h.cuadrilla))
                if not numeros:
                    continue
                    
                c_num = int(numeros[0])
                if c_num > max_cuadrilla_historica:
                    max_cuadrilla_historica = c_num
                
                # Guardamos el equipo más reciente de esa cuadrilla si no lo tenemos
                if c_num not in composicion_cuadrillas:
                    composicion_cuadrillas[c_num] = {str(e.cedula) for e in h.empleados.all()}
            
            # 3. Verificamos qué cuadrillas YA están registradas HOY en esta actividad
            hoy = timezone.now().date()
            cuadrillas_hoy_qs = MedicionCuadrilla.objects.filter(
                proyecto=proyecto_actual, 
                actividad=actividad, 
                fecha=hoy
            ).values_list('cuadrilla', flat=True)
            
            cuadrillas_ocupadas_hoy = set()
            for c_str in cuadrillas_hoy_qs:
                nums = re.findall(r'\d+', str(c_str))
                if nums:
                    cuadrillas_ocupadas_hoy.add(int(nums[0]))

            # 4. Buscamos a qué equipo histórico se parecen más
            cuadrilla_asignada = None
            mejor_similitud = 0.0

            for c_num, equipo_historico in composicion_cuadrillas.items():
                if c_num in cuadrillas_ocupadas_hoy:
                    continue 

                # Intersección y Unión directa
                interseccion = len(empleados_ids_actuales & equipo_historico)
                union = len(empleados_ids_actuales | equipo_historico)
                similitud = interseccion / union if union > 0 else 0

                if similitud >= 0.4 and similitud > mejor_similitud:
                    mejor_similitud = similitud
                    cuadrilla_asignada = c_num

            # 5. Asignación final
            if not cuadrilla_asignada:
                cuadrilla_asignada = max_cuadrilla_historica + 1

            medicion.cuadrilla = str(cuadrilla_asignada)

            if request.user.is_authenticated:
                medicion.usuario = request.user 
                medicion.usuario_cedula = getattr(request.user, 'cedula', None)
                medicion.nombre_usuario = getattr(request.user, 'nombre_completo', str(request.user))
                        
            medicion.save()  
            form.save_m2m()  

            nombres = [f"{emp.nombre_completo}" for emp in empleados_qs]
            cedulas = [f"{emp.cedula}" for emp in empleados_qs]

            costos_empleados = [
                formato_colombia(calcular_valor_hora_empleado(emp)) 
                for emp in empleados_qs
            ]

            hora_comun_str = medicion.hora_inicio.strftime("%I:%M %p") if medicion.hora_inicio else "No definida"
            horas_inicio_granular = [f"{hora_comun_str}" for nombre in nombres]

            medicion.empleado_cedula = "<br>".join(cedulas)
            medicion.nombre_empleado = "<br>".join(nombres)
            medicion.hora_inicio_empleados = "<br>".join(horas_inicio_granular)
            # Guardar como una sola cadena usando <br>
            medicion.precio_hora_trabajadores = "<br>".join(costos_empleados)

            oficiales = empleados_qs.filter(cargo__icontains='oficial').count()
            ayudantes = empleados_qs.filter(cargo__icontains='ayudante').count()
            contratistas = empleados_qs.filter(cargo__icontains='contratista').count()

            medicion.numero_oficiales_ayudantes = f"Oficiales: {oficiales} <br> Ayudantes: {ayudantes} <br> Contratistas: {contratistas}"

            medicion.save()

            messages.success(request, f"Medición registrada con {oficiales + ayudantes} empleados.")
            return redirect('actividad_cuadrilla', id_proyecto=id_proyecto)
        else:
            print("Form errors:", form.errors)
            messages.error(request, "Por favor revisa los datos del formulario.")
            return redirect('actividad_cuadrilla', id_proyecto=id_proyecto)
    else:
        form = MedicionInicioForm()
    return redirect('actividad_cuadrilla', id_proyecto=id_proyecto)

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'actualizar')
@transaction.atomic
def actualizar_cuadrilla(request, id):
    medicion = get_object_or_404(MedicionCuadrilla, id=id)
    
    if request.method == 'POST':
        try:
            registro_cambios_json = request.POST.get('registro_cambios')
            if not registro_cambios_json:
                messages.error(request, "No se recibieron datos de cambios válidos.")
                return redirect('actividad_cuadrilla', id_proyecto=medicion.proyecto.id_proyectos)

            cambios = json.loads(registro_cambios_json)
            if not isinstance(cambios, list) or len(cambios) == 0:
                messages.error(request, "Formato de datos inválido. No se procesaron cambios.")
                return redirect('actividad_cuadrilla', id_proyecto=medicion.proyecto.id_proyectos)

            # Listas para actualizaciones M2M
            empleados_a_remover = []  # Cédulas que salieron
            empleados_a_agregar = []  # Instancias Empleado que entraron
            historiales_creados = []
            # Nadie retirado antes de la fecha de la medición puede ENTRAR a la cuadrilla
            disponibles = empleados_disponibles_en(medicion.fecha)
            rechazados = []

            for cambio in cambios:
                cedula = cambio.get('cedula')
                tipo = cambio.get('tipo')  # 'salio' o 'entro'
                hora_str = cambio.get('hora')
                desayuno = cambio.get('desayuno', False)  # Bool del JS, default False
                almuerzo = cambio.get('almuerzo', False)  # Bool del JS, default False

                if not all([cedula, tipo in ['salio', 'entro'], hora_str]):
                    print(f"Warning: Cambio inválido omitido ({tipo})")
                    continue

                try:
                    # Parsear hora a TimeField
                    hora_cambio = datetime.strptime(hora_str, "%H:%M").time()

                    # Obtener Empleado por cédula
                    empleado = get_object_or_404(Empleado, cedula=cedula)
                    usuario_obj = request.user if request.user.is_authenticated else None
                    # Crear registro de historial (uno por cambio, inmutable)
                    historial = HistorialCambiosCuadrilla(
                        medicion=medicion,
                        fecha=timezone.now().date(),
                        usuario=usuario_obj,
                        cedula_usuario=str(usuario_obj.cedula) if usuario_obj and hasattr(usuario_obj, 'cedula') else None,
                        nombre_usuario=str(usuario_obj) if usuario_obj else None
                    )

                    if tipo == 'salio':
                        historial.quien_salida = empleado
                        historial.nombre_salida = empleado.nombre_completo
                        historial.hora_salida = hora_cambio
                        empleados_a_remover.append(cedula)
                    elif tipo == 'entro':
                        if not disponibles.filter(pk=empleado.pk).exists():
                            rechazados.append(empleado.nombre_completo)   # antes de guardar historial y comidas
                            continue
                        historial.quien_entro = empleado
                        historial.nombre_entrada = empleado.nombre_completo
                        historial.hora_entrada = hora_cambio
                        empleados_a_agregar.append(empleado)

                    historial.save()
                    historiales_creados.append(historial)

                    # Leer comidas desde POST usando el patrón de name único
                    desayuno = request.POST.get(f"desayuno_{cedula}") == 'on'
                    almuerzo = request.POST.get(f"almuerzo_{cedula}") == 'on'

                    consumo, created = ConsumoAlimento.objects.get_or_create(
                        medicion=medicion,
                        empleado=empleado,
                    )
                    consumo.desayuno = desayuno
                    consumo.almuerzo = almuerzo
                    consumo.save()

                except ValueError as ve:
                    print(f"Warning: Hora inválida: {hora_str}. Omitido.")
                    continue
                except Empleado.DoesNotExist:
                    print(f"Warning: Empleado no encontrado. Omitido.")
                    continue

            if rechazados:
                messages.warning(request, f"No se agregó a la cuadrilla (retirados antes del {medicion.fecha:%d/%m/%Y}): "
                                          f"{', '.join(rechazados)}.")

            if not historiales_creados:
                messages.error(request, "No se procesó ningún cambio válido.")
                return redirect('actividad_cuadrilla', id_proyecto=medicion.proyecto.id_proyectos)

            for empleado_entrada in empleados_a_agregar:
                if not medicion.empleados.filter(cedula=empleado_entrada.cedula).exists():
                    medicion.empleados.add(empleado_entrada)
                    # también los añadimos a la lista local para la recomputación posterior
            empleados_actuales = list(medicion.empleados.all())
            empleados_unicos = []
            cedulas_seen = set()
            for emp in empleados_actuales:
                if emp and getattr(emp, 'cedula', None) and emp.cedula not in cedulas_seen:
                    empleados_unicos.append(emp)
                    cedulas_seen.add(emp.cedula)

            cedulas_finales = [str(emp.cedula) for emp in empleados_unicos]
            nombres_finales = [emp.nombre_completo for emp in empleados_unicos]

            oficiales_final = sum(1 for emp in empleados_unicos if 'oficial' in (emp.cargo or '').lower())
            ayudantes_final = sum(1 for emp in empleados_unicos if 'ayudante' in (emp.cargo or '').lower())
            contratistas_final = sum(1 for emp in empleados_unicos if 'contratista' in (emp.cargo or '').lower()) 

            medicion.numero_oficiales_ayudantes = f"Oficiales: {oficiales_final} <br> Ayudantes: {ayudantes_final} <br> Contratistas: {contratistas_final}"
            costos_empleados = [formato_colombia(calcular_valor_hora_empleado(emp)) for emp in empleados_unicos]
            medicion.precio_hora_trabajadores = "<br>".join(costos_empleados)

            # === ACTUALIZAR LISTA DE EMPLEADOS ===
            medicion.empleado_cedula = "<br>".join(cedulas_finales)
            medicion.nombre_empleado = "<br>".join(nombres_finales)

            # === HORAS POR EMPLEADO (detectar iniciales por SU PRIMER historial) ===
            horas_finales = []
            for emp in empleados_unicos:
                entradas = list(
                    HistorialCambiosCuadrilla.objects.filter(
                        medicion=medicion,
                        quien_entro=emp
                    ).order_by('id')
                )

                horas_emp = []

                # ---- Determinar si fue empleado inicial usando el PRIMER movimiento en historial ----
                primero = (
                    HistorialCambiosCuadrilla.objects.filter(
                        medicion=medicion
                    ).filter(
                        Q(quien_salida=emp) | Q(quien_entro=emp)
                    ).order_by('id').first()
                )

                if primero is None:
                    # Sin historial: asumimos que estaba desde el inicio (no se movió aún)
                    estaba_desde_inicio = True
                else:
                    # Si el primer registro es una SALIDA -> estaba desde inicio.
                    # Si el primer registro es una ENTRADA -> no estaba desde inicio.
                    estaba_desde_inicio = bool(primero.quien_salida and not primero.quien_entro)
                
                # 1) Si estaba desde inicio, anteponer la hora de inicio (una sola vez)
                if estaba_desde_inicio and medicion.hora_inicio:
                    horas_emp.append(medicion.hora_inicio.strftime("%I:%M %p"))

                # 2) Agregar todas las horas de ENTRADA registradas (en orden)
                for entrada in entradas:
                    if entrada.hora_entrada and hasattr(entrada.hora_entrada, "strftime"):
                        horas_emp.append(entrada.hora_entrada.strftime("%I:%M %p"))

                # 3) Caso especial: si NO estaba desde inicio y SI tiene entradas,
                #    asegurarnos de que la lista solo contenga sus horas de entrada (sin hora_inicio)
                if (not estaba_desde_inicio) and entradas:
                    horas_emp = [
                        e.hora_entrada.strftime("%I:%M %p")
                        for e in entradas
                        if e.hora_entrada
                    ]

                # 4) Si no hay datos, decidir qué mostrar
                if not horas_emp:
                    if estaba_desde_inicio and medicion.hora_inicio:
                        horas_emp.append(medicion.hora_inicio.strftime("%I:%M %p"))
                    else:
                        horas_emp.append("—")

                horas_finales.append(" - ".join(horas_emp))

            # Guardar en DB (mismo formato)
            medicion.hora_inicio_empleados = "<br>".join(horas_finales)
            medicion.save()

            # Éxito con feedback
            num_cambios = len(historiales_creados)
            messages.success(request, f"Cuadrilla actualizada. {num_cambios} cambio(s) registrado(s) en historial.")

        except Exception as e:
            messages.error(request, "Error al procesar cambios.")
            print(f"DEBUG POST Error: {e}")

        return redirect('actividad_cuadrilla', id_proyecto=medicion.proyecto.id_proyectos)

    # GET: Renderizar modal 
    # Disponibles en la fecha de la medición + quienes YA están en la cuadrilla (para poder registrar su salida)
    candidatos = Empleado.objects.filter(
        (Q(cargo__icontains='oficial') | Q(cargo__icontains='ayudante') | Q(cargo__icontains='contratista')) &
        Q(ubicacion__icontains=medicion.proyecto.nombre)
    )
    todos = candidatos.filter(
        Q(pk__in=empleados_disponibles_en(medicion.fecha, candidatos).values('pk'))
        | Q(pk__in=medicion.empleados.values('pk'))
    ).order_by("nombre_completo")

    activos = []
    inactivos = []

    for emp in todos:
        # Buscar último movimiento del empleado en el historial
        ultimo = HistorialCambiosCuadrilla.objects.filter(
            medicion=medicion
        ).filter(
            Q(quien_salida=emp) | Q(quien_entro=emp)
        ).order_by('-id').first()

        if ultimo:
            # Si el último movimiento fue SALIDA → inactivo
            if ultimo.quien_salida_id == emp.cedula:
                inactivos.append(emp)
            else:
                # Último movimiento fue ENTRADA → activo
                activos.append(emp)
        else:
            # No tiene historial → se evalúa exclusivamente con el M2M
            if medicion.empleados.filter(cedula=emp.cedula).exists():
                activos.append(emp)
            else:
                inactivos.append(emp)

    context = {
        "medicion": medicion,
        "empleados_en_cuadrilla": activos,
        "empleados_fuera_cuadrilla": inactivos
    }

    return render(request, 'medicion_rendimiento/actualizar_cuadrilla.html', context)

def procesos(medicion):

    cedulas_raw = (medicion.empleado_cedula or "").split("<br>")
    cedulas = [c.strip() for c in cedulas_raw if c.strip()]

    empleados_ordenados = []

    for ced in cedulas:
        try:
            empleados_ordenados.append(Empleado.objects.get(cedula=ced))
        except Empleado.DoesNotExist:
            print(f">>> WARN: cédula no encontrada")

    restantes = [
        e for e in medicion.empleados.all()
        if e.cedula not in set(cedulas)
    ]
    empleados_ordenados.extend(restantes)

    fecha = medicion.fecha
    resultado_final = []

    total_horas_trabajadas = Decimal("0.00") 

    # 2) Procesar cada empleado
    for emp in empleados_ordenados:
        movimientos = HistorialCambiosCuadrilla.objects.filter(
            medicion=medicion
        ).filter(
            Q(quien_entro=emp) | Q(quien_salida=emp)
        ).order_by("id")

        print(f">>> Movimientos encontrados: {movimientos.count()}")
        for m in movimientos:
            print(
                f"    id={m.id} "
                f"entro={getattr(m.quien_entro,'cedula',None)} {m.hora_entrada} | "
                f"salio={getattr(m.quien_salida,'cedula',None)} {m.hora_salida}"
            )

        minutos_totales = 0

        # 3) Cálculo del tiempo trabajado
        if not movimientos.exists():
            # Nunca se movió → trabajó toda la actividad
            if medicion.hora_inicio and medicion.hora_fin:
                dt_i = datetime.combine(fecha, medicion.hora_inicio.replace(second=0, microsecond=0))
                dt_f = datetime.combine(fecha, medicion.hora_fin.replace(second=0, microsecond=0))
                minutos_totales = int((dt_f - dt_i).total_seconds() // 60)
                print(f">>> Sin historial → {minutos_totales} min")

        else:
            events = []

            for mov in movimientos:
                if mov.hora_entrada and mov.quien_entro == emp:
                    events.append(("entrada", mov.hora_entrada.replace(second=0, microsecond=0)))
                if mov.hora_salida and mov.quien_salida == emp:
                    events.append(("salida", mov.hora_salida.replace(second=0, microsecond=0)))

            # Orden real por hora
            events.sort(key=lambda x: x[1])
            print(">>> Events ORDENADOS:", events)

            pares = []
            entrada_actual = None

            #  Caso clave: primer evento es SALIDA → estaba desde hora_inicio
            if events and events[0][0] == "salida" and medicion.hora_inicio:
                entrada_actual = medicion.hora_inicio.replace(second=0, microsecond=0)
                print(">>> Entrada implícita desde hora_inicio:", entrada_actual)

            for tipo, hora in events:
                if tipo == "entrada":
                    entrada_actual = hora

                elif tipo == "salida":
                    if entrada_actual:
                        pares.append((entrada_actual, hora))
                        entrada_actual = None
                    else:
                        print(f">>> WARN: salida sin entrada previa {hora}")

            # Cerrar entrada abierta con hora_fin
            if entrada_actual and medicion.hora_fin:
                pares.append(
                    (entrada_actual, medicion.hora_fin.replace(second=0, microsecond=0))
                )
                print(">>> Cerrando entrada abierta con hora_fin")

            print(">>> Pares entrada → salida:", pares)

            for ent, sal in pares:
                dt_e = datetime.combine(fecha, ent)
                dt_s = datetime.combine(fecha, sal)
                diff = int((dt_s - dt_e).total_seconds() // 60)
                minutos_totales +=int((dt_s - dt_e).total_seconds() // 60)
                print(f"    tramo {ent} → {sal} = {diff} min")

        # 4) Descuentos por comidas
        desayuno = False
        almuerzo = False

        try:
            consumo = ConsumoAlimento.objects.get(medicion=medicion, empleado=emp)
            desayuno = bool(consumo.desayuno)
            almuerzo = bool(consumo.almuerzo)
            print(f">>> ConsumoAlimento → desayuno={desayuno}, almuerzo={almuerzo}")
        except ConsumoAlimento.DoesNotExist:
            pass

        if desayuno:
            minutos_totales -= 30
        if almuerzo:
            minutos_totales -= 60

        minutos_totales = max(minutos_totales, 0)

        horas = (Decimal(minutos_totales) / Decimal(60)).quantize(
            Decimal("0.01"), rounding=ROUND_DOWN
        )

        resultado_final.append(f"{float(horas):.2f} h")
        total_horas_trabajadas += horas 

        print(f">>> RESULTADO empleado {emp.pk}: {minutos_totales} min → {horas} h")

    # 5) CÁLCULO COSTOS TOTALES POR CARGO

    costo_total_oficiales = Decimal("0.00")
    costo_total_ayudantes = Decimal("0.00")
    precio_total_horas = Decimal("0.00")

    for emp, horas_txt in zip(empleados_ordenados, resultado_final):

        horas_decimal = Decimal(horas_txt.replace(" h", ""))

        costo_hora = calcular_valor_hora_empleado(emp)
        costo_real = (costo_hora * horas_decimal).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        cargo = (emp.cargo or "").lower()

        if "oficial" in cargo:
            costo_total_oficiales += costo_real
        elif "ayudante" in cargo:
            costo_total_ayudantes += costo_real

        precio_total_horas += costo_real

        print(
            f">>> COSTO {emp.cedula} | {cargo}: "
            f"{horas_decimal}h × {costo_hora} = {costo_real}"
        )

    # 6) RENDIMIENTO REAL
    rendimiento_real = None

    cantidad = Decimal(str(round(medicion.cantidad_producida or 0, 4)))
    horas_totales = total_horas_trabajadas

    if cantidad and horas_totales and horas_totales > 0:
        rendimiento_real = (cantidad / horas_totales).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    else:
        print(">>> Rendimiento real NO calculado (valores inválidos)")

    # 7) Costo por unidad de medida
    costo_por_unidad = None

    if cantidad and cantidad > 0:

        costo_por_unidad = (precio_total_horas / cantidad).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        print(f">>> Costo por unidad: {precio_total_horas} / {cantidad} = {costo_por_unidad}")

    else:
        costo_por_unidad = None
        print(">>> Costo por unidad NO calculado (cantidad inválida)")

    # 8) COMPARACIÓN PROGRAMADA Y PRESUPUESTAL (%)

    comparacion_programado = None
    comparacion_presupuestal = None
    diferencia_presupuestal = None

    cumplimiento_presupuestal = None
    cumplimiento_programado = None

    rend_real = rendimiento_real
    costo_unidad = costo_por_unidad

    try:
        cumplimiento = Cumplimiento.objects.get(actividad__iexact=medicion.actividad)
    except Cumplimiento.DoesNotExist:
        cumplimiento = None
        print(">>> Cumplimiento NO encontrado para actividad:", medicion.actividad)

    if cumplimiento and rend_real and rend_real > 0:  
        if cumplimiento.cumplimiento_programado and cumplimiento.cumplimiento_programado > 0:
            comparacion_programado = (
                rend_real / Decimal(cumplimiento.cumplimiento_programado) * Decimal("100")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            cumplimiento_programado = cumplimiento.cumplimiento_programado

    if cumplimiento and costo_unidad and costo_unidad > 0:
        diferencia_presupuestal = Decimal("0.00")

        if cumplimiento.cumplimiento_presupuestal and cumplimiento.cumplimiento_presupuestal > 0:
            diferencia_presupuestal = (cumplimiento.cumplimiento_presupuestal - costo_unidad).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

            comparacion_presupuestal = ( 
                (cumplimiento.cumplimiento_presupuestal / costo_unidad) * Decimal("100")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            cumplimiento_presupuestal = cumplimiento.cumplimiento_presupuestal

    # 9) Guardar resultado final
    medicion.horas_efectivas_trabajador = "<br>".join(resultado_final)
    medicion.horas_trabajadas_totales = total_horas_trabajadas
    medicion.costo_total_oficiales = costo_total_oficiales
    medicion.costo_total_ayudantes = costo_total_ayudantes
    medicion.precio_total_horas = precio_total_horas
    medicion.rendimiento_real = rendimiento_real
    medicion.comparacion_programado = comparacion_programado
    medicion.diferencia_presupuestal = diferencia_presupuestal
    medicion.comparacion_presupuestal = comparacion_presupuestal
    medicion.costo_por_unidad = costo_por_unidad
    medicion.cumplimiento_presupuestal = cumplimiento_presupuestal
    medicion.cumplimiento_programado = cumplimiento_programado

    medicion.save(update_fields=[
        "horas_efectivas_trabajador",
        "horas_trabajadas_totales",
        "costo_total_oficiales",
        "costo_total_ayudantes",
        "precio_total_horas",
        "rendimiento_real",
        "diferencia_presupuestal",
        "comparacion_programado",
        "comparacion_presupuestal",
        "costo_por_unidad",
        "cumplimiento_presupuestal",
        "cumplimiento_programado",
    ])

    print(">>> PROCESO FINALIZADO:", medicion.horas_efectivas_trabajador)

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'registrar')
def registrar_fin_medicion(request, id):
    medicion = get_object_or_404(MedicionCuadrilla, id=id)

    if request.method == 'POST':
        try:
            print("DEBUG registrar_fin_medicion: inicio para medicion id=", medicion.id)

            # === MANEJO DE FOTO ===
            if "foto_fin" in request.FILES:
                if medicion.foto_fin:
                    print(f"Reemplazando foto anterior: {medicion.foto_fin.name}")
                medicion.foto_fin = request.FILES["foto_fin"]

            cantidad_producida = float(request.POST.get('cantidad_producida', 0))
            hora_fin_str = request.POST.get('hora_fin')
            ubicacion_str = request.POST.get('ubicacion', '').strip()

            if not hora_fin_str:
                messages.error(request, "Debe ingresar la hora de finalización.")
                return redirect('actividad_cuadrilla', id_proyecto=medicion.proyecto.id_proyectos)

            # Guardar datos básicos de la medición
            hora_fin = datetime.strptime(hora_fin_str, "%H:%M").time()

            if medicion.hora_inicio and hora_fin < medicion.hora_inicio:
                hora_ini_formateada = medicion.hora_inicio.strftime("%I:%M %p")
                hora_fin_formateada = hora_fin.strftime("%I:%M %p")
                messages.error(
                    request, 
                    f"¡Error! La hora de fin ({hora_fin_formateada}) no puede ser menor a la hora de inicio ({hora_ini_formateada})."
                )
                return redirect('actividad_cuadrilla', id_proyecto=medicion.proyecto.id_proyectos)

            medicion.hora_fin = hora_fin
            medicion.cantidad_producida = cantidad_producida

            if ubicacion_str:
                medicion.ubicacion = ubicacion_str

            desayuno = request.POST.get('desayuno') == 'on'
            almuerzo = request.POST.get('almuerzo') == 'on'

            if desayuno or almuerzo:
                for empleado in medicion.empleados.all():
                    tiene_historial = HistorialCambiosCuadrilla.objects.filter(
                        medicion=medicion
                    ).filter(
                        Q(quien_entro=empleado) | Q(quien_salida=empleado)
                    ).exists()

                    if tiene_historial:
                        continue

                    consumo, _ = ConsumoAlimento.objects.get_or_create(
                        medicion=medicion,
                        empleado=empleado
                    )
                    if desayuno:
                        consumo.desayuno = True
                    if almuerzo:
                        consumo.almuerzo = True
                    consumo.save()

            horas_fin_por_empleado = []
            empleados_qs = list(medicion.empleados.all())

            existe_historial = HistorialCambiosCuadrilla.objects.filter(
                medicion=medicion
            ).exists()

            for emp in empleados_qs:
                if not existe_historial:
                    hora_para_emp = medicion.hora_fin.strftime("%I:%M %p")
                else:
                    movimientos = HistorialCambiosCuadrilla.objects.filter(
                        medicion=medicion
                    ).filter(
                        Q(quien_entro=emp) | Q(quien_salida=emp)
                    ).order_by('id')

                    if not movimientos.exists():
                        hora_para_emp = medicion.hora_fin.strftime("%I:%M %p")
                    else:
                        events = []
                        for mov in movimientos:
                            if mov.quien_salida and mov.hora_salida:
                                events.append(("salida", mov.hora_salida, mov.id))
                            if mov.quien_entro and mov.hora_entrada:
                                events.append(("entrada", mov.hora_entrada, mov.id))

                        events.sort(key=lambda x: x[2])
                        last_event_type = events[-1][0]
                        salidas = [e for e in events if e[0] == "salida"]

                        hora_fin_fmt = medicion.hora_fin.strftime("%I:%M %p")

                        if not salidas:
                            hora_para_emp = hora_fin_fmt
                        else:
                            partes = []
                            for i, (_, hora_salida, _) in enumerate(salidas):
                                salida_fmt = hora_salida.strftime("%I:%M %p")

                                if last_event_type == "entrada" and i == len(salidas) - 1:
                                    partes.append(f"{salida_fmt} - {hora_fin_fmt}")
                                else:
                                    partes.append(salida_fmt)

                            hora_para_emp = " ".join(partes)

                horas_fin_por_empleado.append(hora_para_emp)

            medicion.hora_fin_empleados = "<br>".join(horas_fin_por_empleado)

            # 4) Guardar y ejecutar procesos
            medicion.save()
            procesos(medicion)

            messages.success(request, "Registro finalizado correctamente.")
            print("DEBUG registrar_fin_medicion: medicion guardada exitosamente.")

        except Exception as e:
            print("Error al registrar fin:", e)
            messages.error(request, f"Ocurrió un error al finalizar: {str(e)}")

    return redirect('actividad_cuadrilla', id_proyecto=medicion.proyecto.id_proyectos)

def calcular_estado(porcentaje):
    if porcentaje < 80:
        return "bajo"
    elif 80 <= porcentaje <= 100:
        return "bien"
    else:
        return "excelente"

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'ver', json=True)
def api_demanda_empleados(request):
    proyecto = request.GET.get("proyecto")
    modo = request.GET.get("modo", "mes")  # 👈 POR DEFECTO MES

    hoy = timezone.now().date()
    fecha_fin = request.GET.get("fecha_fin", hoy)
    fecha_inicio = request.GET.get("fecha_inicio", hoy - timedelta(days=180))

    # Normalizar fechas si vienen como string
    if isinstance(fecha_inicio, str):
        fecha_inicio = datetime.strptime(fecha_inicio, "%Y-%m-%d").date()
    if isinstance(fecha_fin, str):
        fecha_fin = datetime.strptime(fecha_fin, "%Y-%m-%d").date()

    data = demanda_empleados_por_actividad(
        proyecto=proyecto,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        modo=modo
    )

    return JsonResponse(data)


@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'reporte')
def reporte_cuadrilla (request):
    proyecto = request.GET.get('proyecto')
    proyecto_obj = get_object_or_404(Proyecto, id_proyectos=proyecto)
    actividad_get = request.GET.get('actividad')

    hoy = timezone.now().date()
    fecha_fin = request.GET.get('fecha_fin', hoy)
    fecha_inicio = request.GET.get('fecha_inicio', hoy - timedelta(days=30))

    cumplimiento = None
    unidad_medida = None
    cumplimiento_programado = Decimal('0.00')
    cumplimiento_presupuestal = Decimal('0.00')

    # Normalizar fechas si vienen como string
    if isinstance(fecha_inicio, str):
        fecha_inicio = datetime.strptime(fecha_inicio, "%Y-%m-%d").date()
    if isinstance(fecha_fin, str):
        fecha_fin = datetime.strptime(fecha_fin, "%Y-%m-%d").date()

    mediciones_base = MedicionCuadrilla.objects.filter(
        proyecto=proyecto_obj,
        fecha__range=(fecha_inicio, fecha_fin),
    )

    actividades = (
        mediciones_base
        .values_list('actividad', flat=True)
        .distinct()
        .order_by('actividad')
    )

    if actividad_get:
        actividad_final = actividad_get
    else:
        actividad_dominante = (
            mediciones_base
            .values('actividad')
            .annotate(total=Count('id'))
            .order_by('-total')
            .first()
        )
        actividad_final = actividad_dominante['actividad'] if actividad_dominante else None

    if actividad_final:
        mediciones = mediciones_base.filter(actividad=actividad_final, hora_fin__isnull=False)

        cumplimiento = Cumplimiento.objects.filter(
            actividad__iexact=actividad_final
        ).first()

        if cumplimiento:
            unidad_medida = cumplimiento.unidad_medida
            cumplimiento_programado = cumplimiento.cumplimiento_programado
            cumplimiento_presupuestal = cumplimiento.cumplimiento_presupuestal

            print ('cumplimiento_programado:', cumplimiento_programado)
            print ('cumpliemiento_presupuestal:', cumplimiento_presupuestal)

    else:
        mediciones = mediciones_base.filter(hora_fin__isnull=False)
    
    # KPI: Cumplimiento Presupuestal y cumplimiento programado
    promedio_presupuestal = (
        mediciones
        .aggregate(promedio = Avg('comparacion_presupuestal'))
        ['promedio'] or Decimal ('0')
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    promedio_programado = (
        mediciones
        .aggregate(promedio = Avg ('comparacion_programado'))
        ['promedio'] or Decimal ('0')
    ).quantize (Decimal('0.01'), rounding=ROUND_HALF_UP)

    promedio_rendimiento_real = (
        mediciones
        .aggregate(promedio = Avg ('rendimiento_real'))
        ['promedio'] or Decimal ('0')
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    promedio_costo_por_unidad = (
        mediciones
        .aggregate(promedio = Avg ('costo_por_unidad'))
        ['promedio'] or Decimal ('0')
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    estado_presupuestal = calcular_estado (promedio_presupuestal)
    estado_programado = calcular_estado (promedio_programado)

    cumplimiento_presupuestal_width = float(min(promedio_presupuestal, Decimal('100')))
    cumplimiento_programado_width = float(min(promedio_programado, Decimal('100')))

    labels_rendimiento, data_rendimiento = rendimiento_real_mensual(
        proyecto=proyecto_obj,
        actividad=actividad_final
    )

    graficos_cuadrillas = rendimiento_real_diario_por_cuadrilla(
        proyecto=proyecto_obj,
        actividad=actividad_final,
        fecha_fin=fecha_fin,
        fecha_inicio=fecha_fin - timedelta(days=6),
    )

    graficos_costo_cuadrillas = costo_por_unidad_diario_por_cuadrilla(
        proyecto=proyecto_obj,
        actividad=actividad_final,
        fecha_fin=fecha_fin,
        fecha_inicio=fecha_fin - timedelta(days=6),
    )

    demanda_personal = demanda_empleados_por_actividad(
        proyecto=proyecto_obj,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
    )

    mediciones_qs = MedicionCuadrilla.objects.filter(
        proyecto=proyecto_obj,
        actividad=actividad_final
    )
    
    diagnostico_rendimiento = diagnostico_rendimiento_real(
        mediciones_qs=mediciones_qs
    )

    costo_presupuestado = (
        cumplimiento.cumplimiento_presupuestal
        if cumplimiento and cumplimiento.cumplimiento_presupuestal is not None
        else 0
    )

    diagnostico_costo = diagnostico_costo_por_unidad(
        registros=mediciones_qs,
        presupuesto_unitario=costo_presupuestado
    )
    
    if actividad_final:
        comparativo_data = comparativo_rendimiento_cuadrillas(
            proyecto=proyecto_obj,
            actividad=actividad_final,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin
        )
    else:
        # Estructura vacía segura para evitar errores en JS si no hay actividad
        comparativo_data = {
            "labels": [], "data": [], 
            "thresholds": {"bajo": 0, "estandar": 0, "superior": 0},
            "integrantes": []
        }

    cronograma_data = cronograma_actividades(
        proyecto=proyecto_obj,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin
    )

    context = {
        "comparacion_presupuestal": promedio_presupuestal,
        "comparacion_programado": promedio_programado,
        "promedio_rendimiento_real": promedio_rendimiento_real,
        "promedio_costo_por_unidad": promedio_costo_por_unidad,
        "cumplimiento_presupuestal_width": cumplimiento_presupuestal_width,
        "cumplimiento_programado_width": cumplimiento_programado_width,
        "estado_presupuestal": estado_presupuestal,
        "estado_programado": estado_programado,
        "unidad_medida": unidad_medida if actividad_final and cumplimiento else None,
        "cumplimiento_programado": cumplimiento_programado if actividad_final and cumplimiento else None,
        "cumplimiento_presupuestal": cumplimiento_presupuestal if actividad_final and cumplimiento else None,
        "proyecto": proyecto_obj, 
        "actividad": actividad_final,
        "actividades": actividades,
        "fecha_inicio": fecha_inicio,
        "fecha_fin": fecha_fin,
        "labels_rendimiento": labels_rendimiento,
        "data_rendimiento": data_rendimiento,
        "graficos_cuadrillas": graficos_cuadrillas,
        "graficos_cuadrillas_json": json_para_script(graficos_cuadrillas),
        "graficos_costo_cuadrillas": graficos_costo_cuadrillas,
        "graficos_costo_cuadrillas_json": json_para_script(graficos_costo_cuadrillas),
        "DEMANDA_PERSONAL": json_para_script(demanda_personal),
        "diagnostico_rendimiento": json_para_script(diagnostico_rendimiento),
        "diagnostico_costo": json_para_script(diagnostico_costo),
        "comparativo_cuadrillas_json": json_para_script(comparativo_data),
        "cronograma_data_json": json_para_script(cronograma_data, default=str),
    }

    print("DEMANDA_PERSONAL >>>", demanda_personal)


    return render (request, 'medicion_rendimiento/reporte_cuadrilla.html', context)


@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'actualizar', json=True)
def guardar_configuracion_alertas(request):
    if request.method == 'POST':
        tipo_alerta = request.POST.get('tipo_alerta')
        usuario_ids = request.POST.getlist('destinatarios') # Obtenemos la lista de IDs seleccionados

        if not usuario_ids:
            messages.warning(request, "Debe seleccionar al menos un usuario.")
            return redirect(request.META.get('HTTP_REFERER', '/'))

        # Obtenemos el modelo de usuario para buscar sus datos
        User = get_user_model()
        contador_registros = 0

        for uid in usuario_ids:
            try:
                user_obj = User.objects.get(id=uid)
                
                # Verificamos si ya existe este usuario específico para este tipo de alerta
                # Esto evita que una persona tenga 2 veces el mismo tipo de alerta (tu preocupación anterior)
                existe = ConfiguracionAlerta.objects.filter(
                    tipo_alerta=tipo_alerta, 
                    destinatarios=user_obj
                ).exists()

                if not existe:
                    # 1. Creamos un nuevo registro independiente
                    nueva_alerta = ConfiguracionAlerta.objects.create(
                        tipo_alerta=tipo_alerta,
                        nombre_usuario=user_obj.nombre_completo,
                        correo=user_obj.correo if hasattr(user_obj, 'correo') else user_obj.email
                    )
                    
                    # 2. Asociamos al usuario a este registro específico
                    nueva_alerta.destinatarios.add(user_obj)
                    contador_registros += 1
                    
            except User.DoesNotExist:
                continue

        if contador_registros > 0:
            messages.success(request, f"Se crearon {contador_registros} registros individuales exitosamente.")
        else:
            messages.info(request, "Los usuarios seleccionados ya tienen esta alerta configurada.")

    return redirect(request.META.get('HTTP_REFERER', '/'))
    
@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'eliminar', json=True)
def eliminar_alerta(request, alerta_id):
    alerta = get_object_or_404(ConfiguracionAlerta, id=alerta_id)
    alerta.delete()
    messages.success(request, "Asignación eliminada correctamente.")
    return redirect(request.META.get('HTTP_REFERER', '/')) 

def construir_excel_mediciones(mediciones):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Registros Filtrados"

    # Encabezados
    headers = [
        "ID", "Proyecto", "Fecha", "Cuadrilla", "N° de Trabajadores", 
        "Cédulas del Personal", "Nombres del Personal", "Precio Hora Trabajadores",
        "Actividad", "Ubicación", "Hora de Inicio", "Hora Fin", 
        "Horas Efectivas por Trabajador", "Horas Trabajadas Totales", "Costo Total Oficiales", 
        "Costo Total Ayudantes", "Costo Total Actividad", "Cantidad Producida", 
        "Rendimiento Real", "Cumplimiento Programado", "Comparación Programada %", 
        "Costo por Unidad", "Cumplimiento Presupuestal", "Diferencia Presupuestal", 
        "Comparación Presupuestal %", "Id Usuario", "Usuario Registra"
    ]
    ws.append(headers)

    # Agregar los datos
    for m in mediciones:
        num_trabajadores = (m.numero_oficiales_ayudantes or "").replace("<br>", " | ")
        cedulas = (m.empleado_cedula or "").replace("<br>", "\n")
        nombres = (m.nombre_empleado or "").replace("<br>", "\n")
        precios = (m.precio_hora_trabajadores or "").replace("<br>", "\n")
        hora_ini_emp = (m.hora_inicio_empleados or "").replace("<br>", "\n")
        hora_fin_emp = (m.hora_fin_empleados or "").replace("<br>", "\n")
        horas_efectivas = (m.horas_efectivas_trabajador or "").replace("<br>", "\n")

        row = [
            m.id, texto_excel(m.proyecto.nombre) if m.proyecto else "", m.fecha.strftime("%Y-%m-%d") if m.fecha else "",
            f"Cuadrilla #{m.cuadrilla}" if m.cuadrilla else "", num_trabajadores,
            texto_excel(cedulas), texto_excel(nombres), texto_excel(precios), texto_excel(m.actividad), texto_excel(m.ubicacion), hora_ini_emp, hora_fin_emp,
            horas_efectivas, float(m.horas_trabajadas_totales) if m.horas_trabajadas_totales else 0,
            float(m.costo_total_oficiales) if m.costo_total_oficiales else 0,
            float(m.costo_total_ayudantes) if m.costo_total_ayudantes else 0,
            float(m.precio_total_horas) if m.precio_total_horas else 0,
            float(m.cantidad_producida) if m.cantidad_producida else 0,
            float(m.rendimiento_real) if m.rendimiento_real else 0,
            float(m.cumplimiento_programado) if m.cumplimiento_programado else 0,
            float(m.comparacion_programado) if m.comparacion_programado else 0,
            float(m.costo_por_unidad) if m.costo_por_unidad else 0,
            float(m.cumplimiento_presupuestal) if m.cumplimiento_presupuestal else 0,
            float(m.diferencia_presupuestal) if m.diferencia_presupuestal else 0,
            float(m.comparacion_presupuestal) if m.comparacion_presupuestal else 0,
            texto_excel(m.usuario_cedula), texto_excel(m.nombre_usuario)
        ]
        ws.append(row)

    # Diseño
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    color_verde = PatternFill(start_color="548235", end_color="548235", fill_type="solid")
    fuente_blanca_negrita = Font(color="FFFFFF", bold=True, size=12)
    alineacion_encabezado = Alignment(horizontal="center", vertical="center", wrap_text=True)
    alineacion_datos = Alignment(horizontal="left", vertical="top", wrap_text=True)
    borde_delgado = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    ws.row_dimensions[1].height = 40
    for col in ws.columns:
        max_length = 0
        column_letter = col[0].column_letter
        for cell in col:
            cell.border = borde_delgado
            if cell.row == 1:
                cell.fill = color_verde
                cell.font = fuente_blanca_negrita
                cell.alignment = alineacion_encabezado
            else:
                cell.alignment = alineacion_datos
            for linea in str(cell.value).split('\n'):
                max_length = max(max_length, len(linea))
        ws.column_dimensions[column_letter].width = min(max_length + 2, 45)

    return wb

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'descargar')
def exportar_mediciones_excel(request):
    mediciones = MedicionCuadrilla.objects.all().order_by('-fecha', '-hora_inicio')
    mediciones = filtrar_mediciones(request, mediciones)

    wb = construir_excel_mediciones(mediciones) # Llamamos al constructor

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Reporte_Medicion_Rendimiento.xlsx"'
    wb.save(response)
    return response

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'drive', json=True)
def exportar_mediciones_drive(request):
    mediciones = MedicionCuadrilla.objects.all().order_by('-fecha', '-hora_inicio')
    mediciones = filtrar_mediciones(request, mediciones)

    wb = construir_excel_mediciones(mediciones) # Llamamos al constructor

    # Guardar en memoria virtual
    excel_bytes = io.BytesIO()
    wb.save(excel_bytes)
    excel_bytes.seek(0)

    try:
        SCOPES = ["https://www.googleapis.com/auth/drive.file", "https://www.googleapis.com/auth/drive"]
        creds_json = os.environ.get('GOOGLE_CREDENTIALS_JSON')
        
        if creds_json:
            info = json.loads(creds_json)
            creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        else:
            creds = service_account.Credentials.from_service_account_file(settings.GOOGLE_CREDENTIALS_FILE, scopes=SCOPES)
            
        service = build("drive", "v3", credentials=creds, cache_discovery=False)

        # 1. CORRECCIÓN: Dejamos ÚNICAMENTE el ID (sin el https...)
        folder_id = "1ufUy8I363i9KOFP51mztZb_x6lOPXG67"
        fecha_str = timezone.now().strftime("%Y-%m-%d_%H-%M")
        
        file_metadata = {
            'name': f'Reporte_Rendimiento_{fecha_str}',
            'mimeType': 'application/vnd.google-apps.spreadsheet',
            'parents': [folder_id]
        }
        
        media = MediaIoBaseUpload(
            excel_bytes, 
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 
            resumable=True
        )
        
        # 2. CORRECCIÓN: Agregamos supportsAllDrives=True para que el Drive Empresarial asuma el peso
        service.files().create(
            body=file_metadata, 
            media_body=media, 
            fields='id',
            supportsAllDrives=True
        ).execute()
        
        messages.success(request, f"¡Reporte guardado exitosamente en Google Drive!")
    except Exception as e:
        messages.error(request, f"Error al subir a Google Drive: {str(e)}")
        print(f"Error Drive: {e}")

    return redirect(request.META.get('HTTP_REFERER', '/'))

@permiso_requerido('medicion_rendimiento', 'medicion_por_cuadrilla', 'ver', json=True)
def api_actividades_proyecto(request, id_proyecto, modulo='medicion'):
    """
    Ruta silenciosa para que el frontend actualice sus selectores 
    sin recargar la página.
    """

    if modulo == 'medicion':
        actividades = Cumplimiento.objects.filter(
            Q(cumplimiento_presupuestal__gt=0) | Q(cumplimiento_programado__gt=0),
            proyecto__id_proyectos=id_proyecto
        ).order_by('actividad')
    else:
        actividades = Cumplimiento.objects.filter(proyecto__id_proyectos=id_proyecto).order_by('actividad')
    
    # Armamos una lista sencilla (¡AHORA CON LA UNIDAD DE MEDIDA!)
    data = []
    for c in actividades:
        # Si tiene unidad de medida, la concatenamos; si no, solo mandamos el nombre
        if c.unidad_medida:
            texto_mostrar = f"{c.actividad} - ({c.unidad_medida})"
        else:
            texto_mostrar = c.actividad
            
        data.append({
            "valor": c.actividad, 
            "texto": texto_mostrar
        })
    
    return JsonResponse({"actividades": data})