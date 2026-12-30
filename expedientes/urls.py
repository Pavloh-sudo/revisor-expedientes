from django.urls import path

from . import charla, cuentas, views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("entrar/", cuentas.Entrar.as_view(), name="entrar"),
    path("entrar/invitado/", cuentas.probar, name="probar"),
    path("entrar/local/", cuentas.entrar_local, name="entrar_local"),
    path("salir/", cuentas.salir, name="salir"),
    path("salud/", cuentas.salud, name="salud"),
    path("expedientes/nuevo/", views.nuevo, name="nuevo"),
    path("expedientes/ejemplo/<slug:clave>/", views.crear_ejemplo, name="crear_ejemplo"),
    path("expedientes/<int:pk>/", views.detalle, name="expediente"),
    path("expedientes/<int:pk>/agregar/", views.agregar, name="agregar"),
    path("expedientes/<int:pk>/eliminar/", views.eliminar, name="eliminar"),
    path("preguntar/", charla.preguntar, name="preguntar_a_todos"),
    path("preguntar/borrar/", charla.borrar, name="borrar_charla_de_todos"),
    path("expedientes/<int:pk>/preguntar/", charla.preguntar, name="preguntar"),
    path("expedientes/<int:pk>/preguntar/borrar/", charla.borrar, name="borrar_charla"),
    path("documentos/<int:pk>/quitar/", views.quitar, name="quitar"),
    path("documentos/<int:pk>/paginas/<int:numero>.png", views.pagina_png, name="pagina"),
    path("documentos/<int:pk>/reintentar/", views.reintentar, name="reintentar"),
    path("observaciones/<int:pk>/decidir/", views.decidir_observacion, name="decidir"),
    path("observaciones/<int:pk>/corregir/", views.corregir_observacion, name="corregir"),
]
