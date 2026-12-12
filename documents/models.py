import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone


def project_asset_upload_to(instance, filename):
    return f"project-assets/{instance.project_id}/{filename}"


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]

    def __str__(self):
        return self.name


class Document(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    title = models.CharField(max_length=200)
    source = models.TextField(blank=True, default="")
    is_main = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "title"],
                name="unique_document_title_per_project",
            ),
            models.UniqueConstraint(
                fields=["project"],
                condition=Q(is_main=True),
                name="unique_main_document_per_project",
            ),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        project_id = self.project_id
        super().save(*args, **kwargs)
        Project.objects.filter(pk=project_id).update(updated_at=timezone.now())

    def delete(self, *args, **kwargs):
        project_id = self.project_id
        result = super().delete(*args, **kwargs)
        Project.objects.filter(pk=project_id).update(updated_at=timezone.now())
        return result


class ProjectAsset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="assets",
    )
    name = models.CharField(max_length=200)
    file = models.FileField(upload_to=project_asset_upload_to)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "name"],
                name="unique_asset_name_per_project",
            )
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        project_id = self.project_id
        super().save(*args, **kwargs)
        Project.objects.filter(pk=project_id).update(updated_at=timezone.now())

    def delete(self, *args, **kwargs):
        project_id = self.project_id
        self.file.delete(save=False)
        result = super().delete(*args, **kwargs)
        Project.objects.filter(pk=project_id).update(updated_at=timezone.now())
        return result


class CompiledVersion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="versions",
    )
    number = models.PositiveIntegerField()
    source = models.TextField()
    pdf = models.FileField(upload_to="compiled_pdfs/%Y/%m/%d")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(
                fields=["document", "number"],
                name="unique_document_version_number",
            )
        ]

    def __str__(self):
        return f"{self.document.title} v{self.number}"
