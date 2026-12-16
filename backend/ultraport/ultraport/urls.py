from django.conf import settings
from django.conf.urls.static import static
# importacion del administrador
# from django.contrib import admin

from django.urls import path, include

from .health import health
def api_no_encontrada(request, *args, **kwargs):
    return JsonResponse({'detail': 'Recurso no encontrado.'}, status=404)
urlpatterns = [
    # activador de django panel
    # path('admin/', admin.site.urls),
    path('api/health/', health, name='health'),
    path('api/', include('usuarios.urls')),
    path('api/', include('horario.urls')),
    path('api/', include('horario.urls_horario')),
    path('api/', include('auditoria.urls')),
    path('api/<path:ruta_inexistente>', api_no_encontrada),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)