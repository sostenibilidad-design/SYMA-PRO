# Análisis: Horas extra en el registro de entrada y salida (SYMA PRO)

**Fuentes verificadas:**
- `Documentacion_registro_asistencio.docx` (secciones: *Cálculo de horas trabajadas efectivas*, *Validación de hora de entrada*, *Umbral quincenal*, *Clasificación de recargos y extras*, *Umbral dinámico*, *Sistema de nivelación*, *Gestión de saldo histórico*, *Parámetros globales* y requisitos 4 y 7).
- Repositorio `SYMA-PRO` rama `main` (commit `5de12ad`).

---

## Decisiones confirmadas por Anyi (06/10/2026)

| # | Decisión | Efecto en el diseño |
|---|---|---|
| D1 | Días hábiles: **lunes a viernes**. Jornada: **8,5 h de lunes a jueves y 8 h el viernes** (42 h semanales). **Grupo B** (vacaciones, incapacidades, licencia, permiso remunerado): **no suma horas**; deja un hueco de jornada que cubren las HEO sobrantes (p. ej. un sábado trabajado), que entonces no se pagan como extra. *(Validado con nómina el 10/12/2026: se mantiene el comportamiento del código.)* | El parámetro deja de ser un valor único: hay una jornada por día de la semana. El umbral suma la jornada de cada día hábil, también los de Grupo B. Las horas totales solo cuentan los días de asistencia. Nivelación: primero la deuda (D4) y después el hueco del Grupo B; lo que sobre de HEO se paga y, si no alcanza, no se debe nada (lo paga la novedad). El 8,4 y el 7,33 del documento quedan descartados. |
| D2 | Las entradas/salidas múltiples son **salidas temporales**: se **restan**. Comida: se resta **solo lo que el turno cruza de las franjas de comida del proyecto**: almuerzo 12:00–13:00 en todos; en **Ciudadela Andina** también desayuno 8:00–8:30 (1,5 h si el turno cruza las dos). Ejemplo: 7:00–17:00 = 10 h − 1 h almuerzo − 1 h (15:00–16:00) = **8 h**; un turno que sale a las 12:00 no resta comida. *(Validado con nómina el 10/12/2026: se mantiene el comportamiento del código.)* | Fórmula: `(salida − entrada) − comida − Σ múltiples`. La validación "dentro del turno" sí es correcta. Las franjas están en `liquidacion.py` (`COMIDAS_POR_DEFECTO` y `COMIDAS_POR_PROYECTO`). Las comidas registradas en «Gestión de comidas» reemplazan a las habituales. |
| D4 | La deuda por ausentismo (AU/PNR) **solo** se paga con extras **ordinarias diurnas** (HEO). Dominicales, festivas y nocturnas no pagan deuda; se pagan aparte y la deuda se deduce. Se aplican las dos reglas del documento (umbral descontado + deuda). | Se confirma la nivelación tal como está en el pseudocódigo (Escenarios A y B). |
| D3 | Se permiten turnos que pasan de medianoche (ej. 20:00 → 02:00) y esas horas son extra. | Se quita la validación `salida > entrada` para la jornada principal: si `salida < entrada`, la salida es del día siguiente. |
| D5 | El **sábado** no es día hábil: todas sus horas son extra **ordinarias** (diurnas o nocturnas según la franja) y las ordinarias diurnas **sí pagan deuda**. Ejemplo: Carlos falta el martes (debe 8,5 h) y trabaja 4,5 h diurnas el sábado → queda debiendo **4 h**. | Confirma el pseudocódigo: sábado → `HEO_DIURNA` / `NOCTURNA_ORD`. |
| D6 | Turno que cruza la medianoche hacia domingo o festivo: cada hora se clasifica por el **día calendario en que se trabaja**. Sábado 20:00 → domingo 02:00 = 20:00–24:00 nocturnas ordinarias y 00:00–02:00 **dominicales nocturnas**. Fuente: Concepto 357565 del 4 de diciembre de 2008, Ministerio de la Protección Social (hoy Ministerio del Trabajo): "Por las horas laboradas el día domingo entre las 0:00 y las 06:00, habría lugar al pago de dos recargos" (nocturno + dominical). | Confirma `partir_en_medianoche()` en el pseudocódigo. |
| D7 | Esta versión **no liquida dinero**: el informe muestra solo horas (extras por tipo y horas a deducir). | C10 queda fuera de alcance. |
| D8 | Las extras se identifican **día a día**: lo que pasa de la jornada (+ almuerzo) al final del turno. Ej.: lunes 7:00–21:00 → 7:00–16:30 jornada normal, 16:30–19:00 = **2,5 h ordinarias diurnas**, 19:00–21:00 = **2 h nocturnas**. Si el martes le faltan 2,5 h, se pagan con las 2,5 ordinarias diurnas del lunes; las 2 nocturnas se pagan siempre. **Nunca** se usan nocturnas, dominicales ni festivas para pagar faltas; sin HEO la deuda queda. Las extras se ubican desde el final del turno hacia atrás **saltando las salidas temporales** (ej.: lunes 7:00–21:00, almuerzo 12–13, salida 19:30–20:30 → 2,5 h diurnas + 1 h nocturna). *(Validado con nómina el 10/12/2026.)* | Se elimina el "recorte" de la bolsa: la deuda incluye las horas faltantes de días cortos y solo HEO la paga. El umbral quincenal queda como control de cuadre. |
| D9 | **Sanción:** el día no se paga y **no se puede compensar** con ninguna extra (ni siquiera HEO). No entra a la deuda ni al umbral; sale como novedad de deducción "día no pagado". | Días de sanción excluidos del umbral y de la nivelación. |
| D10 | **Saldo histórico:** máximo **4 bloques por empleado**, uno por cada tipo de hora (no se repite el tipo): ordinarias diurnas, nocturnas ordinarias, dominicales/festivas diurnas, dominicales/festivas nocturnas. Aplica igual en "Horas pendientes" y "Horas a deducir" (mockup: "2 de 4 permitidos"). *(Validado con nómina el 10/12/2026: el límite es por quincena.)* | Validación: `unique(empleado, quincena, sentido, tipo)` y máx. 4 filas. El selector oculta los tipos ya usados. |
| D11 | La jornada **no** la cambia un usuario del sistema: la ajusta el programador, y se procura hacerlo al inicio de una quincena. | Sin historial de vigencias. `JornadaDia` queda en BD, editable solo desde el admin de Django. La alerta por correo del documento se mantiene. |
| D12 | La columna **«Horas laborales totales»** del informe y del Excel = minutos **diurnos (6:00–19:00) trabajados de lunes a sábado que no sean festivo** (jornada + HEO, sin comida ni salidas temporales) **+** históricas «Pendiente» de extras diurnas **−** históricas «Deducir» de extras diurnas. **No** suma nocturnas (aunque sean de jornada), dominicales/festivas (por el día calendario en que se trabajan, D6) ni históricas de otros tipos. Puede dar negativo y se muestra negativo. Ejemplos: lunes 7:00–21:00 = 11; sábado 7:00–12:00 = 5; domingo 7:00–15:00 = 0; sábado 20:00 → domingo 02:00 = 0; lunes 14:00–23:00 con 1 h de comida = 4 (+3 con 3 h «Pendiente» diurnas; −2 con 6 h «Deducir» diurnas). *(15/12/2026, solicitada por Anyi Vasquez; pendiente de validar con nómina.)* | Campo nuevo `horas_laborales` en `liquidar()`, solo para esa columna y su total. El total interno y la fórmula de `cuadra` no cambian. La comida se resta del tramo diurno porque la liquidación solo conoce sus minutos (P25). |

