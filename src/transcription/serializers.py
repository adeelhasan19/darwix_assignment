from rest_framework import serializers

class TranscriptionSerializer(serializers.Serializer):
    file = serializers.FileField(required=False)
    url = serializers.URLField(required=False)

    def validate(self, data):

        if not data.get('file') and not data.get('url'):
            raise serializers.ValidationError(
                "Either 'file' or 'url' parameter must be provided."
            )
        
        if data.get('file') and data.get('url'):
            raise serializers.ValidationError(
                "Provide either 'file' or 'url', not both."
            )
        
        # Validate file format
        if data.get('file'):
            file = data['file']
            allowed_extensions = ['wav', 'mp3', 'flac']
            file_extension = file.name.lower().split('.')[-1]
            
            if file_extension not in allowed_extensions:
                raise serializers.ValidationError(
                    f"Unsupported file format. Allowed formats: {', '.join(allowed_extensions)}"
                )
            
            # Check file size (120 minutes max at ~1MB per minute estimate)
            max_size = 120 * 1024 * 1024  # 120 MB rough estimate
            if file.size > max_size:
                raise serializers.ValidationError(
                    "Audio file too large. Maximum duration is 120 minutes."
                )
        
        return data