from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    DocumentViewSet,
    ProjectFileDetailView,
    ProjectFilesView,
    ProjectViewSet,
    download_asset,
    download_version,
)

router = SimpleRouter(use_regex_path=False)
router.register("projects", ProjectViewSet, basename="project")
router.register("documents", DocumentViewSet, basename="document")

urlpatterns = router.urls + [
    path(
        "projects/<uuid:project_id>/files/",
        ProjectFilesView.as_view(),
        name="project-files",
    ),
    path(
        "projects/<uuid:project_id>/files/<uuid:file_id>/",
        ProjectFileDetailView.as_view(),
        name="project-file-detail",
    ),
    path(
        "versions/<uuid:version_id>/download/",
        download_version,
        name="version-download",
    ),
    path(
        "assets/<uuid:asset_id>/download/",
        download_asset,
        name="asset-download",
    ),
]
