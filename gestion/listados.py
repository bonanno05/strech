"""Logica compartida por las pantallas de listado del panel.

Las cinco listas del panel -pedidos, productos, clientes, reparaciones y
plantillas- resuelven los mismos tres problemas:

1. armar las solapas de filtro, con su numero y su enlace;
2. decidir por que columna se ordena la tabla, segun lo que venga en la
   direccion, sin aceptar cualquier cosa;
3. conservar los parametros que ya estaban al cambiar uno.

Estaba escrito una vez por pantalla. Aca esta escrito una sola vez.

El modulo esta dividido en tres partes, en el orden en que se apoyan una en
otra: las direcciones, las solapas y el orden.
"""

from django.db.models import Count


# ---------------------------------------------------------------------------
# 1. DIRECCIONES
#
# Todo lo que se elige en una lista -el filtro, el orden, la busqueda- viaja
# en la direccion del navegador, despues del signo de pregunta. Cambiar una
# cosa sin borrar las demas es el problema que resuelve esta parte.
# ---------------------------------------------------------------------------

def direccion_cambiando(parametros, clave, valor):
    """Arma la direccion que resulta de cambiar un solo parametro.

    Devuelve lo que va despues del signo de pregunta, conservando todos los
    demas parametros que ya estaban.

    Conservarlos es el punto de esta funcion. Si el vendedor filtro los
    pedidos por "pendientes", los ordeno por importe y despues pasa a la
    solapa "confirmados", el orden que eligio no se tiene que perder.
    Escribir los enlaces a mano en la plantilla hacia justamente eso: cada
    enlace llevaba su parametro y borraba los otros.
    """
    # request.GET no se puede modificar. copy() devuelve una version que si.
    copia = parametros.copy()
    copia[clave] = valor
    return copia.urlencode()


# ---------------------------------------------------------------------------
# 2. SOLAPAS DE FILTRO
#
# Cada lista del panel se filtra con una fila de solapas: "Todos",
# "Pendientes", "Confirmados". Cada solapa muestra cuantos registros le
# corresponden.
#
# Una pantalla declara sus solapas una sola vez, como una lista de tres
# elementos por solapa: el valor que viaja en la direccion, el texto que se
# muestra y la condicion que la define.
#
#     SOLAPAS_PEDIDOS = [
#         ('pendiente', 'Pendientes', Q(estado='pendiente')),
#         ('confirmado', 'Confirmados', Q(estado='confirmado')),
#     ]
#
# De esa unica declaracion salen los numeros y los enlaces.
# ---------------------------------------------------------------------------

def contar_solapas(modelo, filtros):
    """Cuenta cuantos registros entran en cada solapa, en una sola consulta.

    'filtros' asocia el nombre de cada solapa con su condicion, escrita como
    un objeto Q. Devuelve un diccionario con la cantidad de cada una, mas la
    clave 'todos' con el total sin filtrar.

    Antes cada pantalla hacia una consulta por solapa: cinco consultas para
    dibujar cinco numeros. Aca se arma una sola, porque Count admite recibir
    su condicion por separado y entonces la base cuenta todo de una pasada.
    """
    # Se arma un diccionario de cuentas y despues se le pasa a aggregate.
    # Hay que pasarlo desarmado, con los dos asteriscos, porque aggregate
    # espera cada cuenta como un argumento con nombre, y los nombres de las
    # solapas no se conocen hasta que esta funcion se ejecuta.
    cuentas = {}

    for nombre in filtros:
        cuentas[nombre] = Count('id', filter=filtros[nombre])

    cuentas['todos'] = Count('id')

    return modelo.objects.aggregate(**cuentas)


def armar_solapas(parametros, clave, opciones, elegida, conteos):
    """Prepara las solapas, listas para que la plantilla solo las dibuje.

    Devuelve una lista de diccionarios con las cuatro cosas que la plantilla
    necesita de cada solapa: el texto, el numero, si es la que esta elegida y
    a que direccion lleva.

    Existe para que la plantilla no tenga que decidir nada. Antes cada solapa
    estaba escrita a mano en el HTML, con su condicion y su enlace repetidos:
    cinco bloques casi iguales en pedidos, tres en productos, tres en
    clientes. Un numero mal puesto en uno solo de ellos era un error que no
    se notaba a simple vista.
    """
    solapas = []

    for valor, etiqueta in opciones:
        solapa = {
            'etiqueta': etiqueta,
            'cantidad': conteos.get(valor, 0),
            'activa': (valor == elegida),
            'direccion': '?' + direccion_cambiando(parametros, clave, valor),
        }
        solapas.append(solapa)

    return solapas


