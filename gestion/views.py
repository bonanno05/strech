import random
import secrets
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .listados import (
    armar_solapas,
    contar_solapas,
    elegir_orden,
    resolver_solapas,
)

from .forms import (
    FormularioCliente,
    FormularioPlantilla,
    FormularioProducto,
    FormularioReparacion,
)
from .models import (
    CAMPOS_POR_TIPO,
    CambioEstado,
    Categoria,
    Cliente,
    DetallePedido,
    Pedido,
    PlantillaMensaje,
    Producto,
    Reparacion,
)


# El carrito se guarda en la sesion del navegador, no en la base de datos.
# Recien se convierte en Pedido cuando el cliente lo envia.
# Es un diccionario donde la clave es el id del producto (como texto, porque
# la sesion solo admite texto) y el valor es la cantidad.
CLAVE_CARRITO = 'carrito'

# En la sesion tambien se guarda que cliente inicio sesion. Se guarda solo el
# id: los datos se vuelven a buscar en cada peticion, asi que si la cuenta se
# desactiva deja de funcionar enseguida.
CLAVE_CLIENTE = 'cliente_id'


def cliente_actual(request):
    """Devuelve el Cliente que inicio sesion, o None si no hay nadie."""
    cliente_id = request.session.get(CLAVE_CLIENTE)
    if cliente_id is None:
        return None

    cliente = Cliente.objects.filter(pk=cliente_id, activo=True).first()
    return cliente


def datos_del_cliente(request):
    """Deja el cliente disponible en todas las plantillas, sin pasarlo a mano.

    Se registra en settings.py, dentro de context_processors.
    """
    datos = {
        'cliente': cliente_actual(request),
    }
    return datos


def leer_carrito(request):
    carrito = request.session.get(CLAVE_CARRITO)
    if carrito is None:
        carrito = {}
    return carrito


def guardar_carrito(request, carrito):
    request.session[CLAVE_CARRITO] = carrito
    request.session.modified = True


def moneda_del_carrito(carrito):
    """Devuelve la moneda de los productos que ya estan en el carrito.

    Si el carrito esta vacio devuelve texto vacio.
    """
    for texto_id in carrito:
        producto = Producto.objects.filter(pk=int(texto_id)).first()
        if producto is not None:
            return producto.moneda
    return ''


def cantidad_pedida(request, cantidad_actual):
    """Interpreta cuanta cantidad quiere el cliente para una linea del carrito.

    El carrito ofrece dos maneras de cambiar una cantidad, y las dos terminan
    aca:

    - los botones de menos y mas envian 'ajuste', con el valor '-1' o '1', y
      la cantidad nueva se calcula sobre la que ya habia;
    - el campo numerico envia 'cantidad', con el numero final escrito a mano.

    Se admiten las dos porque los botones son lo comodo para sumar de a uno, y
    el campo es lo que sirve para escribir una cantidad grande de una sola vez.

    Si lo que llega no se entiende, devuelve la cantidad que ya habia: un dato
    mal formado no cambia nada. Escribir un cero si cuenta como entendido, y
    significa quitar la linea.
    """
    texto_ajuste = request.POST.get('ajuste', '')

    if texto_ajuste == '1':
        return cantidad_actual + 1

    if texto_ajuste == '-1':
        return cantidad_actual - 1

    texto_cantidad = request.POST.get('cantidad', '')
    if texto_cantidad.isdigit():
        return int(texto_cantidad)

    return cantidad_actual


def armar_resumen(carrito):
    """Convierte el carrito de la sesion en datos listos para mostrar."""
    lineas = []
    total = Decimal('0.00')
    moneda = ''

    for texto_id, cantidad in carrito.items():
        producto = Producto.objects.filter(pk=int(texto_id), activo=True).first()
        if producto is None:
            continue

        subtotal = producto.precio * cantidad
        total = total + subtotal
        moneda = producto.moneda

        linea = {
            'producto': producto,
            'cantidad': cantidad,
            'subtotal': subtotal,
        }
        lineas.append(linea)

    resumen = {
        'lineas': lineas,
        'total': total,
        'moneda': moneda,
    }
    return resumen


def bienvenida(request):
    """Pantalla de entrada del sitio.

    No hace nada: muestra el nombre y dos caminos, el catalogo para el
    cliente y el panel para el vendedor. No tiene vista propia en el sentido
    de que no consulta la base ni recibe datos.

    Existe por un motivo de presentacion: la direccion raiz del sistema
    mostraba directamente el catalogo, y entonces el sistema no se presentaba
    nunca. Quien entra por primera vez no sabia que estaba mirando.
    """
    return render(request, 'bienvenida.html', {})


def catalogo(request):
    # Solo se muestran los productos activos. Los dados de baja siguen en la
    # base de datos porque figuran en pedidos ya concretados.
    productos = Producto.objects.filter(activo=True)

    # select_related trae la categoria de cada producto en la misma consulta.
    # Sin esto, la plantilla haria una consulta extra por cada producto al
    # mostrar el nombre de su categoria.
    productos = productos.select_related('categoria')

    # El filtro de categoria llega en la direccion y siempre es texto.
    # Se convierte a numero para poder compararlo despues en la plantilla.
    categoria_activa = 0
    texto_categoria = request.GET.get('categoria', '')
    if texto_categoria.isdigit():
        categoria_activa = int(texto_categoria)
        productos = productos.filter(categoria_id=categoria_activa)

    busqueda = request.GET.get('q', '')
    busqueda = busqueda.strip()
    if busqueda:
        productos = productos.filter(nombre__icontains=busqueda)

    # Los destacados van primero, y dentro de cada grupo manda el nombre.
    #
    # El menos adelante del campo invierte el orden. Un booleano ordena falso
    # antes que verdadero, asi que sin el menos los destacados quedarian al
    # final, que es justo lo contrario de lo que se busca.
    productos = productos.order_by('-destacado', 'nombre')
    categorias = Categoria.objects.order_by('nombre')

    datos = {
        'productos': productos,
        'categorias': categorias,
        'categoria_activa': categoria_activa,
        'busqueda': busqueda,
    }
    return render(request, 'catalogo.html', datos)


def producto_detalle(request, producto_id):
    producto = get_object_or_404(Producto, pk=producto_id, activo=True)

    datos = {
        'producto': producto,
    }
    return render(request, 'producto_detalle.html', datos)


def carrito(request):
    carrito_guardado = leer_carrito(request)
    resumen = armar_resumen(carrito_guardado)

    datos = {
        'lineas': resumen['lineas'],
        'total': resumen['total'],
        'moneda': resumen['moneda'],
    }
    return render(request, 'carrito.html', datos)


def agregar_al_carrito(request, producto_id):
    if request.method != 'POST':
        return redirect('producto_detalle', producto_id=producto_id)

    producto = get_object_or_404(Producto, pk=producto_id, activo=True)
    carrito_guardado = leer_carrito(request)

    # Un pedido admite una sola moneda, porque el sistema no convierte divisas.
    moneda_actual = moneda_del_carrito(carrito_guardado)
    if moneda_actual != '' and moneda_actual != producto.moneda:
        messages.error(
            request,
            'El carrito ya tiene productos en ' + moneda_actual + '. '
            'Para pedir productos en ' + producto.moneda + ' hay que hacer otro pedido.'
        )
        return redirect('producto_detalle', producto_id=producto.id)

    cantidad_pedida = 1
    texto_cantidad = request.POST.get('cantidad', '1')
    if texto_cantidad.isdigit():
        cantidad_pedida = int(texto_cantidad)

    if cantidad_pedida < 1:
        cantidad_pedida = 1

    clave = str(producto.id)
    cantidad_actual = carrito_guardado.get(clave, 0)
    cantidad_nueva = cantidad_actual + cantidad_pedida

    if cantidad_nueva > producto.stock:
        messages.error(
            request,
            'No hay stock suficiente. Quedan ' + str(producto.stock) + ' unidades.'
        )
        return redirect('producto_detalle', producto_id=producto.id)

    carrito_guardado[clave] = cantidad_nueva
    guardar_carrito(request, carrito_guardado)

    messages.success(request, producto.nombre + ' se agregó al carrito.')
    return redirect('carrito')


