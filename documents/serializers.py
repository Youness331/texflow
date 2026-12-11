from django.urls import reverse
from rest_framework import serializers

from .models import CompiledVersion, Document


class DocumentSerializer(serializers.ModelSerializer):
    title = serializers.CharField(max_length=200, required=False, default="Untitled document")
    source = serializers.CharField(max_length=200_000, required=False, allow_blank=True, default="")

    class Meta:
        model = Document
        fields = ["id", "title", "source", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Title cannot be blank.")
        return value


class CompiledVersionSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = CompiledVersion
        fields = ["id", "number", "source", "created_at", "download_url"]
        read_only_fields = fields

    def get_download_url(self, version):
        return reverse("version-download", kwargs={"version_id": version.id})
