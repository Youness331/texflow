const API_ROOT = "/api";
const STARTER_SOURCE = "\\documentclass{article}\n\\usepackage[margin=1in]{geometry}\n\n\\begin{document}\n\n\\section*{Hello, TexFlow}\nStart writing your document here.\n\n\\end{document}\n";

const titleInput = document.querySelector("#document-title");
const sourceInput = document.querySelector("#latex-source");
const documentList = document.querySelector("#document-list");
const saveStatus = document.querySelector("#save-status");
const saveButton = document.querySelector("#save-button");
const newDocumentButton = document.querySelector("#new-document-button");
const compileButton = document.querySelector("#compile-button");
const sourceCount = document.querySelector("#source-count");
const alertBox = document.querySelector("#editor-alert");
const previewFrame = document.querySelector("#pdf-preview");
const previewEmpty = document.querySelector("#preview-empty");
const downloadLink = document.querySelector("#download-link");

let documents = [];
let activeDocumentId = null;
let editRevision = 0;
let savedRevision = 0;
let savePromise = null;
let saveTimer = null;
let previewObjectUrl = null;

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

function handleEditorKeydown(event) {
  if (event.key === "Tab") {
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

function renderDocuments() {
  documentList.replaceChildren();
  if (documents.length === 0) {
    const emptyMessage = document.createElement("p");
    emptyMessage.className = "small text-muted mb-0";
    emptyMessage.textContent = "No documents yet. Create one to get started.";
    documentList.append(emptyMessage);
    return;
  }

  for (const savedDocument of documents) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `list-group-item list-group-item-action document-item${savedDocument.id === activeDocumentId ? " active" : ""}`;
    button.textContent = savedDocument.title;
    button.addEventListener("click", () => openDocument(savedDocument.id));
    documentList.append(button);
  }
}

function updateDocumentInList(document) {
  const index = documents.findIndex((item) => item.id === document.id);
  if (index === -1) documents.unshift(document);
  else documents[index] = document;
  renderDocuments();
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

async function loadDocuments() {
  try {
    documents = await apiRequest("/documents/");
    renderDocuments();
    if (documents.length) {
      await openDocument(documents[0].id);
    } else {
      saveStatus.textContent = "Create a document";
    }
  } catch (error) {
    showError(`Could not load documents: ${error.message}`);
    saveStatus.textContent = "Connection error";
  }
}

async function saveDocument() {
  if (savePromise) return savePromise;
  savePromise = (async () => {
    while (savedRevision < editRevision) {
      const revision = editRevision;
      const payload = {
        title: titleInput.value,
        source: sourceInput.value,
      };
      saveStatus.textContent = "Saving…";
      const result = await apiRequest(
        activeDocumentId ? `/documents/${activeDocumentId}/` : "/documents/",
        {
          method: activeDocumentId ? "PATCH" : "POST",
          body: JSON.stringify(payload),
        },
      );
      activeDocumentId = result.id;
      savedRevision = revision;
      updateDocumentInList(result);
    }
    saveStatus.textContent = "All changes saved";
    clearError();
  })();

  try {
    await savePromise;
  } catch (error) {
    showError(`Could not save document: ${error.message}`);
    saveStatus.textContent = "Save failed";
    throw error;
  } finally {
    savePromise = null;
  }
}

function scheduleSave() {
  editRevision += 1;
  saveStatus.textContent = "Unsaved changes";
  updateSourceCount();
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    saveDocument().catch((error) => {
      console.error("Document autosave failed:", error);
    });
  }, 800);
}

async function openDocument(documentId) {
  if (documentId === activeDocumentId) return;
  try {
    window.clearTimeout(saveTimer);
    if (activeDocumentId || editRevision > savedRevision) {
      await saveDocument();
    }
    const document = await apiRequest(`/documents/${documentId}/`);
    activeDocumentId = document.id;
    titleInput.value = document.title;
    sourceInput.value = document.source;
    editRevision = 0;
    savedRevision = 0;
    saveStatus.textContent = "All changes saved";
    updateSourceCount();
    resetPreview();
    renderDocuments();
    clearError();
  } catch (error) {
    if (saveStatus.textContent !== "Save failed") {
      showError(`Could not open document: ${error.message}`);
    }
  }
}

async function createDocument() {
  try {
    window.clearTimeout(saveTimer);
    if (activeDocumentId || editRevision > savedRevision) {
      await saveDocument();
    }
    activeDocumentId = null;
    titleInput.value = "Untitled document";
    sourceInput.value = STARTER_SOURCE;
    editRevision += 1;
    savedRevision = editRevision - 1;
    updateSourceCount();
    resetPreview();
    await saveDocument();
    sourceInput.focus();
    clearError();
  } catch (error) {
    showError(`Could not create document: ${error.message}`);
  }
}

async function compileDocument() {
  compileButton.disabled = true;
  clearError();
  try {
    window.clearTimeout(saveTimer);
    if (!activeDocumentId && editRevision === savedRevision) {
      editRevision += 1;
    }
    await saveDocument();
    saveStatus.textContent = "Compiling PDF…";
    const version = await apiRequest(`/documents/${activeDocumentId}/compile/`, {
      method: "POST",
    });
    const downloadUrl = version.download_url;
    const pdfResponse = await fetch(downloadUrl);
    if (!pdfResponse.ok) {
      throw new Error(`Could not load the compiled PDF (${pdfResponse.status}).`);
    }
    const pdfBlob = await pdfResponse.blob();
    if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
    previewObjectUrl = URL.createObjectURL(pdfBlob);
    previewFrame.src = previewObjectUrl;
    previewFrame.classList.remove("d-none");
    previewEmpty.classList.add("d-none");
    downloadLink.href = downloadUrl;
    downloadLink.classList.remove("disabled");
    downloadLink.removeAttribute("aria-disabled");
    saveStatus.textContent = `Compiled version ${version.number}`;
  } catch (error) {
    showError(`Could not compile document: ${error.message}`);
    saveStatus.textContent = "Compilation failed";
  } finally {
    compileButton.disabled = false;
  }
}

saveButton.addEventListener("click", async () => {
  window.clearTimeout(saveTimer);
  if (!activeDocumentId && editRevision === savedRevision) {
    editRevision += 1;
  }
  try {
    await saveDocument();
  } catch (error) {
    showError(`Could not save document: ${error.message}`);
  }
});
newDocumentButton.addEventListener("click", createDocument);
compileButton.addEventListener("click", compileDocument);
titleInput.addEventListener("input", scheduleSave);
sourceInput.addEventListener("input", scheduleSave);
sourceInput.addEventListener("keydown", handleEditorKeydown);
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
loadDocuments();
updateSourceCount();