---

## 0. Estado actual del código

- **No existe todavía** una app de asistencia. Las apps instaladas (`syma/settings.py:30-49`) son `core`, `personal`, `usuario`, `medicion_rendimiento`, `proyectos` y `bitacora`.
- Los campos `hora_entrada` / `hora_salida` que aparecen en `medicion_rendimiento/models.py:69-78` son del **historial de cambios de cuadrilla** (quién entró o salió de una cuadrilla), no del registro de asistencia. No sirven para nómina.
- `personal/models.py` → `Empleado` tiene `cedula` (PK), `nombre_completo`, `cargo`, `salario`, `ubicacion`. **Le faltan** `estado` (activo/inactivo) y `fecha_retiro`, que la documentación exige para el umbral y el retiro.
- No hay librería de festivos en `requirements.txt`.

Conclusión: todo lo de abajo es diseño para un módulo nuevo (propuesta: app `asistencia`), no corrección de código existente.

---

## 1. Resumen del requerimiento

### 1.1 Horas efectivas por día (insumo de todo el cálculo)
```
horas_efectivas = (salida_principal - entrada_principal) - horas_comida
                - Σ (salida_temporal_i - entrada_temporal_i)   # entradas/salidas múltiples (D2)
```
- `horas_comida` = lo que el turno cruza de las franjas de comida del proyecto: almuerzo 12:00–13:00; en Ciudadela Andina también desayuno 8:00–8:30 (D2). Solo cambia si el empleado fue seleccionado en "Gestión de comidas".
- **Grupo A** (ausentismo AU, permiso no remunerado PNR, sanción): 0 h trabajadas, 0 h de comida.
- **Grupo B** (incapacidades, permiso remunerado, licencias, vacaciones): 0 h trabajadas (no suma a las horas totales); su jornada (8,5 h de lunes a jueves, 8 h el viernes) queda como hueco que cubren las HEO sobrantes (D1).

### 1.2 Validaciones al registrar
| Regla | Fuente |
|---|---|
| Principal: si `salida < entrada`, la salida es del día siguiente (D3). `salida == entrada` bloquea. Múltiples: `salida > entrada`. | *Validación de hora de entrada* + D3 |
| Cada par extra debe cumplir `entrada_principal < entrada_extra` y `salida_extra < salida_principal`. Si no, no deja avanzar. | Ídem + requisito 4 |
| Si se edita la entrada o salida principal → modal de alerta → al aceptar se **borran** las múltiples y se recalcula. | *Regla de la edición* |
| Las múltiples solo se habilitan después de registrar la hora de salida. | *Desbloqueo secuencial* |

### 1.3 Umbral quincenal (cuándo hay horas extra)
- Las extras **no se deciden por día aislado**, sino con el consolidado de la quincena.
- `umbral = Σ jornada(día)` para cada día hábil (8,5 h lun–jue, 8 h vie) (D1).
- **Días hábiles** = lunes a viernes, sin festivos de Colombia (el documento dice que no cuentan sábados, domingos ni festivos).
- Se descuentan del umbral los días de **retiro** y de **ausentismo no remunerado**.
- Solo lo que supera el umbral entra a la "bolsa de horas extra".

### 1.4 Umbral dinámico (empleado nuevo)
- Por cada empleado se busca la fecha de su **primer registro** en la quincena.
- Si es el día inicial → umbral con la quincena completa.
- Si es posterior (ejemplo del documento: día 6) → días hábiles desde ese día hasta el fin de quincena × parámetro.

### 1.5 Clasificación en 4 tipos (filtro de día + filtro de hora)
| Tipo | Día | Franja |
|---|---|---|
| 1. HEO – Extra ordinaria diurna | Lunes a sábado | 6:00 a.m. – 7:00 p.m. |
| 2. Extra nocturna ordinaria | Lunes a sábado | 7:00 p.m. – 6:00 a.m. |
| 3. Extra dominical/festiva diurna | Domingo o festivo | 6:00 a.m. – 7:00 p.m. |
| 4. Extra dominical/festiva nocturna | Domingo o festivo | 7:00 p.m. – 6:00 a.m. |

Los festivos salen del calendario de Colombia.

### 1.6 Nivelación (compensación de deuda)
- `deuda = Σ jornada(día)` de los días con AU o PNR. Las **sanciones no** entran (son descuento directo).
- La deuda **solo** se paga con horas **HEO** (tipo 1).
- Escenario A: HEO ≥ deuda → la deuda queda en 0 y sobran HEO a pagar.
- Escenario B: HEO < deuda → HEO queda en 0 y queda deuda pendiente.

### 1.7 Saldo histórico (quincena anterior)
- **Horas pendientes a favor:** bloques (tipo de extra + cantidad). **No** entran a la nivelación; se suman al final del reporte.
- **Horas a deducir:** no se restan matemáticamente; generan una **novedad de deducción** con texto automático (ej.: "al empleado se le deberá deducir 4 horas del tipo: horas extras nocturnas ordinarias").