def actualizar_carrito(request, producto_id):
    if request.method != 'POST':
        return redirect('carrito')

    producto = get_object_or_404(Producto, pk=producto_id, activo=True)
    carrito_guardado = leer_carrito(request)

    clave = str(producto.id)
    cantidad_actual = carrito_guardado.get(clave, 0)
    cantidad_nueva = cantidad_pedida(request, cantidad_actual)

    if cantidad_nueva < 1:
        carrito_guardado.pop(clave, None)
        guardar_carrito(request, carrito_guardado)
        messages.success(request, producto.nombre + ' se quitó del carrito.')
        return redirect('carrito')

    if cantidad_nueva > producto.stock:
        messages.error(
            request,
            'No hay stock suficiente. Quedan ' + str(producto.stock) + ' unidades.'
        )
        return redirect('carrito')

    carrito_guardado[clave] = cantidad_nueva
    guardar_carrito(request, carrito_guardado)

    messages.success(request, 'Se actualizó la cantidad.')
    return redirect('carrito')


def quitar_del_carrito(request, producto_id):
    if request.method != 'POST':
        return redirect('carrito')

    carrito_guardado = leer_carrito(request)
    clave = str(producto_id)
    carrito_guardado.pop(clave, None)
    guardar_carrito(request, carrito_guardado)

    messages.success(request, 'Se quitó el producto del carrito.')
    return redirect('carrito')


def registro(request):
    if cliente_actual(request) is not None:
        return redirect('catalogo')

    if request.method != 'POST':
        return render(request, 'cuenta/registro.html', {})

    nombre = request.POST.get('nombre', '').strip()
    apellido = request.POST.get('apellido', '').strip()
    whatsapp = request.POST.get('whatsapp', '').strip()
    correo = request.POST.get('correo', '').strip()
    contrasena = request.POST.get('contrasena', '')
    repetir_contrasena = request.POST.get('repetir_contrasena', '')

    errores = []

    if nombre == '':
        errores.append('Falta el nombre.')

    if apellido == '':
        errores.append('Falta el apellido.')

    if whatsapp == '':
        errores.append('Falta el número de WhatsApp.')
    else:
        ya_existe = Cliente.objects.filter(whatsapp=whatsapp).exists()
        if ya_existe:
            errores.append('Ya hay una cuenta registrada con ese número.')

    if correo == '':
        errores.append('Falta el correo electrónico.')

    if len(contrasena) < 8:
        errores.append('La contraseña necesita al menos 8 caracteres.')

    if contrasena != repetir_contrasena:
        errores.append('Las dos contraseñas no coinciden.')

    if errores:
        # Se devuelven los valores escritos para no obligar a cargarlos de nuevo.
        # La contrasena no se devuelve nunca.
        datos = {
            'errores': errores,
            'nombre': nombre,
            'apellido': apellido,
            'whatsapp': whatsapp,
            'correo': correo,
        }
        return render(request, 'cuenta/registro.html', datos)

    cliente = Cliente()
    cliente.nombre = nombre
    cliente.apellido = apellido
    cliente.whatsapp = whatsapp
    cliente.correo = correo
    # make_password convierte la contrasena en un hash. Lo que se guarda no
    # permite recuperar la contrasena original (RNF-13).
    cliente.contrasena = make_password(contrasena)
    cliente.save()

    request.session[CLAVE_CLIENTE] = cliente.id

    messages.success(request, 'Tu cuenta quedó creada.')
    return redirect('catalogo')


def ingresar(request):
    if cliente_actual(request) is not None:
        return redirect('catalogo')

    if request.method != 'POST':
        return render(request, 'cuenta/ingresar.html', {})

    whatsapp = request.POST.get('whatsapp', '').strip()
    contrasena = request.POST.get('contrasena', '')

    cliente = Cliente.objects.filter(whatsapp=whatsapp, activo=True).first()

    # Se responde lo mismo si el numero no existe, si la cuenta no tiene
    # contrasena o si la contrasena esta mal. Asi nadie puede averiguar que
    # numeros tienen cuenta probando de a uno.
    contrasena_correcta = False
    if cliente is not None and cliente.contrasena:
        contrasena_correcta = check_password(contrasena, cliente.contrasena)

    if not contrasena_correcta:
        datos = {
            'error': 'El número o la contraseña no son correctos.',
            'whatsapp': whatsapp,
        }
        return render(request, 'cuenta/ingresar.html', datos)

    # Al iniciar sesion se renueva el identificador de sesion, para que un
    # identificador capturado antes no sirva despues. El contenido se conserva,
    # asi que el carrito armado sin cuenta no se pierde.
    request.session.cycle_key()
    request.session[CLAVE_CLIENTE] = cliente.id

    messages.success(request, 'Hola de nuevo, ' + cliente.nombre + '.')
    return redirect('catalogo')


def salir(request):
    if request.method != 'POST':
        return redirect('catalogo')

    request.session.pop(CLAVE_CLIENTE, None)
    messages.success(request, 'Cerraste la sesión.')
    return redirect('catalogo')


def enviar_pedido(request):
    """Convierte el carrito de la sesion en un Pedido con sus detalles.

    Es el momento en que el carrito deja de ser un borrador guardado en el
    navegador y pasa a ser un registro de la base de datos.
    """
    # Enviar un pedido cambia datos, asi que solo se acepta por POST.
    # Si alguien entra escribiendo la direccion, se lo manda al carrito.
    if request.method != 'POST':
        return redirect('carrito')

    # RF-10: hace falta haber iniciado sesion. El carrito no se pierde,
    # porque vive en la sesion y sigue estando despues de ingresar.
    cliente = cliente_actual(request)
    if cliente is None:
        messages.info(request, 'Ingresá a tu cuenta para enviar el pedido.')
        return redirect('ingresar')

    carrito = leer_carrito(request)
    if len(carrito) == 0:
        messages.error(request, 'Tu carrito está vacío.')
        return redirect('carrito')

    # Se revisa todo otra vez contra la base de datos. El carrito vive en el
    # navegador y pudo quedar viejo: un producto pudo agotarse o darse de baja
    # mientras el cliente lo tenia cargado.
    lineas = []
    errores = []
    total = Decimal('0.00')
    moneda = ''

    for texto_id, cantidad in carrito.items():
        producto = Producto.objects.filter(pk=int(texto_id), activo=True).first()

        if producto is None:
            errores.append('Un producto de tu carrito ya no está publicado.')
            continue

        if cantidad > producto.stock:
            aviso = 'No hay stock suficiente de %s. Quedan %d.' % (
                producto.nombre,
                producto.stock,
            )
            errores.append(aviso)
            continue

        if moneda == '':
            moneda = producto.moneda

        total = total + (producto.precio * cantidad)

        linea = {
            'producto': producto,
            'cantidad': cantidad,
        }
        lineas.append(linea)

    if len(errores) > 0:
        for error in errores:
            messages.error(request, error)
        return redirect('carrito')

    # Desde aca empieza lo que tiene que pasar entero o no pasar.
    # Si algo falla adentro del bloque, la base deshace todo lo anterior y no
    # queda ningun pedido a medias.
    with transaction.atomic():
        pedido = Pedido.objects.create(
            cliente=cliente,
            moneda=moneda,
            importe_total=total,
        )

        for linea in lineas:
            producto = linea['producto']
            # El nombre y el precio se copian, no se referencian: la linea
            # tiene que conservar las condiciones del momento de la venta,
            # aunque despues el producto cambie de nombre o de precio.
            DetallePedido.objects.create(
                pedido=pedido,
                producto=producto,
                nombre_producto=producto.nombre,
                precio_unitario=producto.precio,
                cantidad=linea['cantidad'],
            )

    # El pedido ya quedo guardado, asi que el carrito deja de hacer falta.
    # RF-12: nace pendiente y el stock NO se toca. Se descuenta recien cuando
    # el vendedor confirma la venta, que es el RF-14.
    guardar_carrito(request, {})

    return redirect('pedido_enviado', pedido_id=pedido.id)


