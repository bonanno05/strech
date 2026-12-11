"""Direcciones del proyecto.

Este archivo solo reparte: cada prefijo se delega a la aplicacion que lo atiende.
Las direcciones propias del sistema viven en gestion/routes.py.
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('gestion.routes')),
]

# Mientras se trabaja, Django entrega el mismo las fotos subidas.
#
# Solo mientras se trabaja: static() devuelve una lista vacia cuando DEBUG
# esta apagado, porque en un servidor de verdad entregar archivos no es
# tarea de Django sino del servidor web, que lo hace mucho mas rapido.
if settings.DEBUG:
    urlpatterns = urlpatterns + static(settings.MEDIA_URL,
                                       document_root=settings.MEDIA_ROOT)
