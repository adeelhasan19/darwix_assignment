from rest_framework import serializers

class BlogSuggestionSerializer(serializers.Serializer):
    body_markdown = serializers.CharField()
    tone = serializers.ChoiceField(
        choices=['formal', 'casual', 'clickbait', 'neutral'],
        required=False,
        default='neutral'
    )