def resolver_solapas(modelo, definicion, parametros, clave, elegida):
    """Cuenta y prepara las solapas de una lista, de una sola declaracion.

    Es la funcion que usan las vistas. Recibe la declaracion de la pantalla
    -el valor, el texto y la condicion de cada solapa- y devuelve las solapas
    terminadas.

    La solapa 'todos' se agrega sola, al principio, y no se declara en ningun
    lado: siempre significa lo mismo, que no hay filtro puesto.
    """
    filtros = {}
    opciones = [('todos', 'Todos')]

    for valor, etiqueta, condicion in definicion:
        filtros[valor] = condicion
        opciones.append((valor, etiqueta))

    conteos = contar_solapas(modelo, filtros)

    return armar_solapas(parametros, clave, opciones, elegida, conteos)


# ---------------------------------------------------------------------------
# 3. ORDEN DE LAS COLUMNAS
#
# Las tablas del panel se ordenan clickeando el encabezado. La columna
# elegida viaja en la direccion como ?orden=fecha, o ?orden=-fecha para el
# orden descendente, que es como lo escribe Django.
# ---------------------------------------------------------------------------

class Orden:
    """El ordenamiento elegido para una tabla.

    Guarda las tres cosas que hacen falta:

    - 'columna' es el nombre corto que viaja en la direccion ('fecha');
    - 'descendente' dice si va del mayor al menor;
    - 'campo' es como lo escribe Django para order_by ('-fecha').

    La plantilla usa las dos primeras, para dibujar la flecha en el
    encabezado correcto y apuntando para el lado correcto. La vista usa la
    tercera.
    """

    def __init__(self, columna, descendente, campo):
        self.columna = columna
        self.descendente = descendente
        self.campo = campo

    def valor(self):
        """Como se escribe este orden en la direccion: 'fecha' o '-fecha'.

        Lo usan los formularios de busqueda, que lo mandan en un campo oculto
        para que al buscar no se pierda el orden que estaba elegido.
        """
        if self.descendente:
            return '-' + self.columna

        return self.columna


def partir_valor_de_orden(valor):
    """Separa 'fecha' o '-fecha' en el nombre de la columna y el sentido.

    Devuelve dos cosas: el nombre sin el guion, y si el orden es descendente.
    El guion adelante es la forma en que Django escribe el orden descendente,
    y aca se usa la misma para no inventar una segunda notacion.
    """
    if valor.startswith('-'):
        return valor[1:], True

    return valor, False


def elegir_orden(valor_recibido, columnas, orden_por_defecto):
    """Traduce el parametro 'orden' de la direccion a un ordenamiento real.

    'columnas' asocia el nombre corto que viaja en la direccion con el campo
    verdadero del modelo:

        columnas = {'fecha': 'fecha', 'importe': 'importe_total'}

    Los dos nombres no siempre coinciden, y esta bien que no coincidan: la
    direccion muestra un nombre entendible y la base usa el suyo.

    'orden_por_defecto' se escribe igual que lo que llega por la direccion,
    con su guion si corresponde: '-fecha' para que los pedidos abran con el
    mas nuevo arriba, 'producto' para que la lista de productos abra de la A
    a la Z. Asi cada pantalla elige su sentido sin que haga falta un
    parametro aparte.

    Solo se aceptan nombres que figuren en 'columnas'. Si llega cualquier otra
    cosa se usa el orden por defecto. Esto no es prolijidad: sin la lista
    blanca, cualquiera podria ordenar la tabla por un campo que no deberia
    ver, escribiendolo a mano en la direccion del navegador.
    """
    nombre, descendente = partir_valor_de_orden(valor_recibido)

    if nombre not in columnas:
        nombre, descendente = partir_valor_de_orden(orden_por_defecto)

    campo = columnas[nombre]
    if descendente:
        campo = '-' + campo

    return Orden(nombre, descendente, campo)


def direccion_ordenando_por(parametros, columna, descendente):
    """Arma la direccion que hay que seguir para ordenar por una columna."""
    if descendente:
        valor = '-' + columna
    else:
        valor = columna

    return direccion_cambiando(parametros, 'orden', valor)
