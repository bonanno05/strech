/* ===========================================================================
   La barra de navegacion se esconde al bajar y vuelve al subir.

   El motivo es ganar pantalla. La barra esta pegada arriba -position: sticky-
   para que los enlaces esten siempre a mano, pero mientras se lee una lista
   larga no se usa y esta ocupando lugar. Escondiendola al bajar, la pantalla
   queda entera para el contenido; subiendo un poco, vuelve.

   Si este archivo no se ejecuta, la barra se queda pegada arriba como antes.
   No se pierde ninguna funcion: lo unico que se pierde es el lugar que
   ganaba.

   El movimiento lo hace el CSS con una transicion. Aca solo se pone y se
   saca una clase.
   =========================================================================== */

document.addEventListener('DOMContentLoaded', function () {

    var barra = document.querySelector('.barra, .barra-panel');

    if (barra === null) {
        return;
    }

    /* Cuanto hay que bajar antes de que la barra empiece a esconderse.

       Sin esto, el primer pixel de scroll ya la haria desaparecer, y en una
       pagina corta la barra parpadearia con cualquier movimiento. */
    var MARGEN_DE_ARRANQUE = 120;

    /* Cuanto hay que moverse para que cuente como subir o bajar.

       Hay mouses y trackpads que informan movimientos de uno o dos pixeles
       en sentido contrario al que uno esta yendo. Sin este minimo, esos
       temblores harian aparecer y desaparecer la barra sola. */
    var MOVIMIENTO_MINIMO = 6;

    var ultimaPosicion = window.scrollY;
    var hayRevisionPendiente = false;

    /* El menu desplegable de celular vive adentro de la barra. Si la barra
       se esconde con el menu abierto, el menu se va con ella y quien lo
       abrio se queda mirando una pantalla sin menu. */
    function elMenuEstaAbierto() {
        var menu = barra.querySelector('.navbar-collapse');

        if (menu === null) {
            return false;
        }

        return menu.classList.contains('show');
    }

    function mostrar() {
        barra.classList.remove('barra-oculta');
    }

    function esconder() {
        barra.classList.add('barra-oculta');
    }

    function revisar() {
        hayRevisionPendiente = false;

        var posicion = window.scrollY;
        var movimiento = posicion - ultimaPosicion;

        /* Arriba de todo la barra siempre se ve. Tambien cuando el navegador
           informa una posicion negativa, que es lo que pasa en el rebote de
           algunos celulares al tirar de la pagina hacia abajo. */
        if (posicion <= MARGEN_DE_ARRANQUE) {
            mostrar();
            ultimaPosicion = posicion;
            return;
        }

        if (elMenuEstaAbierto()) {
            mostrar();
            ultimaPosicion = posicion;
            return;
        }

        if (movimiento > MOVIMIENTO_MINIMO) {
            esconder();
            ultimaPosicion = posicion;
            return;
        }

        if (movimiento < -MOVIMIENTO_MINIMO) {
            mostrar();
            ultimaPosicion = posicion;
            return;
        }

        /* El movimiento fue mas chico que el minimo: no se toca nada, y
           tampoco se actualiza la posicion. Asi varios movimientos chiquitos
           en el mismo sentido terminan sumando y la barra responde. */
    }

    /* El evento de scroll se dispara muchisimas veces por segundo. Hacer la
       cuenta en cada una es trabajo al pedido, porque la pantalla se dibuja
       bastante menos seguido.

       requestAnimationFrame avisa cuando el navegador va a dibujar el cuadro
       siguiente. Se pide una sola revision por cuadro y se descartan las
       demas, que es lo que hace la bandera. */
    function alHacerScroll() {
        if (hayRevisionPendiente) {
            return;
        }

        hayRevisionPendiente = true;
        window.requestAnimationFrame(revisar);
    }

    window.addEventListener('scroll', alHacerScroll, { passive: true });

    /* Si se abre el menu de celular estando la barra escondida, hay que
       traerla de vuelta antes de que el menu se despliegue. */
    var menu = barra.querySelector('.navbar-collapse');

    if (menu !== null) {
        menu.addEventListener('show.bs.collapse', mostrar);
    }
});
