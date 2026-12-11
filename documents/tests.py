import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.staticfiles import finders
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from .latex import (
    LatexCompilationError,
    LatexCompilationTimedOut,
    LatexEngineUnavailable,
    compile_latex,
)
from .models import CompiledVersion, Document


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
        document = Document.objects.create(
            title="Resume",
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
        document = Document.objects.create(title="Bad source", source="invalid")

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
        document = Document.objects.create(title="Resume")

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
        document = Document.objects.create(title="Resume")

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


class EditorPageTests(TestCase):
    def test_editor_page_and_script_are_served(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TexFlow")
        self.assertContains(response, "/static/editor.js")
        self.assertContains(response, 'id="latex-source"')
        self.assertContains(response, 'id="compile-button"')
        self.assertContains(response, 'id="pdf-preview"')
        self.assertIsNotNone(finders.find("editor.js"))
