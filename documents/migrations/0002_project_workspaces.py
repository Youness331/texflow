import uuid

import django.db.models.deletion
import documents.models
from django.db import migrations, models


def create_projects_for_existing_documents(apps, schema_editor):
    Document = apps.get_model("documents", "Document")
    Project = apps.get_model("documents", "Project")

    for document in Document.objects.filter(project__isnull=True).iterator():
        project = Project.objects.create(name=document.title)
        Document.objects.filter(pk=document.pk).update(
            project=project,
            title="main.tex",
            is_main=True,
        )


def restore_standalone_documents(apps, schema_editor):
    Document = apps.get_model("documents", "Document")
    Project = apps.get_model("documents", "Project")

    for document in Document.objects.exclude(project__isnull=True).iterator():
        project_name = document.project.name
        Document.objects.filter(pk=document.pk).update(
            project=None,
            title=project_name,
            is_main=False,
        )
    Project.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Project",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("name", models.CharField(max_length=200)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["-updated_at", "-created_at"],
            },
        ),
        migrations.AddField(
            model_name="document",
            name="is_main",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="document",
            name="project",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="documents",
                to="documents.project",
            ),
        ),
        migrations.CreateModel(
            name="ProjectAsset",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("name", models.CharField(max_length=200)),
                (
                    "file",
                    models.FileField(upload_to=documents.models.project_asset_upload_to),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "project",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="assets",
                        to="documents.project",
                    ),
                ),
            ],
            options={
                "ordering": ["name"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("project", "name"),
                        name="unique_asset_name_per_project",
                    )
                ],
            },
        ),
        migrations.RunPython(
            create_projects_for_existing_documents,
            restore_standalone_documents,
        ),
        migrations.AlterField(
            model_name="document",
            name="project",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="documents",
                to="documents.project",
            ),
        ),
        migrations.AddConstraint(
            model_name="document",
            constraint=models.UniqueConstraint(
                fields=("project", "title"),
                name="unique_document_title_per_project",
            ),
        ),
        migrations.AddConstraint(
            model_name="document",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_main", True)),
                fields=("project",),
                name="unique_main_document_per_project",
            ),
        ),
    ]
