const API_ROOT = "/api";
const STARTER_SOURCE = "\\documentclass{article}\n\\usepackage[margin=1in]{geometry}\n\\usepackage{graphicx}\n\n\\begin{document}\n\n\\section*{Hello, TexFlow}\nStart writing your document here.\n\n\\end{document}\n";

const projectId = document.body.dataset.projectId;
const projectNameInput = document.querySelector("#project-name");
const fileNameInput = document.querySelector("#file-name");
const sourceInput = document.querySelector("#latex-source");
const fileList = document.querySelector("#file-list");
const saveStatus = document.querySelector("#save-status");
const fileStatus = document.querySelector("#file-status");
const saveButton = document.querySelector("#save-button");
const newFileButton = document.querySelector("#new-file-button");
const newFileDialog = document.querySelector("#new-file-dialog");
const newFileForm = document.querySelector("#new-file-form");
const newFileNameInput = document.querySelector("#new-file-name");
const createFileButton = document.querySelector("#create-file-button");
const uploadImageButton = document.querySelector("#upload-image-button");
const imageUploadInput = document.querySelector("#image-upload-input");
const mainFileButton = document.querySelector("#main-file-button");
const mainFileBadge = document.querySelector("#main-file-badge");
const deleteFileButton = document.querySelector("#delete-file-button");
const compileButton = document.querySelector("#compile-button");
const sourceCount = document.querySelector("#source-count");
const alertBox = document.querySelector("#editor-alert");
const previewFrame = document.querySelector("#pdf-preview");
const previewEmpty = document.querySelector("#preview-empty");
const downloadLink = document.querySelector("#download-link");
const imagePreviewPanel = document.querySelector("#image-preview-panel");
const imagePreview = document.querySelector("#image-preview");
const imageDownloadLink = document.querySelector("#image-download-link");

let project = null;
let files = [];
let activeFile = null;
let editRevision = 0;
let savedRevision = 0;
let savePromise = null;
let saveTimer = null;
let projectNameTimer = null;
let savedProjectName = "";
let previewObjectUrl = null;

