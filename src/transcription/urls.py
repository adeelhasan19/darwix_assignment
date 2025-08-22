from django.urls import path
from . import views


urlpatterns = [
    
    path('api/v1/transcribe', views.transcribe, name='transcribe'),
    path('api/v1/transcribe/<uuid:task_id>/stream', views.stream_results, name='stream_results'),
]