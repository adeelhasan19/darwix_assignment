from django.shortcuts import render

# Create your views here.
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.http import StreamingHttpResponse
from .models import TranscriptionTask
from .tasks import transcribe_audio_task
import json
import time
import os
import requests
from django.core.files.base import ContentFile


@api_view(['POST'])
# @permission_classes([IsAuthenticated])
def transcribe(request):
    file_obj = request.FILES.get('file')
    allowed_extensions = (".wav", ".mp3", ".flac")
    
    # Validate file type if file is uploaded
    if file_obj:
        file_extension = os.path.splitext(file_obj.name)[1].lower()
        if file_extension not in allowed_extensions:
            return Response(
                {"error": "Invalid file type. Only WAV, MP3, and FLAC are supported"}, 
                status=status.HTTP_400_BAD_REQUEST
            )  

    
    audio_url = request.query_params.get("url")      
    if not file_obj and not audio_url:
        return Response(
            {"error": "Either a file upload or a URL parameter is required"}, 
            status=status.HTTP_400_BAD_REQUEST
        )
    
    if not audio_url.lower().endswith(allowed_extensions):
        return Response(
            {"error": "Invalid audio format. Only WAV, MP3, and FLAC are supported."},
            status=400
        )

    task = TranscriptionTask.objects.create(user=request.user)
    
    # Handle file upload
    if file_obj:
        task.audio_file.save(file_obj.name, ContentFile(file_obj.read()))
        task.save()
    
    # Handle URL
    if audio_url:
        task.audio_url = audio_url
        task.save()

        
    transcribe_audio_task.delay(str(task.id))
    
    return Response({"task_id": task.id}, status=status.HTTP_202_ACCEPTED)


@api_view(['GET'])
# @permission_classes([IsAuthenticated])
def stream_results(request, task_id):
    try:
        task = TranscriptionTask.objects.get(id=task_id)
    except TranscriptionTask.DoesNotExist:
        return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)

    def event_stream():
        while True:
            task.refresh_from_db()
            if task.status in ['SUCCESS', 'FAILURE']:
                if task.status == 'SUCCESS':
                    yield f"data: {json.dumps(task.result)}\n\n"
                else:
                    yield f"data: {json.dumps({'error': 'Task failed'})}\n\n"
                break
            else:
                # Send progress update
                yield f"data: {json.dumps({'status': task.status, 'progress': 0})}\n\n"
            time.sleep(1)

    response = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    return response