async function apiRequest(path, options = {}) {
  const isFormData = options.body instanceof FormData;
  const response = await fetch(`${API_ROOT}${path}`, {
    ...options,
    headers: {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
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
  alertBox.textContent = message;
  alertBox.classList.remove("d-none");
}

function clearError() {
  alertBox.textContent = "";
  alertBox.classList.add("d-none");
}

function updateSourceCount() {
  sourceCount.textContent = `${sourceInput.value.length.toLocaleString()} / 200,000`;
}

function updateCompileButton() {
  compileButton.disabled = !files.some((file) => file.kind === "latex" && file.is_main);
}

function renderFiles() {
  fileList.replaceChildren();
  if (files.length === 0) {
    const emptyMessage = document.createElement("p");
    emptyMessage.className = "small text-muted mb-0";
    emptyMessage.textContent = "No files yet. Create a .tex file or upload an image.";
    fileList.append(emptyMessage);
    updateCompileButton();
    return;
  }

  for (const file of files) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `list-group-item list-group-item-action project-file d-flex align-items-center gap-2${file.id === activeFile?.id ? " active" : ""}`;
    const icon = document.createElement("span");
    icon.className = "badge rounded-pill text-bg-light border";
    icon.textContent = file.kind === "latex" ? "TeX" : "IMG";
    const name = document.createElement("span");
    name.className = "text-truncate flex-grow-1 text-start";
    name.textContent = file.name;
    button.append(icon, name);

    if (file.kind === "latex" && file.is_main) {
      const badge = document.createElement("span");
      badge.className = "badge text-bg-primary";
      badge.textContent = "Main";
      button.append(badge);
    }

    button.addEventListener("click", () => openFile(file.id));
    fileList.append(button);
  }
  updateCompileButton();
}

function updateFile(file) {
  const index = files.findIndex((item) => item.id === file.id);
  if (index === -1) files.push(file);
  else files[index] = file;
  if (activeFile?.id === file.id) activeFile = file;
  renderFiles();
}

function resetPreview() {
  if (previewObjectUrl) {
    URL.revokeObjectURL(previewObjectUrl);
    previewObjectUrl = null;
  }
  previewFrame.removeAttribute("src");
  previewFrame.classList.add("d-none");
  previewEmpty.classList.remove("d-none");
  downloadLink.href = "#";
  downloadLink.classList.add("disabled");
  downloadLink.setAttribute("aria-disabled", "true");
}

function renderActiveFile() {
  if (!activeFile) {
    resetPreview();
    fileNameInput.value = "";
    fileNameInput.disabled = true;
    sourceInput.value = "";
    sourceInput.disabled = true;
    sourceInput.classList.remove("d-none");
    imagePreviewPanel.classList.add("d-none");
    mainFileButton.disabled = true;
    mainFileButton.classList.remove("d-none");
    deleteFileButton.disabled = true;
    mainFileBadge.classList.add("d-none");
    fileStatus.textContent = "Choose or create a file to start.";
    updateSourceCount();
    renderFiles();
    return;
  }

  fileNameInput.value = activeFile.name;
  fileNameInput.disabled = false;
  deleteFileButton.disabled = false;
  resetPreview();

  if (activeFile.kind === "latex") {
    sourceInput.value = activeFile.source;
    sourceInput.disabled = false;
    sourceInput.classList.remove("d-none");
    imagePreviewPanel.classList.add("d-none");
    mainFileButton.classList.toggle("d-none", activeFile.is_main);
    mainFileButton.disabled = false;
    mainFileButton.textContent = activeFile.is_main ? "Main file" : "Set as main";
    mainFileBadge.classList.toggle("d-none", !activeFile.is_main);
    fileStatus.textContent = "Changes are saved to this project file.";
  } else {
    sourceInput.value = "";
    sourceInput.disabled = true;
    sourceInput.classList.add("d-none");
    imagePreviewPanel.classList.remove("d-none");
    imagePreview.src = activeFile.download_url;
    imagePreview.alt = activeFile.name;
    imageDownloadLink.href = activeFile.download_url;
    imageDownloadLink.download = activeFile.name;
    mainFileButton.classList.add("d-none");
    mainFileBadge.classList.add("d-none");
    fileStatus.textContent = "Image file in this project.";
  }

  updateSourceCount();
  renderFiles();
}

async function loadFiles(preferredFileId = null) {
  files = await apiRequest(`/projects/${projectId}/files/`);
  const mainFile = files.find((file) => file.kind === "latex" && file.is_main);
  activeFile = files.find((file) => file.id === preferredFileId)
    || files.find((file) => file.id === activeFile?.id)
    || mainFile
    || files[0]
    || null;
  editRevision = 0;
  savedRevision = 0;
  renderActiveFile();
}

async function loadWorkspace() {
  if (!projectId) {
    showError("Could not identify this project.");
    saveStatus.textContent = "Project unavailable";
    return;
  }

  try {
    project = await apiRequest(`/projects/${projectId}/`);
    projectNameInput.value = project.name;
    savedProjectName = project.name;
    await loadFiles();
    saveStatus.textContent = "All changes saved";
    clearError();
  } catch (error) {
    showError(`Could not load this project: ${error.message}`);
    saveStatus.textContent = "Connection error";
  }
}

async function saveProjectName() {
  window.clearTimeout(projectNameTimer);
  const name = projectNameInput.value.trim();
  if (name === savedProjectName) return;

  saveStatus.textContent = "Saving project…";
  try {
    project = await apiRequest(`/projects/${projectId}/`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    });
    savedProjectName = project.name;
    projectNameInput.value = project.name;
    saveStatus.textContent = "All changes saved";
    clearError();
  } catch (error) {
    showError(`Could not save project name: ${error.message}`);
    saveStatus.textContent = "Save failed";
    throw error;
  }
}

async function saveCurrentFile() {
  if (!activeFile || savedRevision >= editRevision) return;
  if (savePromise) return savePromise;
  savePromise = (async () => {
    while (savedRevision < editRevision) {
      const revision = editRevision;
      const file = activeFile;
      const payload = file.kind === "latex"
        ? { name: fileNameInput.value, source: sourceInput.value }
        : { name: fileNameInput.value };
      saveStatus.textContent = "Saving file…";
      const result = await apiRequest(
        `/projects/${projectId}/files/${file.id}/`,
        {
          method: "PATCH",
          body: JSON.stringify(payload),
        },
      );
      savedRevision = revision;
      activeFile = result;
      updateFile(result);
    }
    saveStatus.textContent = "All changes saved";
    clearError();
  })();

  try {
    await savePromise;
  } catch (error) {
    showError(`Could not save file: ${error.message}`);
    saveStatus.textContent = "Save failed";
    throw error;
  } finally {
    savePromise = null;
  }
}

function scheduleFileSave() {
  editRevision += 1;
  saveStatus.textContent = "Unsaved changes";
  if (activeFile?.kind === "latex") updateSourceCount();
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    saveCurrentFile().catch((error) => {
      console.error("Project file autosave failed:", error);
    });
  }, 800);
}

