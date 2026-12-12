import re

from django.urls import reverse
from rest_framework import serializers

from .models import CompiledVersion, Document, Project, ProjectAsset

SAFE_TEX_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,195}\.tex", re.IGNORECASE)


class DocumentSerializer(serializers.ModelSerializer):
    title = serializers.CharField(max_length=200, required=False, default="Untitled document")
    source = serializers.CharField(max_length=200_000, required=False, allow_blank=True, default="")

    class Meta:
        model = Document
        fields = ["id", "title", "source", "created_at", "updated_at", "is_main"]
        read_only_fields = ["id", "created_at", "updated_at", "is_main"]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Title cannot be blank.")
        return value


class ProjectSerializer(serializers.ModelSerializer):
    file_count = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = ["id", "name", "file_count", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_file_count(self, project):
        return project.documents.count() + project.assets.count()

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Project name cannot be blank.")
        return value


class ProjectDocumentCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    source = serializers.CharField(
        max_length=200_000,
        required=False,
        allow_blank=True,
        default="",
    )
    is_main = serializers.BooleanField(required=False)

    def validate_name(self, value):
        value = value.strip()
        if not SAFE_TEX_NAME.fullmatch(value):
            raise serializers.ValidationError(
                "LaTeX file names must be simple .tex file names."
            )
        return value


class ProjectAssetSerializer(serializers.ModelSerializer):
    kind = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = ProjectAsset
        fields = ["id", "name", "kind", "updated_at", "download_url"]
        read_only_fields = fields

    def get_kind(self, asset):
        return "image"

    def get_download_url(self, asset):
        return reverse("asset-download", kwargs={"asset_id": asset.id})


class CompiledVersionSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = CompiledVersion
        fields = ["id", "number", "source", "created_at", "download_url"]
        read_only_fields = fields

    def get_download_url(self, version):
        return reverse("version-download", kwargs={"version_id": version.id})