### 1.8 Parámetro global
- El documento dice que es **un único valor editable**. Con D1 pasa a ser una jornada editable por día de la semana (lun–jue 8,5, vie 8). Todas las reglas la leen de BD.
- Al guardarlo: tarea en segundo plano (Celery ya está configurado en el repo) que envía correo a una lista de destinatarios con el nombre de quien lo cambió.

### 1.9 Salida
El informe quincenal tiene 9 columnas: nombre, los 4 tipos de extra, resumen de novedades, días de retiro, horas a deducir y novedades a deducir.

---

## 2. Contradicciones y vacíos (necesito tu respuesta antes de codificar)

**C1. ✅ Resuelta (D1).** ~~8,4 h vs 7,33 h.~~ Ninguno de los dos: la jornada real es 8,5 h lun–jue y 8 h vie. El texto narrativo dice que el Grupo B recibe 8,4 h; el requisito 3 dice 7,33 h. *Inferencia (no está en el documento):* 8,4 = 42 h ÷ 5 días, que es la jornada máxima legal vigente desde el 15 de julio de 2026 (Ley 2101 de 2021); 7,33 = 44 h ÷ 6 días, la jornada anterior. Todo indica que 7,33 quedó desactualizado y que ambos deben leer el parámetro global.

**C2. ✅ Resuelta (D2): se restan.** ~~Las extras "dentro del turno" se suman dos veces.~~ La regla exige que cada entrada/salida múltiple esté *dentro* del rango principal, pero la fórmula las **suma** a (salida − entrada principal). Ejemplo: principal 7:00–17:00 (10 h) y una múltiple 15:00–16:00 → la fórmula da 11 h, pero el trabajador estuvo físicamente 10 h. ¿Qué representa realmente una entrada/salida múltiple?
- (a) Un bloque fuera del turno (ej. vuelve de 19:00 a 21:00) → hay que cambiar la validación a "fuera del rango".
- (b) Una salida temporal durante el turno → hay que **restar**, no sumar.

**C3. ✅ Resuelta (D3): se permiten.** ~~Turnos que cruzan medianoche.~~ Los tipos 2 y 4 llegan "hasta las 6 a.m. del día siguiente", pero la validación `salida > entrada` con solo hora (sin fecha) impide registrar 20:00 → 02:00. ¿Se permiten turnos que pasan de medianoche?

**C4. ✅ Resuelta (D8).** ~~¿Diario o quincenal?~~ La sección de clasificación dice "por encima de sus 8,4 diarias (ahora 8,5 / 8) **o** su umbral quincenal". El umbral dice que solo cuenta el consolidado. Mi propuesta: el **total** de extras lo decide el umbral quincenal; lo diario solo sirve para saber **qué horas** son candidatas y de qué tipo.

**C5. ✅ Resuelta (D8).** ~~¿Qué horas exactas son "extra"?~~ El umbral da una cantidad (ej. 6 h), pero para clasificarlas hay que saber cuáles fueron. Propuesta: candidatas = horas por encima del parámetro en días hábiles (las últimas cronológicamente) + todas las horas de sábado, domingo y festivo. Si el trabajador tuvo días cortos y las candidatas superan el excedente quincenal, ¿de qué tipo se recortan primero? Propuesta por defecto: recortar primero HEO (tipo 1), porque es el recargo más bajo y favorece al trabajador.

**C6. ✅ Resuelta (D4).** Se aplican las dos reglas: el día AU/PNR se quita del umbral y además se cobra como deuda, que solo se paga con HEO.

**C7. ✅ Resuelta por el ejemplo de D8 (confirmar):** el almuerzo va dentro de la jornada normal; las extras empiezan después de `entrada + jornada + almuerzo` (7:00 + 8,5 + 1 = 16:30). ~~¿En qué momento se restan las comidas?~~ Para la clasificación por franjas hay que saber a qué hora se descuenta el almuerzo (1 h o 1,5 h). Propuesta: restarla de la franja diurna (6 a.m.–7 p.m.).

**C8. ✅ Descartada (D11).** ~~Cambio de la jornada a mitad de quincena.~~ ¿Se usa el valor vigente en cada día o el vigente al generar el reporte? Propuesta: guardar historial con fecha de vigencia y usar el valor de cada día.

**C9. ✅ Resuelta (D5).** ~~Sábado.~~ No es día hábil para el umbral, pero se clasifica como "ordinario" (tipo 1/2). Confírmame que todas las horas trabajadas en sábado son extra.

