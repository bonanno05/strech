"""Etiquetas propias para las plantillas del panel.

Django permite agregarle etiquetas al lenguaje de plantillas. Aca hay una
sola: el encabezado de tabla con la flecha para ordenar.

Esta aca y no copiada en cada plantilla por el mismo motivo por el que
listados.py existe: el encabezado es identico en las cuatro tablas del panel,
y una flecha mal dibujada en una sola de ellas seria un error dificil de
notar.
"""

from django import template

from gestion.listados import direccion_cambiando, direccion_ordenando_por

register = template.Library()


@register.inclusion_tag('panel/partes/encabezado_ordenable.html',
                        takes_context=True)
def encabezado_ordenable(context, columna, titulo, alineacion=''):
    """Dibuja un encabezado de tabla que se puede clickear para ordenar.

    Se usa asi, dentro de la fila de encabezados:

        {% encabezado_ordenable 'fecha' 'Fecha' %}

    Decide tres cosas:

    - si esta columna es la que ordena la tabla en este momento;
    - para que lado apunta la flecha;
    - a que direccion tiene que llevar el enlace.

    La regla del enlace, que es la de cualquier tabla: si la columna ya es la
    que ordena, el clic invierte el sentido; si no, empieza ascendente. Cual
    es el orden con el que la pantalla abre lo decide la vista, no el clic.
    """
    orden = context['orden']
    peticion = context['request']

    es_la_columna_activa = (orden.columna == columna)

    if es_la_columna_activa:
        proximo_descendente = not orden.descendente
    else:
        proximo_descendente = False

    direccion = direccion_ordenando_por(peticion.GET, columna,
                                        proximo_descendente)

    return {
        'titulo': titulo,
        'alineacion': alineacion,
        'activa': es_la_columna_activa,
        'descendente': orden.descendente,
        'direccion': direccion,
    }


@register.simple_tag(takes_context=True)
def direccion_con(context, clave, valor):
    """Devuelve la direccion que resulta de cambiar un parametro del filtro.

    Se usa en los enlaces de las solapas:

        <a href="{% direccion_con 'estado' 'pendiente' %}">Pendientes</a>

    Sirve para que al cambiar de solapa no se pierda el orden elegido, ni
    ningun otro filtro que estuviera puesto.
    """
    peticion = context['request']
    return '?' + direccion_cambiando(peticion.GET, clave, valor)
