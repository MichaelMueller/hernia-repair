from sqlmodel import Session, select

from ..models import Case, Job, JobParameters, Series


class JobCreationError(ValueError):
    pass


def create_job(session: Session, case: Case, threshold: int, parameters: dict) -> Job:
    '''
    parameters: dict with keys matching JobParameters' fields (scaling,
    batch_size, x_scale, y_scale, z_scale, stride_size, registration_iters,
    registration_inv_iter, save_level) -- the wizard's Parameters step,
    pre-filled from Setting but overridable per case.
    '''
    existing = session.exec(
        select(Job).where(Job.case_id == case.id, Job.status.in_(['pending', 'running']))
    ).first()
    if existing is not None:
        raise JobCreationError('This case already has a job pending or running.')

    rest_series = session.exec(
        select(Series).where(Series.case_id == case.id, Series.role == 'rest')
    ).first()
    valsalva_series = session.exec(
        select(Series).where(Series.case_id == case.id, Series.role == 'valsalva')
    ).first()
    if rest_series is None or valsalva_series is None:
        raise JobCreationError('Assign exactly one series as Rest and one as Valsalva first.')

    job = Job(
        case_id=case.id,
        rest_series_id=rest_series.id,
        valsalva_series_id=valsalva_series.id,
        threshold=threshold,
        status='pending',
    )
    session.add(job)
    session.commit()
    session.refresh(job)

    session.add(JobParameters(job_id=job.id, **parameters))
    session.commit()
    return job
