"""Como se muestran los numeros y los importes en pantalla.

Esta aparte de panel_extras.py porque esto lo usan las dos mitades del
sistema: el catalogo publico y el panel del vendedor muestran los mismos
precios y tienen que mostrarlos igual.

El problema que resuelve: la base guarda 28000.00 y el navegador lo escribia
tal cual, con la moneda adelante, quedando "ARS 28000,00". Asi no se escribe
plata en ningun lado y cuesta leerlo de un vistazo: hay que contar los ceros.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import template

register = template.Library()


# Como se escribe cada moneda delante del numero.
#
# El peso lleva solo el signo. El dolar lleva "US$" y no "U$S" ni "$": el
# catalogo tiene precios en las dos monedas al mismo tiempo, asi que la
# diferencia tiene que verse de un vistazo y no dar lugar a confusion.
SIMBOLOS = {
    'ARS': '$',
    'USD': 'US$',
}


def separar_miles(entero):
    """Pone un punto cada tres digitos, de derecha a izquierda.

        28000   ->  28.000
        1234567 ->  1.234.567

    Se hace a mano y no con el formato que trae Python porque ese depende de
    la configuracion regional de la maquina donde corre el sistema. En la
    computadora del vendedor puede estar en una y en el servidor en otra, y
    los precios se verian distintos en cada lado sin que nadie lo haya pedido.
    """
    texto = str(entero)
    grupos = []

    while len(texto) > 3:
        grupos.insert(0, texto[-3:])
        texto = texto[:-3]

    grupos.insert(0, texto)

    return '.'.join(grupos)


@register.filter
def precio(monto, moneda=''):
    """Escribe un importe como se escribe la plata.

    Se usa asi en las plantillas:

        {{ producto.precio|precio:producto.moneda }}

    Y queda:

        28000.00  con ARS  ->  $ 28.000
        185.00    con USD  ->  US$ 185
        1250.50   con ARS  ->  $ 1.250,50

    Los centavos se muestran solo cuando los hay. Un precio terminado en
    coma cero no aporta nada y hace mas largo el numero.

    Si lo que llega no es un numero se devuelve tal cual, sin romper la
    pagina: una plantilla no es lugar para que explote nada.
    """
    if monto is None or monto == '':
        return ''

    try:
        cantidad = Decimal(monto)
    except (InvalidOperation, TypeError, ValueError):
        return monto

    cantidad = cantidad.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    # El signo se saca antes de separar los miles y se vuelve a poner al
    # final, para que no quede en el medio del numero.
    es_negativo = cantidad < 0
    if es_negativo:
        cantidad = -cantidad

    entero, punto, centavos = str(cantidad).partition('.')

    numero = separar_miles(entero)

    if centavos != '00':
        numero = numero + ',' + centavos

    # Una moneda que no este en la lista se muestra como vino. Es preferible
    # a esconderla: si manana se agrega una tercera, se va a ver que falta
    # agregarla aca.
    simbolo = SIMBOLOS.get(moneda, moneda)

    if simbolo != '':
        numero = simbolo + ' ' + numero

    if es_negativo:
        numero = '-' + numero

    return numero
