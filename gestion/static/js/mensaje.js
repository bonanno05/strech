/* ===========================================================================
   Copiar el mensaje generado al portapapeles.

   Hay dos maneras de copiar, y el sistema usa las dos porque ninguna sirve
   sola:

   1. navigator.clipboard es la forma moderna, pero el navegador solo la
      habilita en lo que llama un "contexto seguro": HTTPS, o localhost. Si
      el vendedor abre el panel desde el celular contra la direccion de red
      de la computadora -http://192.168.x.x:8000- el navegador directamente
      no se la da, y el boton no haria nada sin avisar.

   2. document.execCommand('copy') es la forma vieja. Esta marcada como
      obsoleta, pero funciona en todos lados, incluso sin contexto seguro.

   Se intenta la primera y, si no esta disponible o falla, se cae a la
   segunda. Y si las dos fallan, se le avisa al vendedor que copie a mano,
   que es mejor que un boton que parece andar y no anda.
   =========================================================================== */

document.addEventListener('DOMContentLoaded', function () {

    var boton = document.getElementById('copiar');
    var area = document.getElementById('mensaje');

    // Si esta pagina no es la del mensaje, no hay nada que hacer.
    if (boton === null || area === null) {
        return;
    }

    var textoOriginal = boton.textContent;
    var temporizador = null;

    function avisar(texto, clase) {
        boton.textContent = texto;
        boton.classList.remove('btn-primary', 'btn-success', 'btn-warning');
        boton.classList.add(clase);

        if (temporizador !== null) {
            window.clearTimeout(temporizador);
        }

        temporizador = window.setTimeout(function () {
            boton.textContent = textoOriginal;
            boton.classList.remove('btn-success', 'btn-warning');
            boton.classList.add('btn-primary');
        }, 2500);
    }

    /* La forma vieja: seleccionar el texto y pedirle al navegador que copie
       lo seleccionado. Devuelve true o false segun haya podido. */
    function copiarALaAntigua() {
        area.select();

        // En los celulares, select() no alcanza: hay que marcar el rango.
        area.setSelectionRange(0, area.value.length);

        try {
            return document.execCommand('copy');
        } catch (error) {
            return false;
        }
    }

    function copiar() {
        /* navigator.clipboard puede no existir. Se pregunta antes de usarlo
           en vez de confiar en que este: es justamente lo que falta cuando
           se entra desde el celular por la direccion de red. */
        if (navigator.clipboard && window.isSecureContext) {
            navigator.clipboard.writeText(area.value).then(function () {
                avisar('Copiado', 'btn-success');
            }).catch(function () {
                if (copiarALaAntigua()) {
                    avisar('Copiado', 'btn-success');
                } else {
                    avisar('Copialo a mano', 'btn-warning');
                }
            });
            return;
        }

        if (copiarALaAntigua()) {
            avisar('Copiado', 'btn-success');
        } else {
            avisar('Copialo a mano', 'btn-warning');
        }
    }

    boton.addEventListener('click', copiar);

    /* ----------------------------------------------------------------------
       El enlace a WhatsApp lleva el mensaje adentro de la direccion. Si el
       vendedor edita el texto en el recuadro, el enlace que esta en la pagina
       quedaria con el texto viejo: se armo cuando cargo la pantalla.

       Aca se lo vuelve a armar mientras escribe.

       Sin este agregado el boton igual funciona, con el texto original. Por
       eso el enlace completo viene escrito desde el servidor y esto solo lo
       corrige: es lo mismo que pasa con la busqueda del catalogo.
       ---------------------------------------------------------------------- */

    var enlace = document.getElementById('abrir-whatsapp');

    // No hay enlace cuando el mensaje es sobre un producto, que no tiene
    // destinatario, o cuando el cliente no tiene numero cargado.
    if (enlace === null) {
        return;
    }

    var direccionBase = enlace.dataset.whatsapp;

    function actualizarEnlace() {
        // encodeURIComponent deja el texto listo para viajar adentro de una
        // direccion: convierte los espacios, los acentos y los saltos de
        // linea en algo que el navegador no confunda con parte de la URL.
        enlace.href = direccionBase + '?text=' + encodeURIComponent(area.value);
    }

    area.addEventListener('input', actualizarEnlace);
});
