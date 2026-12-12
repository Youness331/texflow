import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from .latex import (
    LatexCompilationError,
    LatexCompilationTimedOut,
    LatexEngineUnavailable,
    compile_latex,
)
from .models import CompiledVersion, Document, Project


def create_document(title="Resume", source=""):
    project = Project.objects.create(name=title)
    return Document.objects.create(
        project=project,
        title=title,
        source=source,
        is_main=True,
    )


class DocumentApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.media_directory = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.settings_override.enable()

    def tearDown(self):
        self.settings_override.disable()
        self.media_directory.cleanup()

    def test_create_update_and_delete_document(self):
        response = self.client.post(
            reverse("document-list"),
            {"title": "  Resume  ", "source": "\\documentclass{article}"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        document_id = response.data["id"]
        self.assertEqual(response.data["title"], "Resume")

        response = self.client.patch(
            reverse("document-detail", kwargs={"pk": document_id}),
            {"source": "\\begin{document}Updated\\end{document}"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Updated", response.data["source"])

        response = self.client.delete(
            reverse("document-detail", kwargs={"pk": document_id})
        )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Document.objects.filter(pk=document_id).exists())

    def test_rejects_blank_title(self):
        response = self.client.post(
            reverse("document-list"),
            {"title": "   "},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("title", response.data)

    @patch("documents.views.compile_latex", return_value=b"%PDF-1.4 test")
    def test_compile_creates_immutable_version_and_download(self, compile_mock):
        document = create_document(
            source="\\begin{document}First\\end{document}",
        )
        compile_url = reverse("document-compile", kwargs={"pk": document.pk})

        first_response = self.client.post(compile_url)
        self.assertEqual(first_response.status_code, 201)
        first_version_id = first_response.data["id"]
        self.assertEqual(first_response.data["number"], 1)

        document.source = "\\begin{document}Second\\end{document}"
        document.save()
        second_response = self.client.post(compile_url)
        self.assertEqual(second_response.status_code, 201)
        self.assertEqual(second_response.data["number"], 2)

        first_version = CompiledVersion.objects.get(pk=first_version_id)
        self.assertIn("First", first_version.source)
        compile_mock.assert_any_call(first_version.source)

        versions_response = self.client.get(
            reverse("document-versions", kwargs={"pk": document.pk})
        )
        self.assertEqual(versions_response.status_code, 200)
        self.assertEqual([item["number"] for item in versions_response.data], [2, 1])

        download_response = self.client.get(
            reverse("version-download", kwargs={"version_id": first_version.pk})
        )
        self.assertEqual(download_response.status_code, 200)
        self.assertEqual(download_response["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(download_response.streaming_content), b"%PDF-1.4 test")

    @patch(
        "documents.views.compile_latex",
        side_effect=LatexCompilationError("Missing \\begin{document}"),
    )
    def test_compile_error_does_not_create_version(self, compile_mock):
        document = create_document(title="Bad source", source="invalid")

        response = self.client.post(
            reverse("document-compile", kwargs={"pk": document.pk})
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.data["error"]["code"],
            "latex_compilation_failed",
        )
        self.assertEqual(document.versions.count(), 0)

    @patch("documents.views.compile_latex", side_effect=LatexEngineUnavailable("missing"))
    def test_missing_engine_returns_service_unavailable(self, compile_mock):
        document = create_document()

        response = self.client.post(
            reverse("document-compile", kwargs={"pk": document.pk})
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.data["error"]["code"],
            "latex_engine_unavailable",
        )

    @patch(
        "documents.views.compile_latex",
        side_effect=LatexCompilationTimedOut("timed out"),
    )
    def test_compile_timeout_returns_gateway_timeout(self, compile_mock):
        document = create_document()

        response = self.client.post(
            reverse("document-compile", kwargs={"pk": document.pk})
        )

        self.assertEqual(response.status_code, 504)
        self.assertEqual(
            response.data["error"]["code"],
            "latex_compilation_timed_out",
        )


class LatexCompilerTests(TestCase):
    @override_settings(PDFLATEX_COMMAND="fake-pdflatex", PDFLATEX_TIMEOUT=7)
    @patch("documents.latex.subprocess.run")
    def test_disables_shell_escape_and_returns_pdf(self, run_mock):
        def fake_run(command, cwd, **kwargs):
            (Path(cwd) / "document.pdf").write_bytes(b"%PDF-1.4 generated")
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        run_mock.side_effect = fake_run

        result = compile_latex("\\begin{document}Hi\\end{document}")

        self.assertEqual(result, b"%PDF-1.4 generated")
        command = run_mock.call_args.args[0]
        self.assertIn("-no-shell-escape", command)
        self.assertEqual(run_mock.call_args.kwargs["timeout"], 7)
        self.assertTrue(run_mock.call_args.kwargs["check"] is False)

    @override_settings(PDFLATEX_COMMAND="fake-pdflatex")
    @patch("documents.latex.subprocess.run")
    def test_writes_project_dependencies_and_uses_main_file_name(self, run_mock):
        def fake_run(command, cwd, **kwargs):
            workdir = Path(cwd)
            self.assertEqual(command[-1], "main.tex")
            self.assertEqual((workdir / "chapter.tex").read_text(encoding="utf-8"), "Chapter")
            self.assertEqual((workdir / "logo.png").read_bytes(), b"image-bytes")
            (workdir / "main.pdf").write_bytes(b"%PDF-1.4 generated")
            return subprocess.CompletedProcess(command, 0)

        run_mock.side_effect = fake_run

        result = compile_latex(
            "\\begin{document}\\input{chapter}\\end{document}",
            filename="main.tex",
            dependencies={
                "chapter.tex": "Chapter",
                "logo.png": b"image-bytes",
            },
        )

        self.assertEqual(result, b"%PDF-1.4 generated")

    def test_rejects_dependency_path_traversal(self):
        with self.assertRaises(LatexCompilationError):
            compile_latex("source", dependencies={"../outside.tex": "invalid"})

    @override_settings(PDFLATEX_COMMAND="missing-pdflatex")
    @patch("documents.latex.subprocess.run", side_effect=FileNotFoundError)
    def test_missing_binary_raises_clear_exception(self, run_mock):
        with self.assertRaises(LatexEngineUnavailable):
            compile_latex("\\begin{document}Hi\\end{document}")

    @patch("documents.latex.subprocess.run", side_effect=subprocess.TimeoutExpired("pdflatex", 1))
    def test_timeout_raises_clear_exception(self, run_mock):
        with self.assertRaises(LatexCompilationTimedOut):
            compile_latex("\\begin{document}Hi\\end{document}")

    @patch(
        "documents.latex.subprocess.run",
        return_value=subprocess.CompletedProcess(
            ["pdflatex"],
            1,
            stdout="error output",
            stderr="",
        ),
    )
    def test_failed_compilation_returns_log(self, run_mock):
        def failed_run(command, **kwargs):
            kwargs["stdout"].write(b"x" * 5000 + b"error output")
            return subprocess.CompletedProcess(command, 1)

        run_mock.side_effect = failed_run
        with self.assertRaises(LatexCompilationError) as error:
            compile_latex("\\begin{document}broken")
        self.assertLessEqual(len(error.exception.message), 4000)
        self.assertTrue(error.exception.message.endswith("error output"))


class ProjectApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.media_directory = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.settings_override.enable()
        response = self.client.post(
            reverse("project-list"),
            {"name": "Resume"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.project = response.data
        self.files_url = reverse(
            "project-files",
            kwargs={"project_id": self.project["id"]},
        )

    def tearDown(self):
        self.settings_override.disable()
        self.media_directory.cleanup()

    def create_latex_file(self, name, source="", is_main=None):
        payload = {"kind": "latex", "name": name, "source": source}
        if is_main is not None:
            payload["is_main"] = is_main
        return self.client.post(self.files_url, payload, format="json")

    def test_project_list_includes_file_count_and_last_modified(self):
        response = self.client.get(reverse("project-list"))

        self.assertEqual(response.status_code, 200)
        project = next(
            item for item in response.data if item["id"] == self.project["id"]
        )
        self.assertEqual(project["name"], "Resume")
        self.assertEqual(project["file_count"], 0)
        self.assertIn("updated_at", project)

    def test_project_files_have_a_single_promoted_main_file(self):
        main_response = self.create_latex_file("main.tex", "\\input{chapter.tex}")
        chapter_response = self.create_latex_file("chapter.tex", "Chapter")

        self.assertEqual(main_response.status_code, 201)
        self.assertTrue(main_response.data["is_main"])
        self.assertEqual(chapter_response.status_code, 201)
        self.assertFalse(chapter_response.data["is_main"])

        detail_url = reverse(
            "project-file-detail",
            kwargs={
                "project_id": self.project["id"],
                "file_id": chapter_response.data["id"],
            },
        )
        response = self.client.patch(
            detail_url,
            {"is_main": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_main"])

        main_detail_url = reverse(
            "project-file-detail",
            kwargs={
                "project_id": self.project["id"],
                "file_id": main_response.data["id"],
            },
        )
        self.assertEqual(self.client.delete(detail_url).status_code, 204)
        remaining_file = self.client.get(self.files_url).data[0]
        self.assertEqual(remaining_file["id"], main_response.data["id"])
        self.assertTrue(remaining_file["is_main"])
        self.assertEqual(self.client.delete(main_detail_url).status_code, 204)

    @patch("documents.views.compile_latex", return_value=b"%PDF-1.4 test")
    def test_image_upload_is_available_to_project_compilation(self, compile_mock):
        source = "\\begin{document}\\includegraphics{logo.png}\\end{document}"
        main = self.create_latex_file("main.tex", source)
        image_bytes = b"\x89PNG\r\n\x1a\nimage-data"
        image = SimpleUploadedFile(
            "logo.png",
            image_bytes,
            content_type="image/png",
        )
        upload_response = self.client.post(
            self.files_url,
            {"kind": "image", "file": image},
            format="multipart",
        )

        self.assertEqual(upload_response.status_code, 201)
        self.assertEqual(upload_response.data["kind"], "image")
        compile_response = self.client.post(
            reverse("project-compile", kwargs={"pk": self.project["id"]})
        )

        self.assertEqual(compile_response.status_code, 201)
        compile_mock.assert_called_once_with(
            source,
            filename="main.tex",
            dependencies={"logo.png": image_bytes},
        )
        download_response = self.client.get(upload_response.data["download_url"])
        self.assertEqual(download_response.status_code, 200)
        self.assertEqual(b"".join(download_response.streaming_content), image_bytes)
        self.assertTrue(main.data["is_main"])

    def test_rejects_non_image_upload_and_duplicate_project_file_names(self):
        self.create_latex_file("main.tex")
        duplicate = self.create_latex_file("main.tex")
        self.assertEqual(duplicate.status_code, 400)

        invalid_image = SimpleUploadedFile(
            "photo.jpg",
            b"not an image",
            content_type="image/jpeg",
        )
        response = self.client.post(
            self.files_url,
            {"kind": "image", "file": invalid_image},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)

    def test_project_last_modified_changes_when_file_changes(self):
        file_response = self.create_latex_file("main.tex", "before")
        project = Project.objects.get(pk=self.project["id"])
        original_time = project.updated_at
        document = Document.objects.get(pk=file_response.data["id"])
        Document.objects.filter(pk=document.pk).update(updated_at=original_time)
        Project.objects.filter(pk=project.pk).update(updated_at=original_time)

        detail_url = reverse(
            "project-file-detail",
            kwargs={
                "project_id": project.pk,
                "file_id": document.pk,
            },
        )
        response = self.client.patch(
            detail_url,
            {"source": "after"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        project.refresh_from_db()
        self.assertGreater(project.updated_at, original_time)
