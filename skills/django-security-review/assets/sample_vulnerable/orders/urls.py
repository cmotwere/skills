# Sample URLs, used by selftest.py.
from django.contrib import admin
from django.urls import path

from . import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("orders/", api.list_orders),
]
