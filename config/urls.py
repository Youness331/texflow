from django.urls import include, path
from django.views.generic import TemplateView


urlpatterns = [
    path("", TemplateView.as_view(template_name="projects.html"), name="home"),
    path(
        "projects/<uuid:project_id>/",
        TemplateView.as_view(template_name="index.html"),
        name="project-editor",
    ),
    path("api/", include("documents.urls")),
]