def pedido_enviado(request, pedido_id):
    """Muestra el pedido que se acaba de enviar."""
    cliente = cliente_actual(request)
    if cliente is None:
        return redirect('ingresar')

    # Se filtra tambien por cliente. Asi, cambiando el numero de la direccion,
    # nadie puede ver el pedido de otra persona.
    pedido = get_object_or_404(Pedido, pk=pedido_id, cliente=cliente)
    detalles = pedido.detalles.all()

    contexto = {
        'pedido': pedido,
        'detalles': detalles,
    }
    return render(request, 'pedido_enviado.html', contexto)


# ---------------------------------------------------------------------------
# PANEL DEL VENDEDOR
#
# El vendedor no es una entidad del modelo de datos: usa el sistema de usuarios
# que ya trae Django, la tabla auth_user. Por eso el ingreso de aca no se
# parece al del cliente: no leemos la contrasena a mano, se la pasamos a
# Django, que ademas maneja la sesion y el cifrado.
#
# Son dos sesiones independientes y pueden convivir en el mismo navegador: una
# persona puede estar como cliente y como vendedor al mismo tiempo.
# ---------------------------------------------------------------------------


def panel_ingresar(request):
    """Ingreso del vendedor al panel de gestion."""
    # Si ya ingreso, no tiene sentido mostrarle el formulario otra vez.
    if request.user.is_authenticated:
        return redirect('panel_inicio')

    errores = []
    usuario_escrito = ''

    if request.method == 'POST':
        usuario_escrito = request.POST.get('usuario', '').strip()
        contrasena = request.POST.get('contrasena', '')

        # authenticate devuelve el usuario si los datos son correctos, o None.
        # Compara la contrasena contra la version cifrada, igual que hacemos
        # con el cliente, pero sin que tengamos que escribirlo nosotros.
        usuario = authenticate(request, username=usuario_escrito, password=contrasena)

        if usuario is None:
            # Se responde lo mismo exista o no el usuario, para no confirmarle
            # a nadie que cierto nombre de usuario es valido.
            errores.append('El usuario o la contraseña no son correctos.')
        elif not usuario.is_staff:
            errores.append('Esa cuenta no tiene acceso al panel.')
        else:
            # login() guarda en la sesion que este usuario ingreso.
            login(request, usuario)
            return redirect('panel_inicio')

    contexto = {
        'errores': errores,
        'usuario_escrito': usuario_escrito,
    }
    return render(request, 'panel/ingresar.html', contexto)


def panel_salir(request):
    """Cierra la sesion del vendedor, sin tocar la del cliente."""
    if request.method != 'POST':
        return redirect('panel_inicio')

    # logout() de Django borra la sesion ENTERA, y el carrito del cliente vive
    # en esa misma sesion. Se lo guarda aparte y se lo repone despues, asi
    # cerrar el panel no le vacia el carrito a quien este comprando en la
    # misma computadora.
    carrito_guardado = request.session.get(CLAVE_CARRITO)
    cliente_guardado = request.session.get(CLAVE_CLIENTE)

    logout(request)

    if carrito_guardado is not None:
        request.session[CLAVE_CARRITO] = carrito_guardado
    if cliente_guardado is not None:
        request.session[CLAVE_CLIENTE] = cliente_guardado

    return redirect('panel_ingresar')


@login_required
def panel_inicio(request):
    """Pantalla principal del panel, con el estado general del negocio."""
    # count() cuenta en la base de datos y devuelve un numero. No trae los
    # registros, asi que no importa cuantos haya: la consulta pesa lo mismo.
    pedidos_pendientes = Pedido.objects.filter(
        estado=Pedido.Estado.PENDIENTE).count()
    pedidos_confirmados = Pedido.objects.filter(
        estado=Pedido.Estado.CONFIRMADO).count()
    productos_publicados = Producto.objects.filter(activo=True).count()
    productos_agotados = Producto.objects.filter(activo=True, stock=0).count()
    clientes_registrados = Cliente.objects.filter(activo=True).count()

    # Los ultimos pedidos pendientes, para poder atenderlos sin ir a buscarlos.
    #
    # select_related('cliente') trae el cliente en la MISMA consulta. Sin eso,
    # Django haria una consulta extra por cada pedido al mostrar el nombre del
    # cliente en la plantilla: con 5 pedidos serian 6 consultas en vez de 1.
    # Con 100 pedidos serian 101. Eso es lo que pide el RNF-04.
    ultimos_pendientes = Pedido.objects.filter(
        estado=Pedido.Estado.PENDIENTE
    ).select_related('cliente')[:5]

    contexto = {
        'pedidos_pendientes': pedidos_pendientes,
        'pedidos_confirmados': pedidos_confirmados,
        'productos_publicados': productos_publicados,
        'productos_agotados': productos_agotados,
        'clientes_registrados': clientes_registrados,
        'ultimos_pendientes': ultimos_pendientes,
    }
    return render(request, 'panel/inicio.html', contexto)


# Las solapas de la lista de pedidos, y las columnas por las que se puede
# ordenar. Se definen afuera de la vista porque describen como es esta
# pantalla, no algo que haya que recalcular en cada visita.
#
# A la izquierda queda el nombre corto que viaja en la direccion. A la derecha,
# el campo verdadero del modelo. Los dos nombres no siempre coinciden: la
# columna "importe" ordena por importe_total.
SOLAPAS_PEDIDOS = [
    ('pendiente', 'Pendientes', Q(estado=Pedido.Estado.PENDIENTE)),
    ('confirmado', 'Confirmados', Q(estado=Pedido.Estado.CONFIRMADO)),
    ('descartado', 'Descartados', Q(estado=Pedido.Estado.DESCARTADO)),
    ('anulado', 'Anulados', Q(estado=Pedido.Estado.ANULADO)),
]

COLUMNAS_PEDIDOS = {
    'numero': 'id',
    'cliente': 'cliente__apellido',
    'fecha': 'fecha',
    'estado': 'estado',
    'importe': 'importe_total',
}


@login_required
def panel_pedidos(request):
    """Lista los pedidos, con filtro por estado y orden por columna. RF-15."""
    # El filtro llega por la direccion, por ejemplo /panel/pedidos/?estado=pendiente
    # Todas las listas del panel abren mostrando todo. El vendedor entra para
    # ver el panorama completo; si la pantalla abriera ya filtrada, lo que
    # queda afuera del filtro parece no existir.
    estado_pedido = request.GET.get('estado', 'todos')

    # Solo se aceptan estados que existan. Si llega cualquier otra cosa se
    # muestra todo, en lugar de romper o de filtrar por un valor inventado.
    estados_validos = []
    for valor, etiqueta in Pedido.Estado.choices:
        estados_validos.append(valor)

    # select_related trae el cliente en la misma consulta, para no hacer una
    # consulta por cada fila al mostrar su nombre (RNF-04).
    pedidos = Pedido.objects.select_related('cliente')

    if estado_pedido in estados_validos:
        pedidos = pedidos.filter(estado=estado_pedido)
    else:
        estado_pedido = 'todos'

    # Abre con el pedido mas nuevo arriba, que es el que el vendedor
    # todavia no vio.
    orden = elegir_orden(request.GET.get('orden', ''), COLUMNAS_PEDIDOS,
                         '-fecha')
    pedidos = pedidos.order_by(orden.campo)

    contexto = {
        'pedidos': pedidos,
        'solapas': resolver_solapas(Pedido, SOLAPAS_PEDIDOS, request.GET,
                                    'estado', estado_pedido),
        'orden': orden,
    }
    return render(request, 'panel/pedidos.html', contexto)


