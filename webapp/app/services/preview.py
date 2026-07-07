import io
import os

import numpy as np
import pydicom
from PIL import Image

from ..models import Series


def _slice_files(series: Series) -> list:
    # Filenames are zero-padded instance numbers, so lexicographic sort is slice order.
    return sorted(os.listdir(series.storage_dir))


def slice_count(series: Series) -> int:
    return len(_slice_files(series))


def render_slice_png(series: Series, index: int) -> bytes:
    files = _slice_files(series)
    if not files:
        raise FileNotFoundError('Series has no slices')
    index = max(0, min(index, len(files) - 1))
    path = os.path.join(series.storage_dir, files[index])

    ds = pydicom.dcmread(path)
    array = ds.pixel_array.astype(np.float32)

    slope = float(getattr(ds, 'RescaleSlope', 1))
    intercept = float(getattr(ds, 'RescaleIntercept', 0))
    array = array * slope + intercept

    center = getattr(ds, 'WindowCenter', None)
    width = getattr(ds, 'WindowWidth', None)
    if center is not None and width is not None:
        if hasattr(center, '__iter__'):
            center = float(center[0])
        if hasattr(width, '__iter__'):
            width = float(width[0])
        center, width = float(center), float(width)
        low, high = center - width / 2, center + width / 2
    else:
        low, high = float(array.min()), float(array.max())

    if high <= low:
        high = low + 1
    array = np.clip((array - low) / (high - low), 0, 1) * 255
    image = Image.fromarray(array.astype(np.uint8), mode='L')

    buf = io.BytesIO()
    image.save(buf, format='PNG')
    return buf.getvalue()
