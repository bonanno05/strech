/* ===========================================================================
   Botones de menos y mas del carrito.

   Los botones funcionan sin este archivo. Cada uno es un boton de formulario
   que manda 'ajuste' al servidor con el valor '-1' o '1', y la vista calcula
   la cantidad nueva. Eso alcanza, pero recarga la pagina en cada clic: para
   subir de 1 a 4 unidades son tres recargas.

   Lo que agrega este archivo es juntar los clics. Cambia el numero en
   pantalla en el momento y recien manda el formulario cuando pasa medio
   segundo sin que se toque nada. Subir de 1 a 4 termina siendo una sola
   consulta al servidor.

   Lo que este archivo NO hace es calcular plata. El subtotal y el total los
   sigue calculando el servidor, y aparecen al recargar. Tenerlos en dos
   lugares seria tener dos versiones de la misma cuenta, y el dia que no
   coincidieran no habria forma de saber cual esta bien.
   =========================================================================== */

document.addEventListener('DOMContentLoaded', function () {

    /* Cuanto se espera, en milisegundos, antes de mandar el formulario. Es el
       tiempo que tiene el cliente para apretar otra vez sin que se recargue
       la pagina en el medio. */
    var ESPERA = 500;

    /* Lee un atributo numerico del campo. Devuelve el valor de reemplazo si
       el atributo no esta o no es un numero, para que una cuenta nunca quede
       en NaN y termine escribiendo basura en el campo. */
    function numeroDelAtributo(valor, reemplazo) {
        var numero = parseInt(valor, 10);

        if (isNaN(numero)) {
            return reemplazo;
        }

        return numero;
    }

    /* Le pone el comportamiento a una linea del carrito: los dos botones y el
       campo numerico de un mismo producto. */
    function prepararLinea(formulario) {
        var campo = formulario.querySelector('[name="cantidad"]');
        var botones = formulario.querySelectorAll('[data-ajuste]');
        var temporizador = null;
        var numero;

        if (campo === null) {
            return;
        }

        function mandarMasTarde() {
            // Si ya habia un envio esperando se cancela: cuenta el ultimo
            // clic, no el primero.
            if (temporizador !== null) {
                window.clearTimeout(temporizador);
            }

            temporizador = window.setTimeout(function () {
                formulario.submit();
            }, ESPERA);
        }

        function ajustar(evento) {
            // Se toma el control: el navegador ya no manda el formulario solo.
            evento.preventDefault();

            var paso = numeroDelAtributo(evento.currentTarget.dataset.ajuste, 0);
            var actual = numeroDelAtributo(campo.value, 1);
            var minimo = numeroDelAtributo(campo.min, 1);
            var maximo = numeroDelAtributo(campo.max, actual + paso);
            var nueva = actual + paso;

            /* No se baja del minimo ni se pasa del stock. El servidor vuelve
               a controlar lo mismo cuando recibe el formulario: esto es para
               que el numero en pantalla no muestre algo imposible, no para
               reemplazar ese control. */
            if (nueva < minimo) {
                nueva = minimo;
            }
            if (nueva > maximo) {
                nueva = maximo;
            }

            // Ya estaba en el limite: no hay nada que cambiar ni que mandar.
            if (nueva === actual) {
                return;
            }

            campo.value = nueva;
            mandarMasTarde();
        }

        for (numero = 0; numero < botones.length; numero = numero + 1) {
            botones[numero].addEventListener('click', ajustar);
        }

        /* Si se escribe el numero a mano, se manda igual despues de la pausa,
           asi no hace falta buscar ningun boton. */
        campo.addEventListener('input', mandarMasTarde);
    }

    var formularios = document.querySelectorAll('[data-linea-carrito]');
    var indice;

    // Si esta pagina no es el carrito, no hay nada que hacer.
    if (formularios.length === 0) {
        return;
    }

    for (indice = 0; indice < formularios.length; indice = indice + 1) {
        prepararLinea(formularios[indice]);
    }
});