**C10. ✅ Fuera de alcance (D7).** ~~Porcentajes de recargo.~~ El documento solo pide **cantidades de horas** por tipo, no valores en pesos. Si el informe debe liquidar dinero, faltan los porcentajes (y la reforma laboral los cambia por etapas), así que tienen que venir de parámetros, no del código.

**C12. ✅ Resuelta (D6).** ~~Turno que pasa de medianoche hacia un domingo o festivo.~~ Ej.: sábado 20:00 → domingo 02:00. ¿Las horas de 00:00 a 02:00 son nocturnas ordinarias (se toma el día en que empezó el turno) o dominicales nocturnas (se toma el día en que ocurren)? Propuesta: el día en que ocurren.

**C13. ✅ Resuelta (D9).** ~~Días de sanción.~~ El documento dice que la sanción es un descuento directo y queda fuera de la deuda. ¿Ese día también sale del umbral (como AU/PNR) para que no se cuente dos veces? Propuesta: sí.

**C11. ✅ Resuelta (D10).** ~~Saldo histórico "selección numérica sólo hasta cuatro".** ¿Máximo 4 horas por bloque o máximo 4 bloques?

---

## 3. Diagrama de flujo

### 3.1 Registro diario (validación y horas efectivas)
```mermaid
flowchart TD
    A[Empleado con novedad asignada] --> B{¿Grupo de la novedad?}
    B -- Grupo A: AU, PNR, sanción --> A0[horas = 0, comida = 0, congelado]
    B -- Grupo B: incapacidad, licencia... --> B0[horas = 0; hueco = jornada del día 8,5 o 8, congelado]
    B -- Asistencia --> C[Registrar entrada y salida principal]
    C --> D{salida == entrada?}
    D -- Sí --> DE[Error: bloquear avance]
    D -- No --> D2[Si salida < entrada: salida pasa al día siguiente]
    D2 --> E{¿Seleccionado en gestión de comidas?}
    E -- Sí --> E1[comida = valor digitado]
    E -- No --> E2[comida = lo que el turno cruza de las franjas del proyecto: 12-13; Ciudadela Andina también 8-8:30]
    E1 --> F[base = salida - entrada - comida]
    E2 --> F
    F --> G{¿Tiene salidas temporales múltiples?}
    G -- No --> H[Guardar horas_efectivas = base]
    G -- Sí --> I{Cada par: salida > entrada y dentro del rango principal?}
    I -- No --> DE
    I -- Sí --> J[horas_efectivas = base - Σ pares]
    J --> H
```

### 3.2 Cálculo quincenal de extras y nivelación
```mermaid
flowchart TD
    S[Generar informe quincenal] --> V{¿Todos los días de la quincena registrados?}
    V -- No --> VE[Modal con fechas incompletas, no carga la vista]
    V -- Sí --> P[Leer jornada por día de la semana de BD]
    P --> L[Para cada empleado]
    L --> R[Buscar primer registro en la quincena]
    R --> U[días_hábiles desde primer registro, sin sáb/dom/festivos]
    U --> U2[Restar días de retiro y días AU/PNR]
    U2 --> U3[umbral = Σ jornada de cada día hábil]
    U3 --> T[total = Σ horas_efectivas de los días de asistencia; huecos = Σ jornada de días Grupo B]
    T --> C1[Por cada día: clasificar las horas por encima de la jornada, y todo sáb/dom/festivo]
    C1 --> F[faltantes = Σ horas que le faltaron en días hábiles cortos]
    F --> N[deuda = Σ jornada de días AU+PNR + faltantes]
    N --> N1{HEO >= deuda?}
    N1 -- Sí: Escenario A --> NA[HEO = HEO - deuda, deuda = 0]
    N1 -- No: Escenario B --> NB[deuda = deuda - HEO, HEO = 0]
    NA --> GB[Hueco Grupo B: HEO = HEO - min HEO, huecos; si no alcanza, no se debe nada]
    NB --> GB
    GB --> H[Sumar saldo histórico a favor]
    H --> D[Generar novedades de deducción y préstamos]
    D --> O[Fila del informe: 9 columnas]
```

---

## 4. Pseudocódigo / lógica backend