@login_required
def panel_pedido_detalle(request, pedido_id):
    """Muestra un pedido con sus lineas y las acciones disponibles."""
    pedido = get_object_or_404(
        Pedido.objects.select_related('cliente'), pk=pedido_id)

    # Se trae tambien el producto de cada linea, porque se muestra el stock
    # que hay ahora al lado de la cantidad pedida.
    detalles = pedido.detalles.select_related('producto').all()

    # Para avisarle al vendedor, antes de que confirme, si algo no alcanza.
    hay_faltantes = False
    for detalle in detalles:
        if detalle.cantidad > detalle.producto.stock:
            hay_faltantes = True

    contexto = {
        'pedido': pedido,
        'detalles': detalles,
        'hay_faltantes': hay_faltantes,
    }
    return render(request, 'panel/pedido_detalle.html', contexto)


@login_required
def panel_confirmar_pedido(request, pedido_id):
    """Confirma un pedido como venta y descuenta el stock. RF-13 y RF-14.

    Es la operacion mas delicada del sistema. Dos cosas tienen que pasar
    juntas o no pasar: descontar el stock de cada producto y marcar el pedido
    como confirmado. Y ademas hay que impedir que dos confirmaciones
    simultaneas del mismo producto lean el mismo stock y lo descuenten dos
    veces. Eso es el RNF-11 completo.
    """
    if request.method != 'POST':
        return redirect('panel_pedido_detalle', pedido_id=pedido_id)

    faltantes = []
    confirmado = False
    ya_resuelto = False

    with transaction.atomic():
        # select_for_update() bloquea la fila en la base de datos hasta que
        # termine la transaccion. Si otra confirmacion del mismo pedido llega
        # al mismo tiempo, se queda esperando aca en vez de avanzar en
        # paralelo.
        pedido = Pedido.objects.select_for_update().filter(pk=pedido_id).first()

        if pedido is None:
            raise Http404('No encontramos ese pedido.')

        if pedido.estado != Pedido.Estado.PENDIENTE:
            # Alguien lo resolvio mientras tanto, o se apreto el boton dos
            # veces. No se vuelve a descontar stock.
            ya_resuelto = True
        else:
            detalles = list(pedido.detalles.select_related('producto'))

            # Se bloquean tambien las filas de los productos. El orden por
            # clave primaria es a proposito: si dos confirmaciones bloquearan
            # los mismos productos en distinto orden podrian quedar trabadas
            # una esperando a la otra.
            identificadores = []
            for detalle in detalles:
                identificadores.append(detalle.producto_id)

            productos_bloqueados = Producto.objects.select_for_update().filter(
                pk__in=identificadores).order_by('pk')

            producto_por_id = {}
            for producto in productos_bloqueados:
                producto_por_id[producto.id] = producto

            # Primero se revisa que alcance para TODAS las lineas. Recien
            # despues se descuenta: asi no queda un pedido con la mitad del
            # stock descontado.
            for detalle in detalles:
                producto = producto_por_id[detalle.producto_id]
                if detalle.cantidad > producto.stock:
                    aviso = 'No alcanza el stock de %s: se piden %d y quedan %d.' % (
                        producto.nombre,
                        detalle.cantidad,
                        producto.stock,
                    )
                    faltantes.append(aviso)

            if len(faltantes) == 0:
                for detalle in detalles:
                    producto = producto_por_id[detalle.producto_id]
                    producto.stock = producto.stock - detalle.cantidad
                    producto.save()

                pedido.estado = Pedido.Estado.CONFIRMADO
                pedido.save()
                confirmado = True

    if ya_resuelto:
        messages.error(request, 'Ese pedido ya no estaba pendiente.')
    elif confirmado:
        messages.success(
            request, 'Pedido %d confirmado. El stock quedó descontado.' % pedido_id)
    else:
        for aviso in faltantes:
            messages.error(request, aviso)

    return redirect('panel_pedidos')


@login_required
def panel_descartar_pedido(request, pedido_id):
    """Descarta un pedido. RF-13.

    No toca el stock, porque al enviarse el pedido nunca se descontó.
    """
    if request.method != 'POST':
        return redirect('panel_pedido_detalle', pedido_id=pedido_id)

    ya_resuelto = False

    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().filter(pk=pedido_id).first()

        if pedido is None:
            raise Http404('No encontramos ese pedido.')

        if pedido.estado != Pedido.Estado.PENDIENTE:
            ya_resuelto = True
        else:
            pedido.estado = Pedido.Estado.DESCARTADO
            pedido.save()

    if ya_resuelto:
        messages.error(request, 'Ese pedido ya no estaba pendiente.')
    else:
        messages.success(request, 'Pedido %d descartado.' % pedido_id)

    return redirect('panel_pedidos')


SOLAPAS_PRODUCTOS = [
    ('publicados', 'Publicados', Q(activo=True)),
    ('agotados', 'Sin stock', Q(activo=True, stock=0)),
    ('de_baja', 'Dados de baja', Q(activo=False)),
]

COLUMNAS_PRODUCTOS = {
    'producto': 'nombre',
    'categoria': 'categoria__nombre',
    'precio': 'precio',
    'stock': 'stock',
}


@login_required
def panel_productos(request):
    """Lista los productos con busqueda, filtros y orden. RF-05 y RF-07."""
    texto_buscado = request.GET.get('buscar', '').strip()
    categoria_elegida = request.GET.get('categoria', '')

    # Todas las listas del panel abren mostrando todo. El vendedor entra para
    # ver el panorama completo; si la pantalla abriera ya filtrada, lo que
    # queda afuera del filtro parece no existir.
    situacion = request.GET.get('situacion', 'todos')

    # select_related trae la categoria en la misma consulta, para no hacer
    # una consulta por fila al mostrar su nombre (RNF-04).
    productos = Producto.objects.select_related('categoria')

    if texto_buscado != '':
        # icontains busca el texto adentro del nombre, sin distinguir
        # mayusculas de minusculas.
        productos = productos.filter(nombre__icontains=texto_buscado)

    if categoria_elegida.isdigit():
        productos = productos.filter(categoria_id=int(categoria_elegida))

    if situacion == 'publicados':
        productos = productos.filter(activo=True)
    elif situacion == 'agotados':
        productos = productos.filter(activo=True, stock=0)
    elif situacion == 'de_baja':
        productos = productos.filter(activo=False)

    # Abre de la A a la Z: es una lista que se recorre buscando un nombre.
    orden = elegir_orden(request.GET.get('orden', ''), COLUMNAS_PRODUCTOS,
                         'producto')
    productos = productos.order_by(orden.campo)

    contexto = {
        'productos': productos,
        'categorias': Categoria.objects.all().order_by('nombre'),
        'texto_buscado': texto_buscado,
        'categoria_elegida': categoria_elegida,
        # La solapa elegida tambien se manda aparte: el buscador la lleva en
        # un campo oculto, para que buscar no te devuelva a la solapa inicial.
        'situacion': situacion,
        'solapas': resolver_solapas(Producto, SOLAPAS_PRODUCTOS, request.GET,
                                    'situacion', situacion),
        'orden': orden,
    }
    return render(request, 'panel/productos.html', contexto)


