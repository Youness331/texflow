from rest_framework import viewsets
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .latex import (
    LatexCompilationError,
    LatexCompilationTimedOut,
    LatexEngineUnavailable,
    compile_latex,
)
from .models import CompiledVersion, Document
from .serializers import CompiledVersionSerializer, DocumentSerializer


class DocumentViewSet(viewsets.ModelViewSet):
    queryset = Document.objects.all()
    serializer_class = DocumentSerializer
    permission_classes = [AllowAny]
    lookup_value_converter = "uuid"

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
        except LatexEngineUnavailable as error:
            return Response(
                {"error": {"code": "latex_engine_unavailable", "message": str(error)}},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except LatexCompilationError as error:
            return Response(
                {"error": {"code": "latex_compilation_failed", "message": error.message}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except LatexCompilationTimedOut as error:
            return Response(
                {"error": {"code": "latex_compilation_timed_out", "message": str(error)}},
                status=status.HTTP_504_GATEWAY_TIMEOUT,
            )

        with transaction.atomic():
            locked_document = Document.objects.select_for_update().get(pk=document.pk)
            latest_number = locked_document.versions.aggregate(
                latest=Max("number")
            )["latest"]
            version = CompiledVersion(
                document=locked_document,
                number=(latest_number or 0) + 1,
                source=compiled_source,
            )
            version.pdf.save(
                f"{locked_document.pk}-v{version.number}.pdf",
                ContentFile(pdf_bytes),
                save=True,
            )

        serializer = CompiledVersionSerializer(
            version,
            context=self.get_serializer_context(),
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)


def download_version(request, version_id):
    version = get_object_or_404(CompiledVersion, pk=version_id)
    return FileResponse(
        version.pdf.open("rb"),
        as_attachment=True,
        filename=f"document-v{version.number}.pdf",
        content_type="application/pdf",
    )
