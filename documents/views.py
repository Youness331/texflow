import mimetypes
import re
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .latex import (
    LatexCompilationError,
    LatexCompilationTimedOut,
    LatexEngineUnavailable,
    compile_latex,
)
from .models import CompiledVersion, Document, Project, ProjectAsset
from .serializers import (
    CompiledVersionSerializer,
    DocumentSerializer,
    ProjectAssetSerializer,
    ProjectDocumentCreateSerializer,
    ProjectSerializer,
)

MAX_IMAGE_SIZE = 10 * 1024 * 1024
SAFE_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,195}\.[A-Za-z0-9]{1,10}")
IMAGE_SIGNATURES = {
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
}


def _validate_file_name(name, extension):
    if (
        not isinstance(name, str)
        or not name
        or len(name) > 200
        or not SAFE_FILE_NAME.fullmatch(name)
        or Path(name).suffix.lower() not in extension
    ):
        return False
    return True


def _file_name_exists(project, name, document_id=None, asset_id=None):
    documents = project.documents.filter(title=name)
    assets = project.assets.filter(name=name)
    if document_id is not None:
        documents = documents.exclude(pk=document_id)
    if asset_id is not None:
        assets = assets.exclude(pk=asset_id)
    return documents.exists() or assets.exists()


def _project_file_data(document):
    return {
        "id": str(document.id),
        "name": document.title,
        "kind": "latex",
        "source": document.source,
        "is_main": document.is_main,
        "updated_at": document.updated_at,
    }