@login_required
def panel_producto_nuevo(request):
    """Alta de un producto. RF-01."""
    if request.method == 'POST':
        # Al formulario se le pasan los datos que llegaron del navegador.
        #
        # request.FILES va aparte de request.POST: los archivos subidos no
        # viajan junto con el resto del formulario, y si no se le pasan, el
        # campo de la foto llega siempre vacio sin dar ningun error.
        formulario = FormularioProducto(request.POST, request.FILES)

        # is_valid() corre todas las validaciones del modelo. Si algo falla,
        # el formulario se vuelve a mostrar con los errores y con lo que el
        # vendedor ya habia escrito.
        if formulario.is_valid():
            producto = formulario.save()
            messages.success(request, 'Se agregó %s al catálogo.' % producto.nombre)
            return redirect('panel_productos')
    else:
        # Sin datos: el formulario aparece vacio.
        formulario = FormularioProducto()

    contexto = {
        'formulario': formulario,
        'es_nuevo': True,
    }
    return render(request, 'panel/producto_formulario.html', contexto)


@login_required
def panel_producto_editar(request, producto_id):
    """Modificacion de un producto. RF-02."""
    producto = get_object_or_404(Producto, pk=producto_id)

    if request.method == 'POST':
        # instance le dice al formulario que esta editando este producto,
        # no creando uno nuevo.
        formulario = FormularioProducto(request.POST, request.FILES,
                                        instance=producto)

        if formulario.is_valid():
            formulario.save()
            messages.success(request, 'Se guardaron los cambios de %s.' % producto.nombre)
            return redirect('panel_productos')
    else:
        formulario = FormularioProducto(instance=producto)

    contexto = {
        'formulario': formulario,
        'producto': producto,
        'es_nuevo': False,
    }
    return render(request, 'panel/producto_formulario.html', contexto)


@login_required
def panel_producto_stock(request, producto_id):
    """Cambia solamente la cantidad disponible, desde el listado. RF-04.

    Es la operacion mas frecuente del vendedor, asi que tiene su propio
    formulario en cada fila y no obliga a abrir la pantalla de edicion.
    """
    if request.method != 'POST':
        return redirect('panel_productos')

    producto = get_object_or_404(Producto, pk=producto_id)
    texto_stock = request.POST.get('stock', '').strip()

    if not texto_stock.isdigit():
        messages.error(request, 'La cantidad tiene que ser un número entero y no negativa.')
        return redirect('panel_productos')

    producto.stock = int(texto_stock)
    producto.save()
    messages.success(
        request, 'El stock de %s quedó en %d.' % (producto.nombre, producto.stock))
    return redirect('panel_productos')


@login_required
def panel_producto_publicacion(request, producto_id):
    """Publica o da de baja un producto. RF-02.

    El producto NO se borra nunca. Darlo de baja lo saca del catalogo publico
    pero lo conserva, porque puede estar referenciado en pedidos anteriores y
    porque el historial tiene que seguir siendo consultable.
    """
    if request.method != 'POST':
        return redirect('panel_productos')

    producto = get_object_or_404(Producto, pk=producto_id)

    if producto.activo:
        producto.activo = False
        aviso = 'Se dio de baja %s. Ya no aparece en el catálogo.' % producto.nombre
    else:
        producto.activo = True
        aviso = 'Se publicó %s de nuevo en el catálogo.' % producto.nombre

    producto.save()
    messages.success(request, aviso)
    return redirect('panel_productos')


SOLAPAS_CLIENTES = [
    ('activos', 'Activos', Q(activo=True)),
    ('inactivos', 'Inactivos', Q(activo=False)),
]

COLUMNAS_CLIENTES = {
    'cliente': 'apellido',
    'whatsapp': 'whatsapp',
}


@login_required
def panel_clientes(request):
    """Lista los clientes con busqueda y orden. RF-17."""
    texto_buscado = request.GET.get('buscar', '').strip()

    # Todas las listas del panel abren mostrando todo. El vendedor entra para
    # ver el panorama completo; si la pantalla abriera ya filtrada, lo que
    # queda afuera del filtro parece no existir.
    situacion = request.GET.get('situacion', 'todos')

    clientes = Cliente.objects.all()

    if texto_buscado != '':
        # Q permite combinar condiciones con "o". Se busca el texto en el
        # nombre, en el apellido o en el numero de WhatsApp.
        clientes = clientes.filter(
            Q(nombre__icontains=texto_buscado)
            | Q(apellido__icontains=texto_buscado)
            | Q(whatsapp__icontains=texto_buscado)
        )

    if situacion == 'activos':
        clientes = clientes.filter(activo=True)
    elif situacion == 'inactivos':
        clientes = clientes.filter(activo=False)

    # Abre por apellido, de la A a la Z. El segundo criterio desempata: dos
    # clientes con el mismo apellido salen siempre en el mismo orden y no
    # cambian de lugar entre una visita y la siguiente.
    orden = elegir_orden(request.GET.get('orden', ''), COLUMNAS_CLIENTES,
                         'cliente')
    clientes = clientes.order_by(orden.campo, 'id')

    contexto = {
        'clientes': clientes,
        'texto_buscado': texto_buscado,
        # La solapa elegida tambien se manda aparte: el buscador la lleva en
        # un campo oculto, para que buscar no te devuelva a la solapa inicial.
        'situacion': situacion,
        'solapas': resolver_solapas(Cliente, SOLAPAS_CLIENTES, request.GET,
                                    'situacion', situacion),
        'orden': orden,
    }
    return render(request, 'panel/clientes.html', contexto)


@login_required
def panel_cliente_detalle(request, cliente_id):
    """Ficha del cliente con su historial. RF-18."""
    cliente = get_object_or_404(Cliente, pk=cliente_id)

    # prefetch_related trae todos los detalles de todos los pedidos en una
    # sola consulta extra, en lugar de una por pedido (RNF-04).
    pedidos = cliente.pedidos.prefetch_related('detalles').order_by('-fecha')
    reparaciones = cliente.reparaciones.all().order_by('-fecha_ingreso')

    contexto = {
        'cliente': cliente,
        'pedidos': pedidos,
        'reparaciones': reparaciones,
    }
    return render(request, 'panel/cliente_detalle.html', contexto)


@login_required
def panel_cliente_nuevo(request):
    """Alta de un cliente desde el panel. RF-17.

    Queda sin contrasena, asi que todavia no puede iniciar sesion. El
    vendedor le genera una con el restablecimiento del RF-23.
    """
    if request.method == 'POST':
        formulario = FormularioCliente(request.POST)
        if formulario.is_valid():
            cliente = formulario.save()
            messages.success(request, 'Se registró a %s.' % cliente)
            return redirect('panel_cliente_detalle', cliente_id=cliente.id)
    else:
        formulario = FormularioCliente()

    contexto = {
        'formulario': formulario,
        'es_nuevo': True,
    }
    return render(request, 'panel/cliente_formulario.html', contexto)


@login_required
def panel_cliente_editar(request, cliente_id):
    """Modificacion de los datos de un cliente. RF-17."""
    cliente = get_object_or_404(Cliente, pk=cliente_id)

    if request.method == 'POST':
        formulario = FormularioCliente(request.POST, instance=cliente)
        if formulario.is_valid():
            formulario.save()
            messages.success(request, 'Se guardaron los cambios.')
            return redirect('panel_cliente_detalle', cliente_id=cliente.id)
    else:
        formulario = FormularioCliente(instance=cliente)

    contexto = {
        'formulario': formulario,
        'cliente': cliente,
        'es_nuevo': False,
    }
    return render(request, 'panel/cliente_formulario.html', contexto)


