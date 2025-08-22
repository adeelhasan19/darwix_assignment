from django.shortcuts import render

# Create your views here.
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
# from django_ratelimit.decorators import ratelimit
from .serializers import BlogSuggestionSerializer
from .services import BlogSuggestionService
# from .models import BlogSuggestion
import logging

logger = logging.getLogger(__name__)

@api_view(['POST'])
@permission_classes([IsAuthenticated])
# @ratelimit(key='user', rate='30/m', block=True)
def suggest_metadata(request):
    serializer = BlogSuggestionSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    

    try:
        service = BlogSuggestionService()
        suggestions = service.generate_suggestions(
            serializer.validated_data['body_markdown'],
            serializer.validated_data.get('tone', 'neutral')
        )
        
        return Response(suggestions, status=status.HTTP_200_OK)
    
    except Exception as e:
        logger.error(f"Error generating blog suggestions: {str(e)}")
        return Response(
            {"error": "Failed to generate suggestions"}, 
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )