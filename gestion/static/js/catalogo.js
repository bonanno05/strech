/* ===========================================================================
   Busqueda en vivo del catalogo.

   La busqueda de verdad la hace el servidor. El formulario manda ?q= y la
   vista filtra con la base de datos. Este archivo no reemplaza nada de eso:
   solo adelanta el resultado mientras se escribe, ocultando las tarjetas que
   no coinciden, para no tener que esperar una recarga de la pagina.

   Si este archivo no se ejecuta -porque el navegador tiene JavaScript
   desactivado o porque falla la descarga- el catalogo sigue funcionando
   igual: se escribe, se aprieta Buscar y el servidor responde.

   Esto se puede hacer asi porque el catalogo trae todos los productos en una
   sola pagina. Si alguna vez se paginara, filtrar lo que esta en pantalla
   dejaria afuera lo que esta en las otras paginas, y habria que volver a
   preguntarle al servidor en cada tecla.
   =========================================================================== */

document.addEventListener('DOMContentLoaded', function () {

    var campo = document.querySelector('[data-busqueda-en-vivo]');

    // Si esta pagina no es el catalogo, no hay nada que hacer.
    if (campo === null) {
        return;
    }

    var tarjetas = document.querySelectorAll('[data-texto-buscable]');
    var aviso = document.querySelector('[data-aviso-sin-resultados]');

    /* Deja un texto listo para comparar: todo en minusculas y sin acentos.
       Sin esto, escribir "camara" no encontraria "cámara", que es justo lo
       que uno escribe cuando tiene apuro. */
    function normalizar(texto) {
        var minusculas = texto.toLowerCase();
        var separado = minusculas.normalize('NFD');
        return separado.replace(/[\u0300-\u036f]/g, '');
    }

    function filtrar() {
        var buscado = normalizar(campo.value.trim());
        var visibles = 0;
        var indice;
        var tarjeta;
        var contenido;

        for (indice = 0; indice < tarjetas.length; indice = indice + 1) {
            tarjeta = tarjetas[indice];
            contenido = normalizar(tarjeta.dataset.textoBuscable);

            if (buscado === '' || contenido.indexOf(buscado) !== -1) {
                tarjeta.hidden = false;
                visibles = visibles + 1;
            } else {
                tarjeta.hidden = true;
            }
        }

        // El cartel de "no se encontro nada" ya existe en la plantilla, para
        // cuando el servidor no devuelve resultados. Aca se reutiliza.
        if (aviso !== null) {
            aviso.hidden = (visibles > 0);
        }
    }

    campo.addEventListener('input', filtrar);

    /* Este archivo no toca el selector de categoria ni el boton Buscar.

       El boton queda siempre a la vista y es lo unico que aplica los
       filtros: se escribe, se elige una categoria, se aprieta Buscar y el
       servidor responde. Lo mismo con JavaScript y sin el.

       Antes el boton se escondia, porque con el filtrado en vivo parecia no
       hacer falta. Eso rompio el selector de categoria -que lo resuelve el
       servidor y necesitaba que alguien mandara el formulario-, y dejo al
       boton sin funcion cuando se intento arreglarlo mandando el formulario
       solo. La forma simple es que el boton haga una cosa y se vea.

       Lo unico que agrega este archivo, entonces, es adelantar el filtrado
       por texto mientras se escribe. */

    /* Puede haber texto escrito de antes, si la pagina se cargo con ?q=.
       En ese caso el servidor ya filtro, pero filtrar de nuevo no molesta y
       deja todo consistente. */
    filtrar();
});
