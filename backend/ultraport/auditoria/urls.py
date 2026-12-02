from django.urls import path

from .views import AccionesAuditoriaView, RegistroAuditoriaListView

urlpatterns = [
    path('auditoria/', RegistroAuditoriaListView.as_view(), name='auditoria'),
    path('auditoria/acciones/', AccionesAuditoriaView.as_view(), name='auditoria_acciones'),
]