@login_required
def panel_cliente_contrasena(request, cliente_id):
    """Restablece la contrasena de un cliente. RF-23.

    El vendedor no elige la contrasena: el sistema genera una al azar y se la
    muestra una sola vez, para que se la pase al cliente. Asi el vendedor no
    tiene que inventar ni escribir la contrasena de otra persona, y lo que
    queda guardado es el cifrado, no el texto.
    """
    if request.method != 'POST':
        return redirect('panel_cliente_detalle', cliente_id=cliente_id)

    cliente = get_object_or_404(Cliente, pk=cliente_id)

    if not cliente.activo:
        messages.error(request, 'Esa cuenta está dada de baja.')
        return redirect('panel_cliente_detalle', cliente_id=cliente.id)

    # token_urlsafe genera texto al azar con una fuente criptografica, no con
    # el generador comun. Es el mismo criterio del RNF-10 para los codigos de
    # seguimiento: que no se pueda adivinar.
    nueva = secrets.token_urlsafe(8)

    cliente.contrasena = make_password(nueva)
    cliente.save()

    messages.success(
        request,
        'Contraseña nueva de %s: %s  —  anotala y pasásela, no se vuelve a mostrar.'
        % (cliente, nueva))
    return redirect('panel_cliente_detalle', cliente_id=cliente.id)


@login_required
def panel_cliente_eliminar_datos(request, cliente_id):
    """Elimina los datos personales de un cliente. RNF-13.

    No borra el registro. Vacia los campos personales y marca la cuenta como
    inactiva, en una sola operacion. El registro se conserva porque los
    pedidos lo referencian: si se borrara, quedarian ventas sin cliente y se
    perderia el historial del negocio.

    Es irreversible: los datos vaciados no se pueden recuperar.
    """
    cliente = get_object_or_404(Cliente, pk=cliente_id)

    if request.method != 'POST':
        return redirect('panel_cliente_detalle', cliente_id=cliente.id)

    # Se pide escribir una palabra exacta. Es una operacion que no tiene
    # vuelta atras, asi que no alcanza con un solo clic.
    confirmacion = request.POST.get('confirmacion', '').strip()
    if confirmacion != 'ELIMINAR':
        messages.error(
            request,
            'Para eliminar los datos hay que escribir ELIMINAR en el cuadro.')
        return redirect('panel_cliente_detalle', cliente_id=cliente.id)

    nombre_anterior = str(cliente)

    # Los cinco campos y la bandera tienen que cambiar juntos. Si quedara a
    # medias, el cliente podria terminar sin nombre pero con la cuenta
    # habilitada, o al reves.
    with transaction.atomic():
        cliente.nombre = None
        cliente.apellido = None
        cliente.whatsapp = None
        cliente.correo = None
        cliente.contrasena = None
        cliente.activo = False
        cliente.save()

    messages.success(
        request,
        'Se eliminaron los datos personales de %s. Sus pedidos se conservan '
        'sin referencia a la persona.' % nombre_anterior)
    return redirect('panel_clientes')


# ---------------------------------------------------------------------------
# SERVICIO TECNICO
# ---------------------------------------------------------------------------

# El codigo de seguimiento no usa las letras ni los numeros que se confunden
# al leerlos o al dictarlos por telefono: se sacaron la O, la I, la L, el cero
# y el uno.
ALFABETO_CODIGO = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
LARGO_CODIGO = 10


def generar_codigo_seguimiento():
    """Devuelve un codigo de seguimiento nuevo y que no exista todavia.

    RF-25 y RNF-10. Se usa secrets y no random: secrets toma los valores de
    una fuente criptografica, de modo que el codigo no se puede adivinar ni
    reconstruir conociendo otros. Si fuera correlativo, cualquiera podria
    consultar la reparacion de otro probando el numero de al lado.
    """
    while True:
        letras = []
        for numero in range(LARGO_CODIGO):
            letras.append(secrets.choice(ALFABETO_CODIGO))
        codigo = ''.join(letras)

        # La probabilidad de repetirlo es minima, pero el campo es unico:
        # si llegara a repetirse, la base rechazaria el alta.
        ya_existe = Reparacion.objects.filter(codigo_seguimiento=codigo).exists()
        if not ya_existe:
            return codigo


# Las reparaciones son la unica lista cuyas solapas no se pueden declarar con
# una condicion: el estado no es un campo de la tabla, se deduce del ultimo
# cambio registrado. No hay Q que lo exprese ni consulta que lo cuente, asi
# que aca se declaran solo los nombres y los numeros se cuentan recorriendo
# la lista, en el mismo paso que el filtro.
SOLAPAS_REPARACIONES = [
    ('todos', 'Todas'),
    ('activas', 'En el taller'),
    ('entregadas', 'Entregadas'),
]

COLUMNAS_REPARACIONES = {
    'codigo': 'codigo_seguimiento',
    'equipo': 'modelo_equipo',
    'cliente': 'cliente__apellido',
    'ingreso': 'fecha_ingreso',
}


@login_required
def panel_reparaciones(request):
    """Lista las reparaciones, con filtro por estado actual y orden. RF-26."""
    # Todas las listas del panel abren mostrando todo. El vendedor entra para
    # ver el panorama completo; si la pantalla abriera ya filtrada, lo que
    # queda afuera del filtro parece no existir.
    estado_filtro = request.GET.get('estado', 'todos')

    # Abre con el ingreso mas reciente arriba: es el equipo que acaba de
    # entrar al taller y el que todavia no se miro.
    orden = elegir_orden(request.GET.get('orden', ''), COLUMNAS_REPARACIONES,
                         '-ingreso')

    # select_related trae el cliente en la misma consulta.
    # prefetch_related trae todos los cambios de estado de todas las
    # reparaciones en una sola consulta mas, en vez de una por reparacion.
    # Sin esto, mostrar el estado de 50 reparaciones serian 51 consultas.
    reparaciones = Reparacion.objects.select_related('cliente')
    reparaciones = reparaciones.prefetch_related('cambios')
    reparaciones = reparaciones.order_by(orden.campo)

    # El estado no es un campo: se deduce del ultimo cambio registrado. Por
    # eso ni el filtro ni los numeros de las solapas se pueden pedir a la
    # base. Se resuelven las tres cosas en un solo recorrido de la lista.
    lista = []
    conteos = {'activas': 0, 'entregadas': 0, 'todos': 0}

    for reparacion in reparaciones:
        ultimo = reparacion.ultimo_cambio()
        if ultimo is None:
            estado_actual = ''
        else:
            estado_actual = ultimo.estado

        esta_entregada = (estado_actual == CambioEstado.Estado.ENTREGADO)

        conteos['todos'] = conteos['todos'] + 1
        if esta_entregada:
            conteos['entregadas'] = conteos['entregadas'] + 1
        else:
            conteos['activas'] = conteos['activas'] + 1

        if estado_filtro == 'activas' and esta_entregada:
            continue
        if estado_filtro == 'entregadas' and not esta_entregada:
            continue

        lista.append(reparacion)

    contexto = {
        'reparaciones': lista,
        'solapas': armar_solapas(request.GET, 'estado', SOLAPAS_REPARACIONES,
                                 estado_filtro, conteos),
        'orden': orden,
    }
    return render(request, 'panel/reparaciones.html', contexto)


