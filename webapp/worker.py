#!/usr/bin/env python
'''
Standalone job worker for the HEDI web app.

Run this as a separate long-lived process from the FastAPI app (both in the
same conda env, since this process needs biomedisa/tensorflow/dipy). Only one
instance of this worker is supported at a time: the workstation has a single
GPU, so jobs are intentionally processed one at a time.

    python worker.py
'''
import logging
import os
import sys
import time
import traceback
from datetime import datetime

WEBAPP_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(WEBAPP_DIR)
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, WEBAPP_DIR)

from sqlmodel import Session, select  # noqa: E402

from app.db import engine, init_db  # noqa: E402
from app.models import Job, JobParameters, Series  # noqa: E402

import HEDI_main  # noqa: E402

POLL_INTERVAL_SECONDS = 3

# Verbatim substrings of the stage-banner lines hernia_analysis() logs (see
# HEDI_main.py), mapped to a static, duration-weighted 0-100 progress range.
# This is stage-level, not a true percentage: no finer per-iteration hook
# reaches the logger passed into hernia_analysis (dipy's own registration
# progress goes to a separate stdout logger, and biomedisa's deep_learning
# has no progress callback), so weights are a rough estimate of relative
# stage duration (segmentation and registration dominate runtime).
STAGE_PROGRESS = [
    (' Loading Data ', 0, 5, 'Loading data'),
    (' Segmenting Labels ', 5, 45, 'Segmenting labels'),
    (' Creating Masks ', 45, 55, 'Creating masks'),
    (' Calculating Registration ', 55, 80, 'Calculating registration'),
    (' Creating Meshes ', 80, 88, 'Creating meshes'),
    (' Creating Screenshots ', 88, 93, 'Creating screenshots'),
    (' Annotating images ', 93, 97, 'Annotating images'),
    (' Arranging Results ', 97, 100, 'Arranging results'),
]


class JobProgressHandler(logging.Handler):
    '''Updates Job.progress/status_message by matching STAGE_PROGRESS banners.'''

    def __init__(self, job_id: int):
        super().__init__()
        self.job_id = job_id
        self._stage = None

    def emit(self, record):
        message = record.getMessage()
        for banner, start, _end, label in STAGE_PROGRESS:
            if banner in message:
                self._stage = (start, _end, label)
                self._update(start, label)
                return
        if self._stage is not None:
            start, end, label = self._stage
            if ' Processing Rest ' in message:
                self._update(start, f'{label} — Rest')
            elif ' Processing Valsalva ' in message:
                self._update(start + (end - start) // 2, f'{label} — Valsalva')

    def _update(self, progress: int, status_message: str):
        with Session(engine) as session:
            job = session.get(Job, self.job_id)
            if job is None:
                return
            job.progress = progress
            job.status_message = status_message
            session.add(job)
            session.commit()


def reset_stale_jobs():
    '''A job left "running" means a previous worker process died mid-job.'''
    with Session(engine) as session:
        stale_jobs = session.exec(select(Job).where(Job.status == 'running')).all()
        for job in stale_jobs:
            job.status = 'failed'
            job.error_message = 'Worker process was restarted while this job was running.'
            job.finished_at = datetime.utcnow()
            session.add(job)
        if stale_jobs:
            session.commit()
            print(f'Reset {len(stale_jobs)} stale running job(s) to failed.')


def claim_next_job():
    with Session(engine) as session:
        job = session.exec(
            select(Job).where(Job.status == 'pending').order_by(Job.created_at)
        ).first()
        if job is None:
            return None
        job.status = 'running'
        job.started_at = datetime.utcnow()
        session.add(job)
        session.commit()
        session.refresh(job)
        return job.id


def build_job_logger(case_id: int, job_id: int) -> logging.Logger:
    case_dir = os.path.join(WEBAPP_DIR, 'storage', 'cases', str(case_id))
    os.makedirs(case_dir, exist_ok=True)
    log_path = os.path.join(case_dir, f'job_{job_id}.log')

    logger = logging.getLogger(f'hedi_web_job_{job_id}')
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.handlers.clear()

    formatter = logging.Formatter('%(message)s')
    file_handler = logging.FileHandler(log_path)
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.INFO)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    return logger, log_path


def run_job(job_id: int):
    with Session(engine) as session:
        job = session.get(Job, job_id)
        rest_series = session.get(Series, job.rest_series_id)
        valsalva_series = session.get(Series, job.valsalva_series_id)
        params = session.get(JobParameters, job_id)

    logger, log_path = build_job_logger(job.case_id, job.id)
    logger.addHandler(JobProgressHandler(job.id))
    logger.info(f'Starting job {job.id} for case {job.case_id}')

    registration_iters = [int(x) for x in params.registration_iters.split(',')]

    try:
        result_dir = HEDI_main.hernia_analysis(
            rest=rest_series.storage_dir,
            valsalva=valsalva_series.storage_dir,
            threshold=job.threshold,
            force=True,
            logger=logger,
            save_level=params.save_level,
            scaling=params.scaling,
            batch_size=params.batch_size,
            x_scale=params.x_scale,
            y_scale=params.y_scale,
            z_scale=params.z_scale,
            stride_size=params.stride_size,
            registration_iters=registration_iters,
            registration_inv_iter=params.registration_inv_iter,
            patient_name=f'WebCase_{job.case_id}',
            open_result=False,
        )
    except Exception:
        error_message = traceback.format_exc()
        logger.error(error_message)
        with Session(engine) as session:
            job = session.get(Job, job_id)
            job.status = 'failed'
            job.error_message = error_message
            job.log_path = log_path
            job.finished_at = datetime.utcnow()
            session.add(job)
            session.commit()
        return

    with Session(engine) as session:
        job = session.get(Job, job_id)
        job.status = 'done'
        job.progress = 100
        job.status_message = 'Done'
        job.result_dir = result_dir
        job.log_path = log_path
        job.finished_at = datetime.utcnow()
        session.add(job)
        session.commit()
    logger.info(f'Job {job.id} done: {result_dir}')


def main():
    init_db()
    reset_stale_jobs()
    print('HEDI worker started. Waiting for jobs...')
    while True:
        job_id = claim_next_job()
        if job_id is None:
            time.sleep(POLL_INTERVAL_SECONDS)
            continue
        run_job(job_id)


if __name__ == '__main__':
    main()
