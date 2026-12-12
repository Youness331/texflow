from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse


class ProjectEditorPageTests(TestCase):
    def test_project_editor_page_and_script_are_served(self):
        project_id = "12345678-1234-5678-1234-567812345678"
        response = self.client.get(
            reverse("project-editor", kwargs={"project_id": project_id})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TexFlow")
        self.assertContains(response, "/static/editor.js")
        self.assertContains(response, 'id="file-list"')
        self.assertContains(response, 'id="new-file-button"')
        self.assertContains(response, 'id="latex-source"')
        self.assertContains(response, 'id="compile-button"')
        self.assertContains(response, 'id="pdf-preview"')
        self.assertIsNotNone(finders.find("editor.js"))


class ProjectsPageTests(TestCase):
    def test_projects_dashboard_and_script_are_served(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "All projects")
        self.assertContains(response, "Last edited")
        self.assertContains(response, 'id="project-search"')
        self.assertContains(response, 'id="new-project-button"')
        self.assertContains(response, "/static/projects.js")
        self.assertIsNotNone(finders.find("projects.js"))
