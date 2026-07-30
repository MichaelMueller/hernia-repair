(function () {
  function formatRuntime(seconds) {
    const total = Math.round(seconds || 0);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${String(s).padStart(2, '0')}`;
  }

  // --- inline result image grid for completed jobs ---
  document.querySelectorAll('.job-results').forEach(async (container) => {
    const { caseId, jobId } = container.dataset;
    try {
      const response = await fetch(`/cases/${caseId}/jobs/${jobId}/files`);
      if (!response.ok) return;
      const { files } = await response.json();
      for (const file of files.filter((f) => f.is_image)) {
        const img = document.createElement('img');
        img.src = `/cases/${caseId}/jobs/${jobId}/file/${encodeURIComponent(file.name)}`;
        img.alt = file.name;
        img.className = 'result-thumb';
        container.appendChild(img);
      }
    } catch (e) {
      // non-critical: the download-all link below still works
    }
  });

  const activeRows = Array.from(document.querySelectorAll('#jobs-table tr[data-job-id]')).filter((row) => {
    const status = row.querySelector('.job-status').textContent.trim();
    return status === 'pending' || status === 'running';
  });
  if (activeRows.length === 0) return;

  async function poll(row) {
    const jobId = row.dataset.jobId;
    const caseId = row.dataset.caseId;
    try {
      const response = await fetch(`/cases/${caseId}/jobs/${jobId}/status`);
      if (!response.ok) return;
      const data = await response.json();

      const currentStatus = row.querySelector('.job-status').textContent.trim();
      if (data.status !== currentStatus) {
        // Job finished (done/failed) -- reload to swap in the result view
        // rather than trying to reconstruct it in JS.
        window.location.reload();
        return;
      }

      const progressBar = row.querySelector('.job-progress');
      const messageEl = row.querySelector('.job-status-message');
      const runtimeEl = row.querySelector('.job-runtime');
      const configLink = row.querySelector('.job-config-link');
      if (progressBar) progressBar.value = (data.progress || 0) / 100;
      if (messageEl) messageEl.textContent = data.status_message || '';
      if (runtimeEl) runtimeEl.textContent = formatRuntime(data.runtime_seconds);
      if (configLink && data.config_ready) configLink.hidden = false;
    } catch (e) {
      // transient network error; try again on the next tick
    }
  }

  setInterval(() => activeRows.forEach(poll), 3000);
})();
