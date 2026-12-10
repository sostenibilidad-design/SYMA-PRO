# Diferencias entre el código y `docs/horas_extra.md` (D1–D11)

**Fecha:** 10/12/2026 · **Rama:** `feature/registro-entrada-salida`
**Cómo se obtuvo:** revisión de `registro_asistencia/liquidacion.py` y `registro_asistencia/views.py`, más los tests de
caracterización `registro_asistencia/tests/test_liquidacion.py`, que dejan fijado el resultado ACTUAL (los tests de
cada diferencia llevan «DIFERENCIA» en su descripción).

**Estado:** las diferencias se validaron con nómina el 10/12/2026 (ver «Decisiones de nómina» abajo). D1 y D2: el
código es correcto y `docs/horas_extra.md` ya se actualizó. D8 y D10: el documento es correcto; se corrigen en los
ítems 14 y 15. D11 queda como está. D3 se corrige en el ítem 4 (bugs del paso 5).

## Decisiones de nómina (10/12/2026)

| Decisión | Cuál es la regla correcta | Qué se hace |
|---|---|---|
| D1 Grupo B | **El código.** Vacaciones, incapacidad, licencia y permiso remunerado no suman horas; el sábado trabajado cubre el hueco y no genera extras. | `horas_extra.md` actualizado. El código no cambia. |
| D2 Almuerzo | **El código.** Solo se resta lo que el turno cruza de las franjas de comida. | `horas_extra.md` actualizado. El código no cambia. |
| D8 Salidas temporales | **El documento.** Las extras siguen siendo las horas que pasan la jornada, pero al ubicarlas desde el final del turno hacia atrás se saltan los tramos de salida temporal. Ej.: lunes 7:00–21:00, almuerzo 12–13, salida 19:30–20:30 → 2,5 h diurnas + 1 h nocturna. | Ítem 14: corregir `extras_del_dia`. El test `test_salida_temporal_en_la_cola_del_turno` cambia a propósito a 2,5 h diurnas + 1 h nocturna. |
| D10 Históricas | **El documento.** Máximo 4 bloques por empleado y por quincena, sin repetir el tipo. | Ítem 15: validar el límite por quincena. |
| D11 Jornada | Se queda como está. | Ningún cambio: la jornada sigue en el código (`JORNADAS_POR_DEFECTO`) y no hay correo. |

## Resumen

| Decisión | ¿Coincide? | Se trata en |
|---|---|---|
| D1 Jornada y Grupo B | ✅ Validado: el código es correcto | — (documento actualizado) |
| D2 Almuerzo y salidas temporales | ✅ Validado: el código es correcto | — (documento actualizado) |
| D3 Turnos que pasan de medianoche | ❌ Parcial | Ítem 4 |
| D4 Deuda solo con HEO | ✅ | — |
| D5 Sábado | ✅ | — |
| D6 Madrugada hacia domingo o festivo | ✅ | — |
| D7 Sin dinero | ✅ | — |
| D8 Extras al final del turno | ❌ Parcial: el documento es correcto | Ítem 14 |
| D9 Sanción | ✅ | — |
| D10 Horas históricas | ❌ El documento es correcto | Ítem 15 |
| D11 Quién cambia la jornada | ❌ Parcial: se queda como está | — |

HEO = hora extra ordinaria diurna.

## Detalle (reporte original, antes de la validación con nómina)

