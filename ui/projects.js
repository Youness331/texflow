const API_ROOT = "/api";
const STARTER_SOURCE = "\\documentclass{article}\n\\usepackage[margin=1in]{geometry}\n\\usepackage{graphicx}\n\n\\begin{document}\n\n\\section*{Hello, TexFlow}\nStart writing your document here.\n\n\\end{document}\n";

const projectRows = document.querySelector("#project-rows");
const projectSearch = document.querySelector("#project-search");
const projectAlert = document.querySelector("#project-alert");
const newProjectButton = document.querySelector("#new-project-button");
const projectDialog = document.querySelector("#new-project-dialog");
const projectForm = document.querySelector("#new-project-form");
const projectNameInput = document.querySelector("#new-project-name");
const createProjectButton = document.querySelector("#create-project-button");

let projects = [];

async function apiRequest(path, options = {}) {
  const response = await fetch(`${API_ROOT}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const message = body?.error?.message
      || body?.detail
      || Object.values(body || {}).flat().join(" ")
      || `Request failed (${response.status}).`;
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function showError(message) {
  projectAlert.textContent = message;
  projectAlert.classList.remove("d-none");
}

function clearError() {
  projectAlert.textContent = "";
  projectAlert.classList.add("d-none");
}

function formatLastEdited(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Unknown";
  const elapsedSeconds = Math.round((date.getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (Math.abs(elapsedSeconds) < 60) return formatter.format(elapsedSeconds, "second");
  if (Math.abs(elapsedSeconds) < 3600) return formatter.format(Math.round(elapsedSeconds / 60), "minute");
  if (Math.abs(elapsedSeconds) < 86400) return formatter.format(Math.round(elapsedSeconds / 3600), "hour");
  if (Math.abs(elapsedSeconds) < 604800) return formatter.format(Math.round(elapsedSeconds / 86400), "day");
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  }).format(date);
}

function renderProjects() {
  projectRows.replaceChildren();
  const query = projectSearch.value.trim().toLocaleLowerCase();
  const visibleProjects = projects.filter((project) => (
    project.name.toLocaleLowerCase().includes(query)
  ));

  if (visibleProjects.length === 0) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 4;
    cell.className = "text-muted py-5 text-center";
    cell.textContent = projects.length
      ? "No projects match your search."
      : "No projects yet. Create one to get started.";
    row.append(cell);
    projectRows.append(row);
    return;
  }

  for (const project of visibleProjects) {
    const row = document.createElement("tr");
    const nameCell = document.createElement("td");
    nameCell.className = "py-3 ps-3";
    const nameLink = document.createElement("a");
    nameLink.className = "project-link";
    nameLink.href = `/projects/${project.id}/`;
    nameLink.textContent = project.name;
    nameCell.append(nameLink);

    const filesCell = document.createElement("td");
    filesCell.className = "text-muted";
    filesCell.textContent = `${project.file_count} ${project.file_count === 1 ? "file" : "files"}`;

    const modifiedCell = document.createElement("td");
    modifiedCell.className = "text-muted";
    modifiedCell.textContent = formatLastEdited(project.updated_at);
    modifiedCell.title = new Date(project.updated_at).toLocaleString();

    const actionCell = document.createElement("td");
    actionCell.className = "text-end pe-3";
    const openLink = document.createElement("a");
    openLink.className = "btn btn-sm btn-outline-light";
    openLink.href = `/projects/${project.id}/`;
    openLink.textContent = "Open";
    actionCell.append(openLink);

    row.append(nameCell, filesCell, modifiedCell, actionCell);
    projectRows.append(row);
  }
}

async function loadProjects() {
  try {
    projects = await apiRequest("/projects/");
    renderProjects();
    clearError();
  } catch (error) {
    showError(`Could not load projects: ${error.message}`);
    projectRows.replaceChildren();
  }
}

function openProjectDialog() {
  clearError();
  projectNameInput.value = "";
  projectDialog.showModal();
  projectNameInput.focus();
}

async function createProject(event) {
  event.preventDefault();
  const name = projectNameInput.value.trim();
  if (!name) {
    projectNameInput.focus();
    return;
  }

  createProjectButton.disabled = true;
  createProjectButton.textContent = "Creating…";
  try {
    const project = await apiRequest("/projects/", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
    try {
      await apiRequest(`/projects/${project.id}/files/`, {
        method: "POST",
        body: JSON.stringify({
          kind: "latex",
          name: "main.tex",
          source: STARTER_SOURCE,
        }),
      });
      window.location.assign(`/projects/${project.id}/`);
    } catch (error) {
      projectDialog.close();
      await loadProjects();
      showError(`Project created, but its starter file could not be created: ${error.message}`);
    }
  } catch (error) {
    showError(`Could not create project: ${error.message}`);
  } finally {
    createProjectButton.disabled = false;
    createProjectButton.textContent = "Create project";
  }
}

newProjectButton.addEventListener("click", openProjectDialog);
projectForm.addEventListener("submit", createProject);
projectSearch.addEventListener("input", renderProjects);
document.querySelector("#close-dialog-button").addEventListener("click", () => projectDialog.close());
document.querySelector("#cancel-project-button").addEventListener("click", () => projectDialog.close());

loadProjects();
