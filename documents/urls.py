from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import DocumentViewSet, download_version

router = SimpleRouter(use_regex_path=False)
router.register("documents", DocumentViewSet, basename="document")

urlpatterns = router.urls + [
    path(
        "versions/<uuid:version_id>/download/",
        download_version,
        name="version-download",
    ),
]
