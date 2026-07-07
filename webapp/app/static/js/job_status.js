(function () {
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
      const statusCell = row.querySelector('.job-status');
      if (data.status !== statusCell.textContent.trim()) {
        window.location.reload();
        return;
      }
    } catch (e) {
      // transient network error; try again on the next tick
    }
  }

  setInterval(() => activeRows.forEach(poll), 3000);
})();