def _compilation_error_response(error):
    if isinstance(error, LatexEngineUnavailable):
        return Response(
            {"error": {"code": "latex_engine_unavailable", "message": str(error)}},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if isinstance(error, LatexCompilationError):
        return Response(
            {"error": {"code": "latex_compilation_failed", "message": error.message}},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if isinstance(error, LatexCompilationTimedOut):
        return Response(
            {"error": {"code": "latex_compilation_timed_out", "message": str(error)}},
            status=status.HTTP_504_GATEWAY_TIMEOUT,
        )
    raise error


def _save_compiled_version(document, source, pdf_bytes, context):
    with transaction.atomic():
        locked_document = Document.objects.select_for_update().get(pk=document.pk)
        latest_number = locked_document.versions.aggregate(latest=Max("number"))[
            "latest"
        ]
        version = CompiledVersion(
            document=locked_document,
            number=(latest_number or 0) + 1,
            source=source,
        )
        version.pdf.save(
            f"{locked_document.pk}-v{version.number}.pdf",
            ContentFile(pdf_bytes),
            save=True,
        )

    serializer = CompiledVersionSerializer(version, context=context)
    return Response(serializer.data, status=status.HTTP_201_CREATED)


def _delete_document_and_versions(document):
    was_main = document.is_main
    for version in document.versions.all():
        version.pdf.delete(save=False)
    document.delete()
    if was_main:
        replacement = document.project.documents.order_by("created_at", "id").first()
        if replacement is not None:
            replacement.is_main = True
            replacement.save(update_fields=["is_main", "updated_at"])


class ProjectViewSet(viewsets.ModelViewSet):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer
    permission_classes = [AllowAny]
    lookup_value_converter = "uuid"

    def perform_destroy(self, instance):
        for document in instance.documents.all():
            for version in document.versions.all():
                version.pdf.delete(save=False)
        for asset in instance.assets.all():
            asset.file.delete(save=False)
        instance.delete()

    @action(detail=True, methods=["post"], url_path="compile")
    def compile(self, request, pk=None):
        project = self.get_object()
        main_document = project.documents.filter(is_main=True).first()
        if main_document is None:
            return Response(
                {"detail": "Add a LaTeX file and mark it as the main file first."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        dependencies = {
            document.title: document.source
            for document in project.documents.exclude(pk=main_document.pk)
        }
        for asset in project.assets.all():
            with asset.file.open("rb") as image_file:
                dependencies[asset.name] = image_file.read()

        try:
            pdf_bytes = compile_latex(
                main_document.source,
                filename=(
                    main_document.title
                    if _validate_file_name(main_document.title, {".tex"})
                    else "main.tex"
                ),
                dependencies=dependencies,
            )
        except (
            LatexEngineUnavailable,
            LatexCompilationError,
            LatexCompilationTimedOut,
        ) as error:
            return _compilation_error_response(error)

        return _save_compiled_version(
            main_document,
            main_document.source,
            pdf_bytes,
            self.get_serializer_context(),
        )


class ProjectFilesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, project_id):
        project = get_object_or_404(Project, pk=project_id)
        files = [
            _project_file_data(document)
            for document in project.documents.order_by("-is_main", "title")
        ]
        files.extend(
            ProjectAssetSerializer(
                project.assets.all(),
                many=True,
                context={"request": request},
            ).data
        )
        return Response(files)

    def post(self, request, project_id):
        project = get_object_or_404(Project, pk=project_id)
        kind = request.data.get("kind")
        if kind == "latex":
            serializer = ProjectDocumentCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            name = serializer.validated_data["name"]
            if _file_name_exists(project, name):
                return Response(
                    {"name": ["A file with this name already exists in the project."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            is_main = serializer.validated_data.get(
                "is_main",
                not project.documents.exists(),
            )
            if not project.documents.exists():
                is_main = True
            with transaction.atomic():
                if is_main:
                    project.documents.filter(is_main=True).update(is_main=False)
                document = Document.objects.create(
                    project=project,
                    title=name,
                    source=serializer.validated_data["source"],
                    is_main=is_main,
                )
            return Response(_project_file_data(document), status=status.HTTP_201_CREATED)

        if kind == "image":
            uploaded_file = request.FILES.get("file")
            if uploaded_file is None:
                return Response(
                    {"file": ["Upload a PNG or JPEG image."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            name = Path(uploaded_file.name).name
            extension = Path(name).suffix.lower()
            if not _validate_file_name(name, IMAGE_SIGNATURES):
                return Response(
                    {"file": ["Use a simple PNG or JPEG file name."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if uploaded_file.size > MAX_IMAGE_SIZE:
                return Response(
                    {"file": ["Images must be 10 MB or smaller."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            signature = uploaded_file.read(8)
            uploaded_file.seek(0)
            expected_signature = IMAGE_SIGNATURES[extension]
            if not signature.startswith(expected_signature):
                return Response(
                    {"file": ["The uploaded file does not match its image extension."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if _file_name_exists(project, name):
                return Response(
                    {"file": ["A file with this name already exists in the project."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            asset = ProjectAsset.objects.create(
                project=project,
                name=name,
                file=uploaded_file,
            )
            return Response(
                ProjectAssetSerializer(
                    asset,
                    context={"request": request},
                ).data,
                status=status.HTTP_201_CREATED,
            )

        return Response(
            {"kind": ["Choose 'latex' or 'image'."]},
            status=status.HTTP_400_BAD_REQUEST,
        )


class ProjectFileDetailView(APIView):
    permission_classes = [AllowAny]

    def patch(self, request, project_id, file_id):
        project = get_object_or_404(Project, pk=project_id)
        document = project.documents.filter(pk=file_id).first()
        if document is not None:
            return self._update_document(request, project, document)

        asset = project.assets.filter(pk=file_id).first()
        if asset is not None:
            name = request.data.get("name", asset.name)
            if not isinstance(name, str):
                return Response(
                    {"name": ["File name must be text."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            name = name.strip()
            extension = Path(asset.name).suffix.lower()
            if not _validate_file_name(name, {extension}):
                return Response(
                    {"name": ["The new name must keep the same image extension."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if _file_name_exists(project, name, asset_id=asset.id):
                return Response(
                    {"name": ["A file with this name already exists in the project."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            asset.name = name
            asset.save(update_fields=["name", "updated_at"])
            return Response(
                ProjectAssetSerializer(asset, context={"request": request}).data
            )

        return Response(status=status.HTTP_404_NOT_FOUND)

    def _update_document(self, request, project, document):
        data = request.data
        name = data.get("name", document.title)
        name_changed = name != document.title
        if name_changed and not _validate_file_name(name, {".tex"}):
            return Response(
                {"name": ["Use a simple .tex file name."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if name_changed and _file_name_exists(
            project,
            name,
            document_id=document.id,
        ):
            return Response(
                {"name": ["A file with this name already exists in the project."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        source = data.get("source", document.source)
        if not isinstance(source, str) or len(source) > 200_000:
            return Response(
                {"source": ["LaTeX source must be a string of 200,000 characters or fewer."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if "is_main" in data:
            is_main = data["is_main"]
            if not isinstance(is_main, bool):
                return Response(
                    {"is_main": ["This field must be a boolean."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not is_main and document.is_main:
                return Response(
                    {"is_main": ["Choose another main file before changing this one."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            is_main = document.is_main

        with transaction.atomic():
            if is_main:
                project.documents.exclude(pk=document.pk).filter(is_main=True).update(
                    is_main=False
                )
            document.title = name
            document.source = source
            document.is_main = is_main
            document.save()
        return Response(_project_file_data(document))

    def delete(self, request, project_id, file_id):
        project = get_object_or_404(Project, pk=project_id)
        document = project.documents.filter(pk=file_id).first()
        if document is not None:
            _delete_document_and_versions(document)
            return Response(status=status.HTTP_204_NO_CONTENT)

        asset = project.assets.filter(pk=file_id).first()
        if asset is not None:
            asset.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)

        return Response(status=status.HTTP_404_NOT_FOUND)


class DocumentViewSet(viewsets.ModelViewSet):
    queryset = Document.objects.all()
    serializer_class = DocumentSerializer
    permission_classes = [AllowAny]
    lookup_value_converter = "uuid"

    def perform_create(self, serializer):
        title = serializer.validated_data["title"]
        project = Project.objects.create(name=title)
        serializer.save(project=project, is_main=True)

    def perform_destroy(self, instance):
        _delete_document_and_versions(instance)

    @action(detail=True, methods=["get"], url_path="versions")
    def versions(self, request, pk=None):
        document = self.get_object()
        versions = document.versions.all()
        serializer = CompiledVersionSerializer(
            versions,
            many=True,
            context=self.get_serializer_context(),
        )
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="compile")
    def compile(self, request, pk=None):
        document = self.get_object()
        compiled_source = document.source
        try:
            pdf_bytes = compile_latex(compiled_source)
        except (
            LatexEngineUnavailable,
            LatexCompilationError,
            LatexCompilationTimedOut,
        ) as error:
            return _compilation_error_response(error)
        return _save_compiled_version(
            document,
            compiled_source,
            pdf_bytes,
            self.get_serializer_context(),
        )


def download_version(request, version_id):
    version = get_object_or_404(CompiledVersion, pk=version_id)
    return FileResponse(
        version.pdf.open("rb"),
        as_attachment=True,
        filename=f"document-v{version.number}.pdf",
        content_type="application/pdf",
    )


def download_asset(request, asset_id):
    asset = get_object_or_404(ProjectAsset, pk=asset_id)
    return FileResponse(
        asset.file.open("rb"),
        as_attachment=False,
        filename=asset.name,
        content_type=mimetypes.guess_type(asset.name)[0],
    )
