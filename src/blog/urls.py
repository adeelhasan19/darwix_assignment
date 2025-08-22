from django.urls import path
from . import views

urlpatterns = [
    path('api/v1/blog/suggest', views.suggest_metadata, name='suggest_metadata'),
]