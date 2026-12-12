from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


MONEDAS = [
    ('ARS', 'Pesos argentinos'),
    ('USD', 'Dólares'),
]


class Cliente(models.Model):
    nombre = models.CharField(max_length=50, null=True, blank=True)
    apellido = models.CharField(max_length=50, null=True, blank=True)
    whatsapp = models.CharField(max_length=20, unique=True, null=True, blank=True)
    correo = models.EmailField(max_length=100, null=True, blank=True)
    contrasena = models.CharField(max_length=128, null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'cliente'
        verbose_name_plural = 'clientes'

    def __str__(self):
        partes = []
        if self.nombre:
            partes.append(self.nombre)
        if self.apellido:
            partes.append(self.apellido)
        if partes:
            return ' '.join(partes)
        return f'Cliente {self.id} (datos eliminados)'


class Categoria(models.Model):
    nombre = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name = 'categoría'
        verbose_name_plural = 'categorías'

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True)
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.PROTECT,
        related_name='productos',
    )
    # El validador lo usa el formulario, para avisar con un mensaje claro.
    # La restriccion de la clase Meta lo impide a nivel de la base de datos,
    # aunque el dato llegue por otro camino que no sea el formulario.
    precio = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    moneda = models.CharField(max_length=3, choices=MONEDAS, default='ARS')
    stock = models.PositiveIntegerField(default=0)
    # La foto es opcional: un producto se puede cargar en el momento, con el
    # equipo todavia en la caja, y sacarle la foto despues.
    #
    # En la base no se guarda la imagen sino la ruta del archivo, que queda
    # en media/productos/. Guardar la foto adentro de la base haria que cada
    # consulta a la tabla arrastre varios megabytes sin necesidad.
    imagen = models.ImageField(upload_to='productos/', blank=True, null=True)
    activo = models.BooleanField(default=True)
    # Un producto destacado aparece primero en el catalogo y con una etiqueta.
    #
    # Lo marca el vendedor, no lo deduce el sistema. Destacar es una decision
    # comercial -que conviene empujar- y no el resultado de una cuenta: lo mas
    # caro no suele ser lo que mas interesa vender.
    #
    # Ademas, deducirlo del precio seria incorrecto. Los precios conviven en
    # pesos y en dolares, y el sistema no convierte divisas (restriccion
    # declarada en el analisis). Comparar 28000 contra 185 da un ganador falso.
    destacado = models.BooleanField(default=False)

    class Meta:
        verbose_name = 'producto'
        verbose_name_plural = 'productos'
        constraints = [
            models.CheckConstraint(
                condition=models.Q(precio__gte=0),
                name='ck_producto_precio_no_negativo',
            ),
        ]

    def __str__(self):
        return self.nombre


class Pedido(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        CONFIRMADO = 'confirmado', 'Confirmado'
        DESCARTADO = 'descartado', 'Descartado'
        ANULADO = 'anulado', 'Anulado'

    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.PROTECT,
        related_name='pedidos',
    )
    fecha = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    moneda = models.CharField(max_length=3, choices=MONEDAS, default='ARS')
    importe_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        verbose_name = 'pedido'
        verbose_name_plural = 'pedidos'
        ordering = ['-fecha']

    def __str__(self):
        return f'Pedido {self.id} - {self.cliente}'


class DetallePedido(models.Model):
    pedido = models.ForeignKey(
        Pedido,
        on_delete=models.CASCADE,
        related_name='detalles',
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        related_name='detalles',
    )
    nombre_producto = models.CharField(max_length=150)
    cantidad = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        verbose_name = 'detalle de pedido'
        verbose_name_plural = 'detalles de pedido'
        constraints = [
            models.UniqueConstraint(
                fields=['pedido', 'producto'],
                name='uq_detalle_pedido_producto',
            ),
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name='ck_detalle_cantidad_positiva',
            ),
        ]

    def __str__(self):
        return f'{self.cantidad} x {self.nombre_producto}'

    def subtotal(self):
        return self.cantidad * self.precio_unitario


def clave_de_fecha(cambio):
    """Ordena los cambios de estado del mas nuevo al mas viejo.

    Se incluye el id para desempatar: si dos cambios quedaran registrados en el
    mismo instante, el de id mas alto es el que se guardo despues.
    """
    return (cambio.fecha, cambio.id)


class Reparacion(models.Model):
    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.PROTECT,
        related_name='reparaciones',
    )
    codigo_seguimiento = models.CharField(max_length=12, unique=True)
    modelo_equipo = models.CharField(max_length=100)
    falla_declarada = models.TextField()
    fecha_ingreso = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'reparación'
        verbose_name_plural = 'reparaciones'
        ordering = ['-fecha_ingreso']

    def __str__(self):
        return f'{self.codigo_seguimiento} - {self.modelo_equipo}'

    def ultimo_cambio(self):
        # Se ordena en Python y no con order_by() a proposito.
        #
        # order_by() arma una consulta nueva, incluso cuando la vista ya trajo
        # todos los cambios con prefetch_related. Eso desperdiciaba el
        # prefetch: la lista del panel hacia una consulta por reparacion.
        #
        # self.cambios.all() si usa lo que el prefetch dejo en memoria. Son
        # pocos cambios por reparacion, asi que ordenarlos aca no cuesta nada.
        cambios = list(self.cambios.all())

        if len(cambios) == 0:
            return None

        cambios.sort(key=clave_de_fecha, reverse=True)
        return cambios[0]

    def estado_actual(self):
        ultimo = self.ultimo_cambio()
        if ultimo is None:
            return 'Sin registrar'
        return ultimo.get_estado_display()


class CambioEstado(models.Model):
    class Estado(models.TextChoices):
        RECIBIDO = 'recibido', 'Recibido'
        EN_REPARACION = 'en_reparacion', 'En reparación'
        REPARADO = 'reparado', 'Reparado'
        ENTREGADO = 'entregado', 'Entregado'

    reparacion = models.ForeignKey(
        Reparacion,
        on_delete=models.CASCADE,
        related_name='cambios',
    )
    estado = models.CharField(max_length=20, choices=Estado.choices)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'cambio de estado'
        verbose_name_plural = 'cambios de estado'
        ordering = ['-fecha']

    def __str__(self):
        return f'{self.reparacion.codigo_seguimiento}: {self.get_estado_display()}'


class PlantillaMensaje(models.Model):
    class Tipo(models.TextChoices):
        CLIENTE = 'cliente', 'Cliente'
        PRODUCTO = 'producto', 'Producto'
        PEDIDO = 'pedido', 'Pedido'
        REPARACION = 'reparacion', 'Reparación'

    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    cuerpo = models.TextField()

    class Meta:
        verbose_name = 'plantilla de mensaje'
        verbose_name_plural = 'plantillas de mensaje'

    def __str__(self):
        return self.nombre


# Campos variables que admite cada tipo de plantilla de mensaje.
#
# Se define aca, al lado del modelo, porque es parte de lo que significa cada
# tipo: una plantilla de reparacion no puede hablar de precios, y una de
# producto no tiene un cliente al que saludar.
#
# Lo usan dos cosas: el formulario, para avisarle al vendedor si escribio un
# campo que no existe, y la vista que arma el mensaje, para saber con que
# reemplazar cada hueco.
CAMPOS_POR_TIPO = {
    'cliente': ['nombre', 'apellido'],
    'producto': ['producto', 'precio', 'moneda', 'stock'],
    'pedido': ['nombre', 'numero', 'total', 'moneda', 'estado'],
    'reparacion': ['nombre', 'equipo', 'codigo', 'estado'],
}
