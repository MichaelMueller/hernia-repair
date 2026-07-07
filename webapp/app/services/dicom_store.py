import io
import os

import pydicom
from sqlmodel import Session, select

from .. import config
from ..models import Case, Series


class AnonymizationError(ValueError):
    pass


# Defense-in-depth: even though the browser is expected to blank these before
# upload, refuse to store any file where they still carry a value.
_MUST_BE_BLANK_TAGS = ['PatientName', 'PatientID', 'PatientBirthDate']


def _series_dir(case_id: int, series_instance_uid: str) -> str:
    safe_uid = ''.join(c for c in series_instance_uid if c.isalnum() or c in '.-_')
    return os.path.join(config.CASES_DIR, str(case_id), 'series', safe_uid)


def store_slice(
    session: Session,
    case: Case,
    file_bytes: bytes,
    series_instance_uid: str,
    series_description: str,
    series_number: str,
    instance_number: int,
) -> Series:
    '''
    Validates and writes one anonymized DICOM slice to disk, creating or
    updating the owning Series row. Raises AnonymizationError if the file
    still contains identifying data that should have been blanked client-side.
    '''

    try:
        ds = pydicom.dcmread(io.BytesIO(file_bytes))
    except Exception as exc:
        raise AnonymizationError(f'Could not parse file as DICOM: {exc}')

    for tag in _MUST_BE_BLANK_TAGS:
        if tag in ds and str(getattr(ds, tag)).strip():
            raise AnonymizationError(
                f'Upload rejected: {tag} is not blank. The file was not '
                'properly anonymized before upload.'
            )

    dest_dir = _series_dir(case.id, series_instance_uid)
    os.makedirs(dest_dir, exist_ok=True)
    dest_path = os.path.join(dest_dir, f'{instance_number:06d}.dcm')
    with open(dest_path, 'wb') as f:
        f.write(file_bytes)

    series = session.exec(
        select(Series).where(
            Series.case_id == case.id,
            Series.series_instance_uid == series_instance_uid,
        )
    ).first()
    if series is None:
        series = Series(
            case_id=case.id,
            series_instance_uid=series_instance_uid,
            series_description=series_description,
            series_number=series_number,
            rows=int(getattr(ds, 'Rows', 0) or 0),
            cols=int(getattr(ds, 'Columns', 0) or 0),
            storage_dir=dest_dir,
        )
        session.add(series)

    series.num_slices = len(os.listdir(dest_dir))
    session.add(series)
    session.commit()
    session.refresh(series)
    return series
