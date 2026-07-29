(function () {
  const script = document.currentScript;
  const caseId = script.dataset.caseId;

  function sliceUrl(seriesId, index) {
    return `/cases/${caseId}/series/${seriesId}/slice/${index}.png`;
  }

  // --- rudimentary single-series slice preview ---
  const viewer = document.getElementById('preview-viewer');
  const previewImg = document.getElementById('preview-img');
  const previewSlider = document.getElementById('preview-slider');
  const previewIndexLabel = document.getElementById('preview-index');
  let activeSeriesId = null;

  function showSlice(seriesId, index) {
    previewImg.src = sliceUrl(seriesId, index);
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

  if (previewSlider) {
    previewSlider.addEventListener('input', () => {
      if (activeSeriesId !== null) showSlice(activeSeriesId, parseInt(previewSlider.value, 10));
    });
  }

  // --- compare mode: two series side by side, one synced slider ---
  const compareToggle = document.getElementById('compare-toggle-btn');
  const compareViewer = document.getElementById('compare-viewer');
  const compareSelectA = document.getElementById('compare-select-a');
  const compareSelectB = document.getElementById('compare-select-b');
  const compareImgA = document.getElementById('compare-img-a');
  const compareImgB = document.getElementById('compare-img-b');
  const compareSlider = document.getElementById('compare-slider');
  const compareIndexLabel = document.getElementById('compare-index');

  function selectedSlices(select) {
    const option = select.options[select.selectedIndex];
    return option ? parseInt(option.dataset.slices, 10) || 1 : 1;
  }

  function updateCompareSlider() {
    if (!compareSelectA.value || !compareSelectB.value) return;
    const maxSlices = Math.max(selectedSlices(compareSelectA), selectedSlices(compareSelectB));
    compareSlider.max = Math.max(0, maxSlices - 1);
    if (parseInt(compareSlider.value, 10) > compareSlider.max) compareSlider.value = compareSlider.max;
    updateCompareImages();
  }

  function updateCompareImages() {
    const index = parseInt(compareSlider.value, 10);
    if (compareSelectA.value) {
      const clampedA = Math.min(index, selectedSlices(compareSelectA) - 1);
      compareImgA.src = sliceUrl(compareSelectA.value, Math.max(0, clampedA));
    }
    if (compareSelectB.value) {
      const clampedB = Math.min(index, selectedSlices(compareSelectB) - 1);
      compareImgB.src = sliceUrl(compareSelectB.value, Math.max(0, clampedB));
    }
    compareIndexLabel.textContent = `slice ${index + 1}`;
  }

  if (compareToggle && compareViewer) {
    compareToggle.addEventListener('click', () => {
      compareViewer.hidden = !compareViewer.hidden;
      if (!compareViewer.hidden) updateCompareSlider();
    });
    compareSelectA.addEventListener('change', updateCompareSlider);
    compareSelectB.addEventListener('change', updateCompareSlider);
    compareSlider.addEventListener('input', updateCompareImages);
  }
})();