```python
# ====== Tipos y constantes ======
enum TipoExtra { HEO_DIURNA, NOCTURNA_ORD, DOMINICAL_DIURNA, DOMINICAL_NOCTURNA }
const INICIO_DIURNO: Time = 06:00
const INICIO_NOCTURNO: Time = 19:00
GRUPO_A: Set[str] = {"AU", "PNR", "SANCION"}
GRUPO_B: Set[str] = {"INCAPACIDAD_GENERAL", "INCAPACIDAD_TRABAJO",
                     "PERMISO_REMUNERADO", "LICENCIA", "VACACIONES"}

# Modelos de configuración (en BD, editables por el programador desde el admin de Django, D11)
model JornadaDia:            # D1: una fila por día de la semana
    dia_semana: int          # 0=lunes ... 4=viernes
    horas: Decimal           # lun-jue 8.5, vie 8.0
# D2 (validado): sin campo en Proyecto. Franjas de comida por proyecto en liquidacion.py:
#   COMIDAS_POR_DEFECTO = [almuerzo 12:00-13:00]
#   COMIDAS_POR_PROYECTO = {'ciudadela andina': [desayuno 8:00-8:30, almuerzo 12:00-13:00]}

function jornada(fecha: Date) -> Decimal:
    if not es_habil(fecha): return 0           # sáb, dom, festivo
    return JornadaDia.get(dia_semana=fecha.weekday()).horas

# ====== 1. Validación del registro diario ======
function inicio_fin(reg: RegistroDiario) -> (DateTime, DateTime):
    ini: DateTime = combinar(reg.fecha, reg.entrada)
    fin: DateTime = combinar(reg.fecha, reg.salida)
    if fin < ini: fin += 1 día                 # D3: turno que pasa de medianoche
    return (ini, fin)

function validar_registro(reg: RegistroDiario) -> List[str]:
    errores: List[str] = []
    if reg.novedad in GRUPO_A or reg.novedad in GRUPO_B:
        return errores                      # congelado, no pide horas
    if reg.entrada is None or reg.salida is None:
        errores.append(f"{reg.empleado.nombre}: falta hora de entrada o salida")
        return errores
    if reg.salida == reg.entrada:
        errores.append("La salida principal no puede ser igual a la entrada")
        return errores
    (ini, fin) = inicio_fin(reg)
    for par in reg.salidas_temporales:
        (p_ini, p_fin) = ubicar_en_turno(par, ini, fin)   # le asigna fecha dentro del turno
        if p_fin <= p_ini:
            errores.append("El regreso debe ser mayor a la salida temporal")
        if not (ini < p_ini and p_fin < fin):
            errores.append("La salida temporal debe estar dentro del turno principal")
    return errores                          # vacío = válido; si no, HTTP 400

# ====== 2. Horas efectivas del día (D2) ======
function horas_efectivas(reg: RegistroDiario) -> Decimal:
    if reg.novedad in GRUPO_A: return 0
    if reg.novedad in GRUPO_B: return 0     # D1 (validado): no suma horas; su jornada es un hueco
    # D2 (validado): lo que el turno cruza de las franjas de comida del proyecto
    almuerzo: Decimal = reg.comida_personalizada ?? comida_habitual(reg.proyecto, reg.fecha, reg.entrada, reg.salida)
    (ini, fin) = inicio_fin(reg)
    ausencias: Decimal = sum(horas(p_fin - p_ini) for (p_ini, p_fin) in temporales(reg))
    return horas(fin - ini) - almuerzo - ausencias
    # Ejemplo D2: 7:00-17:00 = 10 - 1 - 1 (15:00-16:00) = 8

# ====== 3. Umbral quincenal (incluye empleado nuevo) ======
function calcular_umbral(emp: Empleado, q: Quincena) -> Decimal:
    primer: Date? = RegistroDiario.filter(empleado=emp, fecha__range=q).min("fecha")
    if primer is None: return 0
    hasta: Date = min(q.fin, emp.fecha_retiro ?? q.fin)
    dias: List[Date] = [d for d in rango(primer, hasta) if es_habil(d)]
    dias_no_rem: Set[Date] = set(RegistroDiario.filter(empleado=emp, fecha__in=dias,
                                 novedad__in={"AU", "PNR", "SANCION"}).values("fecha"))
    return sum(jornada(d) for d in dias if d not in dias_no_rem)   # ver C6

function es_habil(d: Date) -> bool:
    return d.weekday() < 5 and not Festivo.existe(d)  # lun-vie sin festivos

# ====== 4. Clasificación por franjas ======
# Cada tramo se parte en la medianoche: la parte después de las 00:00 se
# clasifica con el día calendario en que ocurre (D6, Concepto 357565 de 2008).
function clasificar_intervalo(ini: DateTime, fin: DateTime) -> Dict[TipoExtra, Decimal]:
    resultado: Dict[TipoExtra, Decimal] = {}
    for (a, b) in partir_en_medianoche(ini, fin):
        dominical: bool = a.date().weekday() == 6 or Festivo.existe(a.date())
        diurnas: Decimal = solapamiento(a, b, INICIO_DIURNO, INICIO_NOCTURNO)
        nocturnas: Decimal = horas(b - a) - diurnas
        if dominical:
            resultado[DOMINICAL_DIURNA] += diurnas; resultado[DOMINICAL_NOCTURNA] += nocturnas
        else:
            resultado[HEO_DIURNA] += diurnas;       resultado[NOCTURNA_ORD] += nocturnas
    return resultado

function candidatas_del_dia(reg: RegistroDiario) -> Dict[TipoExtra, Decimal]:
    if reg.novedad in GRUPO_A or reg.novedad in GRUPO_B: return {}
    tramos: List[(DateTime, DateTime)] = tramos_trabajados(reg)  # turno menos almuerzo (dentro de la jornada, C7) y salidas temporales
    if not es_habil(reg.fecha):                 # sábado, domingo, festivo: todo es candidato (C9)
        return sumar(clasificar_intervalo(a, b) for (a, b) in tramos)
    sobrante: Decimal = horas_efectivas(reg) - jornada(reg.fecha)   # 8.5 o 8
    if sobrante <= 0: return {}
    # Tomar las ÚLTIMAS 'sobrante' horas del turno, recorriendo hacia atrás (D8).
    # Ej.: 7:00-21:00 con jornada 8,5 + 1 almuerzo → extras desde 16:30: 2,5 HEO + 2 nocturnas.
    # Si el turno pasó de medianoche (D3), esas horas ya caen aquí como nocturnas.
    return clasificar_cola(tramos, sobrante)

# ====== 5. Proceso quincenal por empleado ======
function liquidar_empleado(emp: Empleado, q: Quincena) -> FilaInforme:
    regs: List[RegistroDiario] = RegistroDiario.filter(empleado=emp, fecha__range=q)
    umbral: Decimal = calcular_umbral(emp, q)
    total: Decimal = sum(horas_efectivas(r) for r in regs)

    # Bolsa con TODAS las extras clasificadas día a día (D8: nunca se recortan nocturnas ni dominicales)
    bolsa: Dict[TipoExtra, Decimal] = sumar(candidatas_del_dia(r) for r in regs)

    # Deuda = días AU/PNR completos + horas que faltaron en días hábiles cortos (D4, D8)
    faltantes: Decimal = sum(max(0, jornada(r.fecha) - horas_efectivas(r))
                             for r in regs if es_habil(r.fecha) and r.novedad == "ASISTENCIA")
    deuda: Decimal = sum(jornada(r.fecha) for r in regs if r.novedad in {"AU", "PNR"}) + faltantes

    huecos: Decimal = sum(jornada(r.fecha) for r in regs if r.novedad in GRUPO_B)
    # Control de calidad: el umbral del documento debe cuadrar con el cálculo día a día
    # (D1 validado: el umbral incluye los días de Grupo B, que no suman a total)
    assert total - umbral == sum(bolsa.values()) - faltantes - huecos   # los días de sanción salen del umbral (D9)

    # Nivelación: SOLO HEO paga deuda; nocturnas, dominicales y festivas nunca (D4, D8); sanciones fuera
    pago: Decimal = min(bolsa[HEO_DIURNA], deuda)
    bolsa[HEO_DIURNA] -= pago               # Escenario A si deuda queda en 0
    deuda -= pago                           # Escenario B si deuda > 0

    # D1 (validado): el hueco del Grupo B lo cubren las HEO sobrantes; si no alcanzan, no se debe nada
    bolsa[HEO_DIURNA] -= min(bolsa[HEO_DIURNA], huecos)

    # Saldo histórico: después de la nivelación, aislado
    for bloque in SaldoHistorico.filter(empleado=emp, quincena=q, sentido="FAVOR"):
        bolsa[bloque.tipo] += bloque.horas
    novedades_deducir: List[str] = [
        f"Al empleado se le deberá deducir {b.horas} horas del tipo: {b.tipo.label}"
        for b in SaldoHistorico.filter(empleado=emp, quincena=q, sentido="CONTRA")
    ] + novedades_prestamos(emp, q)

    return FilaInforme(emp.nombre_completo, bolsa, resumen_novedades(regs),
                       dias_retiro(emp, q), deuda, novedades_deducir)

# ====== 6. Endpoint del informe ======
function generar_informe(request, proyecto_id: int, q: Quincena) -> Response:
    faltantes: List[Date] = fechas_sin_registro(proyecto_id, q)
    if faltantes:
        return JsonResponse({"error": "Fechas incompletas", "fechas": faltantes}, status=409)
    with transaction.atomic():
        filas: List[FilaInforme] = [liquidar_empleado(e, q)
                                    for e in empleados_con_registro(proyecto_id, q)]
    return render("asistencia/informe_quincenal.html", {"filas": filas})
```