@login_required
def panel_reparacion_nueva(request):
    """Registra el ingreso de un equipo. RF-24 y RF-25."""
    if request.method == 'POST':
        formulario = FormularioReparacion(request.POST)

        if formulario.is_valid():
            # El cliente, la reparacion y su primer estado tienen que quedar
            # los tres o ninguno. Si se creara el cliente y fallara la
            # reparacion, quedaria una persona cargada sin motivo.
            with transaction.atomic():
                cliente = formulario.cleaned_data['cliente_existente']

                if cliente is None:
                    cliente = Cliente.objects.create(
                        nombre=formulario.cleaned_data['nuevo_nombre'],
                        apellido=formulario.cleaned_data['nuevo_apellido'],
                        whatsapp=formulario.cleaned_data['nuevo_whatsapp'],
                    )

                reparacion = formulario.save(commit=False)
                reparacion.cliente = cliente
                reparacion.codigo_seguimiento = generar_codigo_seguimiento()
                reparacion.save()

                # Toda reparacion nace con su primer cambio de estado. Sin
                # esto no tendria estado, porque el estado se deduce del
                # historial.
                CambioEstado.objects.create(
                    reparacion=reparacion,
                    estado=CambioEstado.Estado.RECIBIDO,
                )

            messages.success(
                request,
                'Se registró la reparación. Código de seguimiento: %s'
                % reparacion.codigo_seguimiento)
            return redirect('panel_reparacion_detalle', reparacion_id=reparacion.id)
    else:
        formulario = FormularioReparacion()

    contexto = {
        'formulario': formulario,
    }
    return render(request, 'panel/reparacion_formulario.html', contexto)


@login_required
def panel_reparacion_detalle(request, reparacion_id):
    """Ficha de la reparacion con todo su historial de estados. RF-27."""
    reparacion = get_object_or_404(
        Reparacion.objects.select_related('cliente'), pk=reparacion_id)

    cambios = reparacion.cambios.all().order_by('-fecha', '-id')

    ultimo = reparacion.ultimo_cambio()
    if ultimo is None:
        estado_actual = ''
    else:
        estado_actual = ultimo.estado

    contexto = {
        'reparacion': reparacion,
        'cambios': cambios,
        'estado_actual': estado_actual,
        'estados_posibles': CambioEstado.Estado.choices,
    }
    return render(request, 'panel/reparacion_detalle.html', contexto)


@login_required
def panel_reparacion_estado(request, reparacion_id):
    """Registra un cambio de estado. RF-26 y RF-27.

    No modifica nada: agrega un registro nuevo al historial. Asi queda
    constancia de cuando paso cada cosa, que es lo que pide el RF-27.
    """
    if request.method != 'POST':
        return redirect('panel_reparacion_detalle', reparacion_id=reparacion_id)

    reparacion = get_object_or_404(Reparacion, pk=reparacion_id)
    estado_nuevo = request.POST.get('estado', '')

    estados_validos = []
    for valor, etiqueta in CambioEstado.Estado.choices:
        estados_validos.append(valor)

    if estado_nuevo not in estados_validos:
        messages.error(request, 'Ese estado no existe.')
        return redirect('panel_reparacion_detalle', reparacion_id=reparacion.id)

    ultimo = reparacion.ultimo_cambio()
    if ultimo is not None and ultimo.estado == estado_nuevo:
        messages.error(
            request, 'La reparación ya estaba en ese estado.')
        return redirect('panel_reparacion_detalle', reparacion_id=reparacion.id)

    CambioEstado.objects.create(reparacion=reparacion, estado=estado_nuevo)

    messages.success(
        request, 'La reparación pasó a %s.' % reparacion.estado_actual())
    return redirect('panel_reparacion_detalle', reparacion_id=reparacion.id)


def seguimiento(request):
    """Consulta publica del estado de una reparacion. RF-28.

    No hace falta tener cuenta: alcanza con el codigo. Se recibe por POST y no
    por la direccion a proposito, para que el codigo no quede escrito en el
    historial del navegador ni en el registro del servidor.
    """
    reparacion = None
    cambios = []
    codigo_escrito = ''
    no_encontrada = False

    if request.method == 'POST':
        codigo_escrito = request.POST.get('codigo', '').strip().upper()

        if codigo_escrito != '':
            reparacion = Reparacion.objects.filter(
                codigo_seguimiento=codigo_escrito).first()

            if reparacion is None:
                no_encontrada = True
            else:
                cambios = reparacion.cambios.all().order_by('fecha', 'id')

    contexto = {
        'reparacion': reparacion,
        'cambios': cambios,
        'codigo_escrito': codigo_escrito,
        'no_encontrada': no_encontrada,
    }
    return render(request, 'seguimiento.html', contexto)


# ---------------------------------------------------------------------------
# MENSAJES
#
# El vendedor escribe la plantilla una vez, con huecos entre llaves. El
# sistema los reemplaza con los datos reales y le deja el texto listo para
# copiar. El mensaje armado NO se guarda: se arma cada vez que se pide,
# porque el envio lo hace el vendedor por fuera del sistema y no hay forma de
# saber si llego a mandarlo.
# ---------------------------------------------------------------------------


def texto_o_vacio(valor):
    """Convierte un valor a texto. Si no hay nada, devuelve texto vacio."""
    if valor is None:
        return ''
    return str(valor)


def armar_datos_de_plantilla(tipo, objeto):
    """Devuelve con que se reemplaza cada hueco, segun el tipo de plantilla."""
    if tipo == PlantillaMensaje.Tipo.CLIENTE:
        return {
            'nombre': texto_o_vacio(objeto.nombre),
            'apellido': texto_o_vacio(objeto.apellido),
        }

    if tipo == PlantillaMensaje.Tipo.PRODUCTO:
        return {
            'producto': texto_o_vacio(objeto.nombre),
            'precio': texto_o_vacio(objeto.precio),
            'moneda': texto_o_vacio(objeto.moneda),
            'stock': texto_o_vacio(objeto.stock),
        }

    if tipo == PlantillaMensaje.Tipo.PEDIDO:
        return {
            'nombre': texto_o_vacio(objeto.cliente.nombre),
            'numero': texto_o_vacio(objeto.id),
            'total': texto_o_vacio(objeto.importe_total),
            'moneda': texto_o_vacio(objeto.moneda),
            'estado': objeto.get_estado_display(),
        }

    if tipo == PlantillaMensaje.Tipo.REPARACION:
        return {
            'nombre': texto_o_vacio(objeto.cliente.nombre),
            'equipo': texto_o_vacio(objeto.modelo_equipo),
            'codigo': texto_o_vacio(objeto.codigo_seguimiento),
            'estado': objeto.estado_actual(),
        }

    return {}


def completar_plantilla(cuerpo, datos):
    """Reemplaza cada hueco del texto por su valor.

    Se usa replace y no el format() de Python a proposito. Si el vendedor
    escribiera un hueco mal, por ejemplo {precioo}, format() lanzaria un error
    y la pantalla se caeria. Con replace, ese hueco queda sin reemplazar y se
    ve en el texto: es un error visible, no una caida.
    """
    texto = cuerpo
    for clave in datos:
        hueco = '{' + clave + '}'
        texto = texto.replace(hueco, datos[clave])
    return texto


@login_required
def panel_plantillas(request):
    """Lista las plantillas de mensaje. RF-29."""
    plantillas = PlantillaMensaje.objects.all().order_by('tipo', 'nombre')

    # Cuantas hay de cada tipo, para avisar si falta alguna. Las solapas se
    # arman sobre la marcha porque los tipos los define el modelo: si manana
    # se agrega uno, esta pantalla lo cuenta sin tocar nada.
    solapas = {}
    for valor, etiqueta in PlantillaMensaje.Tipo.choices:
        solapas[valor] = Q(tipo=valor)

    conteos = contar_solapas(PlantillaMensaje, solapas)

    contexto = {
        'plantillas': plantillas,
        'tipos': PlantillaMensaje.Tipo.choices,
        'conteos': conteos,
        'campos_por_tipo': CAMPOS_POR_TIPO,
    }
    return render(request, 'panel/plantillas.html', contexto)


