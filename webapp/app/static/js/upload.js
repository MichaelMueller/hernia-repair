(function () {
  const script = document.currentScript;
  const caseId = script.dataset.caseId;
  const csrfToken = script.dataset.csrfToken;

  const dropzone = document.getElementById('dropzone');
  const fileInput = document.getElementById('file-input');
  const folderInput = document.getElementById('folder-input');

  const summaryEl = document.getElementById('upload-summary');
  const summarySeriesEl = document.getElementById('upload-summary-series');
  const summaryErrorsEl = document.getElementById('upload-summary-errors');
  const confirmBtn = document.getElementById('upload-confirm-btn');
  const cancelBtn = document.getElementById('upload-cancel-btn');

  const progressEl = document.getElementById('upload-progress');
  const progressBar = document.getElementById('upload-progress-bar');
  const progressText = document.getElementById('upload-progress-text');
  const uploadErrorsEl = document.getElementById('upload-errors');

  // Pending state between "files selected" and "confirmed" -- see the
  // analyze-then-confirm-then-finalize flow below.
  let pendingAnalyses = [];

  // md-list-item's headline/supporting-text are *slots*, not attributes --
  // they need slotted child elements, not setAttribute('headline', ...).
  function makeListItem(headline, supportingText, isError) {
    const item = document.createElement('md-list-item');
    const headlineEl = document.createElement('div');
    headlineEl.slot = 'headline';
    headlineEl.textContent = headline;
    item.appendChild(headlineEl);
    if (supportingText) {
      const supportingEl = document.createElement('div');
      supportingEl.slot = 'supporting-text';
      supportingEl.textContent = supportingText;
      item.appendChild(supportingEl);
    }
    if (isError) item.classList.add('error-item');
    return item;
  }

  // --- Phase 1: analyze every selected file client-side, show a summary,
  // and wait for explicit confirmation before anonymizing (finalize) and
  // uploading anything. This lets the user catch an accidental wrong-folder
  // selection before any network traffic happens.
  async function handleFiles(fileList) {
    const files = Array.from(fileList).filter((f) => !f.name.startsWith('.'));
    if (files.length === 0) return;

    pendingAnalyses = [];
    const rejected = [];

    progressEl.hidden = false;
    progressBar.indeterminate = true;
    progressText.textContent = `Checking ${files.length} file(s)...`;

    for (const file of files) {
      try {
        const analysis = await DicomAnonymize.analyzeFile(file);
        pendingAnalyses.push(analysis);
      } catch (e) {
        rejected.push({ name: file.name, reason: e.message });
      }
    }

    progressEl.hidden = true;
    progressBar.indeterminate = false;
    renderSummary(rejected);
  }

  function renderSummary(rejected) {
    const bySeries = new Map();
    for (const analysis of pendingAnalyses) {
      const key = analysis.seriesInstanceUID;
      if (!bySeries.has(key)) {
        bySeries.set(key, { description: analysis.seriesDescription || '(no description)', count: 0 });
      }
      bySeries.get(key).count += 1;
    }

    summarySeriesEl.innerHTML = '';
    if (bySeries.size === 0) {
      summarySeriesEl.appendChild(makeListItem('No valid DICOM files found'));
    }
    for (const { description, count } of bySeries.values()) {
      summarySeriesEl.appendChild(makeListItem(description, `${count} slice(s)`));
    }

    summaryErrorsEl.innerHTML = '';
    summaryErrorsEl.hidden = rejected.length === 0;
    for (const { name, reason } of rejected) {
      summaryErrorsEl.appendChild(makeListItem(name, reason, true));
    }

    confirmBtn.disabled = pendingAnalyses.length === 0;
    confirmBtn.textContent = `Confirm & Upload ${pendingAnalyses.length} file(s)`;
    summaryEl.hidden = false;
  }

  function resetUploadUI() {
    pendingAnalyses = [];
    summaryEl.hidden = true;
    fileInput.value = '';
    folderInput.value = '';
  }

  // --- Phase 2: user confirmed -- anonymize (finalize) + upload each file,
  // driving one aggregate progress bar rather than a line per file.
  async function confirmUpload() {
    const analyses = pendingAnalyses;
    summaryEl.hidden = true;
    progressEl.hidden = false;
    progressBar.indeterminate = false;
    progressBar.value = 0;
    uploadErrorsEl.innerHTML = '';

    let completed = 0;
    const uploadErrors = [];

    for (const analysis of analyses) {
      progressText.textContent = `Uploading ${completed + 1} / ${analyses.length}...`;
      try {
        const blob = DicomAnonymize.finalizeFile(analysis);
        const form = new FormData();
        form.append('file', blob, analysis.fileName);
        form.append('series_instance_uid', analysis.seriesInstanceUID);
        form.append('series_description', analysis.seriesDescription || '');
        form.append('series_number', analysis.seriesNumber || '');
        form.append('instance_number', analysis.instanceNumber);
        form.append('csrf_token', csrfToken);

        const response = await fetch(`/cases/${caseId}/series`, { method: 'POST', body: form });
        if (!response.ok) {
          const detail = await response.json().catch(() => ({}));
          uploadErrors.push(`${analysis.fileName}: ${detail.detail || response.status}`);
        }
      } catch (e) {
        uploadErrors.push(`${analysis.fileName}: ${e.message}`);
      }
      completed += 1;
      progressBar.value = completed / analyses.length;
    }

    progressText.textContent = `Done: ${completed - uploadErrors.length} / ${analyses.length} uploaded.`;
    for (const message of uploadErrors) {
      uploadErrorsEl.appendChild(makeListItem(message, null, true));
    }

    resetUploadUI();
    if (uploadErrors.length === 0) {
      window.location.reload();
    }
  }

  fileInput.addEventListener('change', (e) => handleFiles(e.target.files));
  folderInput.addEventListener('change', (e) => handleFiles(e.target.files));
  confirmBtn.addEventListener('click', confirmUpload);
  cancelBtn.addEventListener('click', resetUploadUI);

  // --- drag & drop, including whole folders ---
  function readEntryAsFile(entry) {
    return new Promise((resolve, reject) => entry.file(resolve, reject));
  }

  function readAllDirectoryEntries(reader) {
    return new Promise((resolve, reject) => {
      const all = [];
      function readBatch() {
        reader.readEntries((entries) => {
          if (entries.length === 0) {
            resolve(all);
            return;
          }
          all.push(...entries);
          readBatch();
        }, reject);
      }
      readBatch();
    });
  }

  async function traverseEntry(entry) {
    if (!entry) return [];
    if (entry.isFile) return [await readEntryAsFile(entry)];
    if (entry.isDirectory) {
      const entries = await readAllDirectoryEntries(entry.createReader());
      const nested = await Promise.all(entries.map(traverseEntry));
      return nested.flat();
    }
    return [];
  }

  async function filesFromDataTransfer(dataTransfer) {
    const items = Array.from(dataTransfer.items || []);
    if (items.length && items[0].webkitGetAsEntry) {
      const entries = items.map((item) => item.webkitGetAsEntry()).filter(Boolean);
      const nested = await Promise.all(entries.map(traverseEntry));
      return nested.flat();
    }
    return Array.from(dataTransfer.files || []);
  }

  ['dragenter', 'dragover'].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.add('dragover');
    })
  );
  ['dragleave', 'drop'].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.remove('dragover');
    })
  );
  dropzone.addEventListener('drop', async (e) => {
    const files = await filesFromDataTransfer(e.dataTransfer);
    handleFiles(files);
  });

  // --- help dialog: which DICOM tags get removed (single source of truth
  // is DicomAnonymize.PHI_TAG_INFO, so this can't drift from the code) ---
  const helpButton = document.getElementById('help-button');
  const helpDialog = document.getElementById('help-dialog');
  const helpTagList = document.getElementById('help-tag-list');
  if (helpButton && helpDialog && helpTagList) {
    helpButton.addEventListener('click', () => {
      if (helpTagList.childElementCount === 0) {
        for (const tag of DicomAnonymize.PHI_TAG_INFO) {
          const g = tag.group.toString(16).padStart(4, '0');
          const el = tag.element.toString(16).padStart(4, '0');
          helpTagList.appendChild(makeListItem(tag.name, `(${g},${el})`));
        }
      }
      helpDialog.show();
    });
  }
})();