function scheduleProjectNameSave() {
  saveStatus.textContent = "Unsaved project name";
  window.clearTimeout(projectNameTimer);
  projectNameTimer = window.setTimeout(() => {
    saveProjectName().catch((error) => {
      console.error("Project name autosave failed:", error);
    });
  }, 800);
}

async function openFile(fileId) {
  if (activeFile?.id === fileId) return;
  try {
    window.clearTimeout(saveTimer);
    await saveCurrentFile();
    activeFile = files.find((file) => file.id === fileId) || null;
    editRevision = 0;
    savedRevision = 0;
    renderActiveFile();
    clearError();
  } catch (error) {
    showError(`Could not open file: ${error.message}`);
  }
}

async function createLatexFile() {
  const name = newFileNameInput.value.trim();
  if (!name) return;
  createFileButton.disabled = true;
  createFileButton.textContent = "Creating…";
  try {
    window.clearTimeout(saveTimer);
    await saveCurrentFile();
    const file = await apiRequest(`/projects/${projectId}/files/`, {
      method: "POST",
      body: JSON.stringify({
        kind: "latex",
        name,
        source: "",
      }),
    });
    newFileDialog.close();
    files.push(file);
    activeFile = file;
    editRevision = 0;
    savedRevision = 0;
    renderActiveFile();
    sourceInput.focus();
    clearError();
  } catch (error) {
    showError(`Could not create LaTeX file: ${error.message}`);
  } finally {
    createFileButton.disabled = false;
    createFileButton.textContent = "Create file";
  }
}

async function uploadImage() {
  const image = imageUploadInput.files[0];
  imageUploadInput.value = "";
  if (!image) return;

  try {
    window.clearTimeout(saveTimer);
    await saveCurrentFile();
    const formData = new FormData();
    formData.set("kind", "image");
    formData.set("file", image);
    const file = await apiRequest(`/projects/${projectId}/files/`, {
      method: "POST",
      body: formData,
    });
    files.push(file);
    activeFile = file;
    editRevision = 0;
    savedRevision = 0;
    renderActiveFile();
    clearError();
  } catch (error) {
    showError(`Could not upload image: ${error.message}`);
  }
}

async function setMainFile() {
  if (!activeFile || activeFile.kind !== "latex") return;
  try {
    window.clearTimeout(saveTimer);
    await saveCurrentFile();
    const file = await apiRequest(
      `/projects/${projectId}/files/${activeFile.id}/`,
      {
        method: "PATCH",
        body: JSON.stringify({ is_main: true }),
      },
    );
    await loadFiles(file.id);
    clearError();
  } catch (error) {
    showError(`Could not set the main file: ${error.message}`);
  }
}

