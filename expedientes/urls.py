from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("expedientes/nuevo/", views.nuevo, name="nuevo"),
    path("expedientes/ejemplo/<slug:clave>/", views.crear_ejemplo, name="crear_ejemplo"),
    path("expedientes/<int:pk>/", views.detalle, name="expediente"),
    path("expedientes/<int:pk>/agregar/", views.agregar, name="agregar"),
    path("expedientes/<int:pk>/eliminar/", views.eliminar, name="eliminar"),
    path("documentos/<int:pk>/quitar/", views.quitar, name="quitar"),
    path("documentos/<int:pk>/paginas/<int:numero>.png", views.pagina_png, name="pagina"),
    path("documentos/<int:pk>/reintentar/", views.reintentar, name="reintentar"),
    path("observaciones/<int:pk>/decidir/", views.decidir_observacion, name="decidir"),
    path("observaciones/<int:pk>/corregir/", views.corregir_observacion, name="corregir"),
]
