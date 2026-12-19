"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from apps.common.autocompletar import urls as autocompletar_urls
from apps.portal.views import PortalLoginView, PortalLogoutView

urlpatterns = [
    *autocompletar_urls(),
    path('admin/', admin.site.urls),
    # Portal para el trabajo diario. Los usuarios externos que
    # trabajan en el admin son redirigidos allí desde el portal.
    path('login/', PortalLoginView.as_view(), name='login'),
    path('logout/', PortalLogoutView.as_view(), name='logout'),
    path('app/notificaciones/', include('apps.notificaciones.urls')),
    path('app/perfil/', include('apps.perfil.urls')),
    path('app/personal/', include('apps.perfil.urls_personal')),
    path('app/', include('apps.portal.urls')),
    path('', RedirectView.as_view(pattern_name='portal:inicio', permanent=False)),
]