---

## 5. Explicación paso a paso (para aprender)

**Por qué el cálculo es quincenal y no diario.** Si un trabajador hace 10 h el lunes y 7 h el martes, día a día parecería que tiene 1,6 h extra el lunes. Pero en el consolidado compensó: 17 h contra 16,8 h de umbral → solo 0,2 h extra. Por eso el documento usa el umbral quincenal: evita pagar extras a quien en realidad no completó su jornada.

**Ejemplo numérico** (quincena con 10 días hábiles: 8 de lunes a jueves y 2 viernes; jornada D1):
1. Umbral completo: 8 × 8,5 + 2 × 8 = **84 h**.
2. El empleado faltó (AU) un martes y trabajó los otros 9 días hábiles con 9,5 h efectivas cada uno = **85,5 h**.
3. Umbral descontando el AU: 84 − 8,5 = **75,5 h**.
4. Excedente: 85,5 − 75,5 = **10 h** (todas HEO diurnas, porque fueron entre semana de día).
5. Deuda: el martes AU = **8,5 h**.
6. Nivelación: 10 ≥ 8,5 → Escenario A. HEO a pagar = **1,5 h**, deuda = 0.

**Mismo empleado, pero sus extras son de domingo (D4):** falta el martes, cumple exacto los otros 9 días hábiles (7 × 8,5 + 2 × 8 = 75,5 h) y trabaja 8 h un domingo. Total interno 83,5 h (el del cuadre). En la columna «Horas laborales totales» del informe salen **75,5 h**: las 8 h del domingo no se suman (D12).
- Excedente: 83,5 − 75,5 = **8 h dominicales diurnas** → se pagan.
- Deuda: **8,5 h**. HEO disponibles = 0, porque las dominicales no pagan deuda → Escenario B → **se deducen 8,5 h**.
- Informe: 8 h dominicales a pagar y 8,5 h a deducir.

Lección para el código: la nivelación **solo** toca `bolsa[HEO_DIURNA]`. Si por error se sumara toda la bolsa, el domingo pagaría el martes y la empresa estaría liquidando mal.

**Patrones de diseño aplicables:**
- **Strategy** para la clasificación: cada tipo de extra es una estrategia (`es_dominical`, franja). Si mañana cambia la franja nocturna, solo se toca una clase.
- **Service layer** (`asistencia/services/liquidacion.py`): la lógica no va en la vista ni en el modelo; así se puede probar con tests unitarios sin HTTP.
- **Observer** (signal `post_save` sobre `ParametroGlobal` → tarea Celery de correo).
- **Repository simple** para festivos (`Festivo.existe(fecha)`), así no se acopla a una librería externa.

**Modelos nuevos sugeridos** (app `asistencia`): `RegistroDiario`, `EntradaSalidaMultiple`, `Festivo`, `ParametroGlobal` (con historial de vigencia), `SaldoHistorico`, `Prestamo`. Y en `personal.Empleado`: `estado` y `fecha_retiro`.
