(function () {
  const script = document.currentScript;
  const caseId = script.dataset.caseId;
  const csrfToken = script.dataset.csrfToken;

  const dropzone = document.getElementById('dropzone');
  const fileInput = document.getElementById('file-input');
  const logList = document.getElementById('upload-log');
  const progressEl = document.getElementById('upload-progress');

  function log(message, cls) {
    const li = document.createElement('li');
    li.textContent = message;
    if (cls) li.className = cls;
    logList.appendChild(li);
    logList.scrollTop = logList.scrollHeight;
  }

  async function uploadOne(file) {
    let anon;
    try {
      anon = await DicomAnonymize.anonymizeFile(file);
    } catch (e) {
      log(`${file.name}: ${e.message}`, 'error');
      return;
    }

    const form = new FormData();
    form.append('file', anon.blob, file.name);
    form.append('series_instance_uid', anon.seriesInstanceUID);
    form.append('series_description', anon.seriesDescription || '');
    form.append('series_number', anon.seriesNumber || '');
    form.append('instance_number', anon.instanceNumber);
    form.append('csrf_token', csrfToken);

    const response = await fetch(`/cases/${caseId}/series`, { method: 'POST', body: form });
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      log(`${file.name}: upload rejected (${detail.detail || response.status})`, 'error');
      return;
    }
    log(`${file.name}: anonymized and uploaded (slice ${anon.instanceNumber})`, 'ok');
  }

  async function handleFiles(fileList) {
    const files = Array.from(fileList);
    if (files.length === 0) return;
    progressEl.textContent = `Uploading ${files.length} file(s)...`;
    for (let i = 0; i < files.length; i++) {
      progressEl.textContent = `Uploading ${i + 1} / ${files.length}...`;
      await uploadOne(files[i]);
    }
    progressEl.textContent = 'Done.';
    window.location.reload();
  }

  fileInput.addEventListener('change', (e) => handleFiles(e.target.files));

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
  dropzone.addEventListener('drop', (e) => handleFiles(e.dataTransfer.files));

  // --- rudimentary slice preview ---
  const viewer = document.getElementById('preview-viewer');
  const previewImg = document.getElementById('preview-img');
  const previewSlider = document.getElementById('preview-slider');
  const previewIndexLabel = document.getElementById('preview-index');
  let activeSeriesId = null;

  function showSlice(seriesId, index) {
    previewImg.src = `/cases/${caseId}/series/${seriesId}/slice/${index}.png`;
    previewIndexLabel.textContent = `slice ${index + 1}`;
  }

  document.querySelectorAll('.preview-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeSeriesId = btn.dataset.series;
      const numSlices = parseInt(btn.dataset.slices, 10) || 1;
      previewSlider.max = Math.max(0, numSlices - 1);
      previewSlider.value = 0;
      viewer.hidden = false;
      showSlice(activeSeriesId, 0);
    });
  });

  previewSlider.addEventListener('input', () => {
    if (activeSeriesId !== null) showSlice(activeSeriesId, parseInt(previewSlider.value, 10));
  });
})();