@login_required
def panel_plantilla_nueva(request):
    """Alta de una plantilla. RF-29."""
    if request.method == 'POST':
        formulario = FormularioPlantilla(request.POST)
        if formulario.is_valid():
            plantilla = formulario.save()
            messages.success(request, 'Se guardó la plantilla "%s".' % plantilla.nombre)
            return redirect('panel_plantillas')
    else:
        formulario = FormularioPlantilla()

    contexto = {
        'formulario': formulario,
        'es_nueva': True,
        'campos_por_tipo': CAMPOS_POR_TIPO,
    }
    return render(request, 'panel/plantilla_formulario.html', contexto)


@login_required
def panel_plantilla_editar(request, plantilla_id):
    """Modificacion de una plantilla. RF-29."""
    plantilla = get_object_or_404(PlantillaMensaje, pk=plantilla_id)

    if request.method == 'POST':
        formulario = FormularioPlantilla(request.POST, instance=plantilla)
        if formulario.is_valid():
            formulario.save()
            messages.success(request, 'Se guardaron los cambios.')
            return redirect('panel_plantillas')
    else:
        formulario = FormularioPlantilla(instance=plantilla)

    contexto = {
        'formulario': formulario,
        'plantilla': plantilla,
        'es_nueva': False,
        'campos_por_tipo': CAMPOS_POR_TIPO,
    }
    return render(request, 'panel/plantilla_formulario.html', contexto)


@login_required
def panel_plantilla_borrar(request, plantilla_id):
    """Elimina una plantilla.

    Es el unico borrado real del sistema, y se puede porque una plantilla no
    es un registro del negocio: es una configuracion que el vendedor escribio
    y nada la referencia. Los mensajes ya generados no se guardan, asi que no
    queda nada apuntando a ella.
    """
    if request.method != 'POST':
        return redirect('panel_plantillas')

    plantilla = get_object_or_404(PlantillaMensaje, pk=plantilla_id)
    nombre = plantilla.nombre
    plantilla.delete()

    messages.success(request, 'Se eliminó la plantilla "%s".' % nombre)
    return redirect('panel_plantillas')


# Como se arma un numero para los enlaces de WhatsApp.
#
# WhatsApp pide el numero completo en formato internacional: solo digitos,
# empezando por el codigo del pais. Los numeros se guardan como los escribe
# el vendedor, que es la forma con la que se marca dentro del pais.
CODIGO_DE_PAIS = '54'
PREFIJO_DE_MOVIL = '9'


def numero_para_whatsapp(whatsapp):
    """Convierte el numero guardado al formato que pide un enlace de WhatsApp.

    Pasa de la forma local a la internacional:

        11 3333-4444   ->   5491133334444

    Saca los signos, saca el 0 de larga distancia y agrega el codigo del pais
    y el 9 que WhatsApp pide para los celulares argentinos.

    Devuelve texto vacio si no hay numero, o si lo que hay no tiene ningun
    digito. Quien la llama decide que significa eso; en la pantalla del
    mensaje, simplemente no se muestra el boton.

    Limite conocido: no se intenta sacar un 15 del medio del numero. El
    codigo de area argentino puede tener dos, tres o cuatro digitos, asi que
    no hay forma segura de saber donde terminaria el area y empezaria el 15.
    Si un cliente se cargo con el 15, el enlace va a salir mal y lo que hay
    que corregir es el numero del cliente, no esta funcion.
    """
    if not whatsapp:
        return ''

    digitos = ''
    for letra in whatsapp:
        if letra.isdigit():
            digitos = digitos + letra

    if digitos == '':
        return ''

    # El 0 de adelante sirve para llamar de larga distancia dentro del pais.
    # En un numero internacional no va.
    while digitos.startswith('0'):
        digitos = digitos[1:]

    # Si ya trae el codigo del pais, solo se controla que tenga el 9.
    if digitos.startswith(CODIGO_DE_PAIS):
        resto = digitos[len(CODIGO_DE_PAIS):]

        if not resto.startswith(PREFIJO_DE_MOVIL):
            resto = PREFIJO_DE_MOVIL + resto

        return CODIGO_DE_PAIS + resto

    return CODIGO_DE_PAIS + PREFIJO_DE_MOVIL + digitos


def cliente_del_mensaje(tipo, objeto):
    """Devuelve el cliente al que va dirigido el mensaje, si hay alguno.

    Un mensaje sobre un producto no tiene destinatario: el producto no es de
    nadie en particular, el texto sirve para publicarlo. Los otros tres tipos
    si tienen: el cliente mismo, el que hizo el pedido, o el que trajo el
    equipo a reparar.
    """
    if tipo == PlantillaMensaje.Tipo.CLIENTE:
        return objeto

    if tipo == PlantillaMensaje.Tipo.PEDIDO:
        return objeto.cliente

    if tipo == PlantillaMensaje.Tipo.REPARACION:
        return objeto.cliente

    return None


@login_required
def panel_generar_mensaje(request, tipo, objeto_id):
    """Arma un mensaje a partir de una plantilla del tipo pedido. RF-30 y RF-31."""
    # Segun el tipo se busca en una tabla distinta, y se guarda a donde
    # volver cuando el vendedor termine.
    if tipo == PlantillaMensaje.Tipo.CLIENTE:
        objeto = get_object_or_404(Cliente, pk=objeto_id)
        titulo = str(objeto)
        volver = reverse('panel_cliente_detalle', args=[objeto_id])

    elif tipo == PlantillaMensaje.Tipo.PRODUCTO:
        objeto = get_object_or_404(Producto, pk=objeto_id)
        titulo = objeto.nombre
        volver = reverse('panel_productos')

    elif tipo == PlantillaMensaje.Tipo.PEDIDO:
        objeto = get_object_or_404(
            Pedido.objects.select_related('cliente'), pk=objeto_id)
        titulo = 'Pedido %d' % objeto.id
        volver = reverse('panel_pedido_detalle', args=[objeto_id])

    elif tipo == PlantillaMensaje.Tipo.REPARACION:
        objeto = get_object_or_404(
            Reparacion.objects.select_related('cliente'), pk=objeto_id)
        titulo = objeto.modelo_equipo
        volver = reverse('panel_reparacion_detalle', args=[objeto_id])

    else:
        raise Http404('Ese tipo de mensaje no existe.')

    plantillas = list(PlantillaMensaje.objects.filter(tipo=tipo))

    if len(plantillas) == 0:
        messages.error(
            request,
            'Todavía no hay ninguna plantilla de tipo "%s". Cargá una primero.'
            % tipo)
        return redirect('panel_plantillas')

    # Si hay varias, se elige una al azar. Esa es la variedad que reemplaza al
    # asistente con inteligencia artificial de la propuesta inicial: el
    # vendedor carga tres o cuatro redacciones distintas y no manda siempre el
    # mismo texto.
    elegida = random.choice(plantillas)

    datos = armar_datos_de_plantilla(tipo, objeto)
    texto = completar_plantilla(elegida.cuerpo, datos)

    # El enlace a WhatsApp solo existe si hay a quien mandarselo y si esa
    # persona tiene numero cargado. Un mensaje sobre un producto no lo tiene,
    # y un cliente al que se le eliminaron los datos personales tampoco.
    destinatario = cliente_del_mensaje(tipo, objeto)

    enlace_whatsapp = ''
    if destinatario is not None:
        numero = numero_para_whatsapp(destinatario.whatsapp)
        if numero != '':
            enlace_whatsapp = 'https://wa.me/' + numero

    contexto = {
        'tipo': tipo,
        'objeto_id': objeto_id,
        'titulo': titulo,
        'volver': volver,
        'plantilla': elegida,
        'texto': texto,
        'cuantas': len(plantillas),
        'destinatario': destinatario,
        'enlace_whatsapp': enlace_whatsapp,
    }
    return render(request, 'panel/mensaje.html', contexto)