async function deleteActiveFile() {
  if (!activeFile || !window.confirm(`Delete "${activeFile.name}"?`)) return;
  try {
    window.clearTimeout(saveTimer);
    await saveCurrentFile();
    await apiRequest(
      `/projects/${projectId}/files/${activeFile.id}/`,
      { method: "DELETE" },
    );
    const deletedFileId = activeFile.id;
    await loadFiles(deletedFileId);
    if (activeFile?.id === deletedFileId) {
      activeFile = null;
      renderActiveFile();
    }
    clearError();
  } catch (error) {
    showError(`Could not delete file: ${error.message}`);
  }
}

function handleEditorKeydown(event) {
  if (event.key === "Tab" && activeFile?.kind === "latex") {
    event.preventDefault();
    sourceInput.setRangeText(
      "  ",
      sourceInput.selectionStart,
      sourceInput.selectionEnd,
      "end",
    );
    sourceInput.dispatchEvent(new Event("input", { bubbles: true }));
  }
}

async function compileProject() {
  compileButton.disabled = true;
  clearError();
  try {
    window.clearTimeout(saveTimer);
    await saveProjectName();
    await saveCurrentFile();
    saveStatus.textContent = "Compiling PDF…";
    const version = await apiRequest(`/projects/${projectId}/compile/`, {
      method: "POST",
    });
    const pdfResponse = await fetch(version.download_url);
    if (!pdfResponse.ok) {
      throw new Error(`Could not load the compiled PDF (${pdfResponse.status}).`);
    }
    const pdfBlob = await pdfResponse.blob();
    if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
    previewObjectUrl = URL.createObjectURL(pdfBlob);
    previewFrame.src = previewObjectUrl;
    previewFrame.classList.remove("d-none");
    previewEmpty.classList.add("d-none");
    downloadLink.href = version.download_url;
    downloadLink.classList.remove("disabled");
    downloadLink.removeAttribute("aria-disabled");
    saveStatus.textContent = "Project compiled";
  } catch (error) {
    showError(`Could not compile project: ${error.message}`);
    saveStatus.textContent = "Compilation failed";
  } finally {
    updateCompileButton();
  }
}

saveButton.addEventListener("click", async () => {
  window.clearTimeout(saveTimer);
  try {
    await saveProjectName();
    await saveCurrentFile();
  } catch (error) {
    showError(`Could not save changes: ${error.message}`);
  }
});
projectNameInput.addEventListener("input", scheduleProjectNameSave);
projectNameInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    saveProjectName().catch((error) => {
      showError(`Could not save project name: ${error.message}`);
    });
    projectNameInput.blur();
  }
});
fileNameInput.addEventListener("input", scheduleFileSave);
sourceInput.addEventListener("input", scheduleFileSave);
sourceInput.addEventListener("keydown", handleEditorKeydown);
newFileButton.addEventListener("click", () => {
  newFileNameInput.value = "section.tex";
  newFileDialog.showModal();
  newFileNameInput.focus();
});
newFileForm.addEventListener("submit", (event) => {
  event.preventDefault();
  createLatexFile();
});
document.querySelector("#close-file-dialog-button").addEventListener("click", () => newFileDialog.close());
document.querySelector("#cancel-file-button").addEventListener("click", () => newFileDialog.close());
uploadImageButton.addEventListener("click", () => imageUploadInput.click());
imageUploadInput.addEventListener("change", uploadImage);
mainFileButton.addEventListener("click", setMainFile);
deleteFileButton.addEventListener("click", deleteActiveFile);
compileButton.addEventListener("click", compileProject);
document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    saveButton.click();
  } else if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    compileButton.click();
  }
});

resetPreview();
loadWorkspace();