| Decisión | Qué dice el documento | Qué hace el código |
|---|---|---|
| **D1** Jornada y Grupo B | 8,5 h de lunes a jueves y 8 h el viernes. El Grupo B (incapacidad, permiso remunerado, licencia, vacaciones) recibe la jornada de ese día como horas trabajadas: suma a las horas totales y no toca las extras. | La jornada sí es 8,5 / 8 h (`liquidacion.py:53`). El día de Grupo B no suma a las horas totales y deja un «hueco» que se paga con las HEO sobrantes (`liquidacion.py:269-271` y `293`). Ejemplo: vacaciones el martes y 4,5 h HEO el sábado → el código paga 0 h; según el documento se pagarían 4,5 h. Ninguna decisión D1–D11 describe ese hueco. |
| **D2** Almuerzo y salidas temporales | `(salida − entrada) − almuerzo − salidas temporales`. Almuerzo fijo de 1 h, o 1,5 h en Ciudadela Andina, guardado como campo del Proyecto. Solo cambia si el empleado pasa por «Gestión de comidas». | La fórmula y la resta de salidas temporales coinciden (el ejemplo 7:00–17:00 da 8 h). El almuerzo no es fijo: solo se resta lo que el turno cruza de las franjas fijas en el código, 12:00–13:00 y en Ciudadela también 8:00–8:30 (`liquidacion.py:57-60`). Salir a las 12:00 resta 0 h; un turno de 9:00 a 17:00 en Ciudadela resta 1 h, no 1,5 h. No existe el campo en el Proyecto. |
| **D3** Turnos que pasan de medianoche | Se permiten: si la salida es menor que la entrada, es del día siguiente. Según la sección 1.2, entrada igual a salida bloquea el avance. | Los turnos que pasan de medianoche sí funcionan (`liquidacion.py:115-121`). Entrada igual a salida solo se bloquea al actualizar un registro (`views.py:1212`). En el asistente (pasos 2, 3 y 5, `views.py:992-1003`) no se revisa: se guarda un turno de 0 h, que en un día hábil queda como jornada completa faltante. |
| **D4** Deuda solo con HEO | La deuda por ausentismo o permiso no remunerado solo la pagan las HEO. Las nocturnas, dominicales y festivas no. | Igual (`liquidacion.py:286-289`). Los escenarios A y B del documento dan lo mismo en los tests. |
| **D5** Sábado | El sábado no es día hábil; sus horas son extras ordinarias y sí pagan deuda (ejemplo de Carlos: queda debiendo 4 h). | Igual (en el test, el ejemplo de Carlos da 4 h). |
| **D6** Madrugada hacia domingo o festivo | Cada tramo se clasifica por el día calendario en que se trabaja. | Igual: el turno se parte en la medianoche (`liquidacion.py:178-199`). |
| **D7** Sin dinero | El informe muestra solo horas, no valores en pesos. | Igual. |
| **D8** Extras al final del turno | Las extras son las últimas horas **trabajadas** del día, sin contar las salidas temporales (`clasificar_cola(tramos_trabajados)`). | Coincide sin salidas temporales (el ejemplo de 7:00 a 21:00 da 2,5 h HEO + 2 h nocturnas). Con una salida temporal al final, el código toma el final del turno de corrido, incluida la salida (`liquidacion.py:225`). Ejemplo: 7:00–21:00 con salida de 19:30 a 20:30 → el código da 1,5 h HEO + 2 h nocturnas; el documento, 2,5 h HEO + 1 h nocturna. |
| **D9** Sanción | No se paga, no se compensa con ninguna extra, no entra a la deuda ni al umbral y sale como «día no pagado». | Igual (`liquidacion.py:274-275` y `299`). |
| **D10** Horas históricas | Máximo 4 bloques por empleado **y quincena**, sin repetir el tipo, en pendientes y en deducciones. | El límite de 4 y lo de no repetir el tipo se revisan **por día** (`views.py:888-895` y `1259-1276`). En una quincena se pueden acumular más de 4 bloques del mismo tipo, y la liquidación los suma todos. No se revisó si el selector oculta los tipos ya usados. |
| **D11** Quién cambia la jornada | La jornada la cambia solo el programador; vive en la base de datos (`JornadaDia`) y se edita desde el admin. Además, cambiar el parámetro envía un correo (sección 1.8). | La jornada está fija en el código; `JornadaDia` se creó y se borró después (migraciones 0005 y 0007). No hay correo. Coincide solo en que únicamente el programador la cambia. |

## Fuera de las decisiones: umbral (sección 4, `calcular_umbral`)
- **Documento:** el umbral cuenta todos los días hábiles desde el primer registro del empleado.
- **Código:** solo cuenta los días en que el empleado tiene Asistencia o Grupo B. Un día hábil sin registro de esa persona no genera deuda ni entra al umbral.
- El documento tampoco dice qué hacer con ese día, así que es un vacío más que una contradicción. Hoy solo afecta al control de cuadre: no cambia las horas pagadas.

## Lo que coincide
D4, D5, D6, D7 y D9, el umbral para empleados nuevos (sección 1.4) y el saldo histórico (pendientes que se suman al final y deducciones que solo avisan, sección 1.7).
