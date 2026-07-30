#!/usr/bin/env python
'''
Standalone job worker for the HEDI web app.

Run this as a separate long-lived process from the FastAPI app (both in the
same conda env, since this process needs biomedisa/tensorflow/dipy). Only one
instance of this worker is supported at a time: the workstation has a single
GPU, so jobs are intentionally processed one at a time.

    python worker.py
'''
import json
import logging
import os
import sys
import time
import traceback
from datetime import datetime

import yaml

WEBAPP_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(WEBAPP_DIR)
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, WEBAPP_DIR)

from sqlmodel import Session, select  # noqa: E402

from app.db import engine, init_db  # noqa: E402
from app.models import Job, JobParameters, Series  # noqa: E402

import HEDI_main  # noqa: E402
import hernia_helper  # noqa: E402

POLL_INTERVAL_SECONDS = 3


def sync_job_from_status(job_id: int, payload: dict):
    '''hernia_helper.StatusReporter's on_update callback: mirrors its JSON
    payload (see hernia_helper.StatusReporter) into the Job row so the web
    UI can poll the database instead of the status file directly.'''
    with Session(engine) as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        job.progress = payload.get('overall_percent', job.progress)
        job.status_message = payload.get('message', job.status_message)
        job.runtime_seconds = payload.get('runtime_seconds', job.runtime_seconds)
        job.stage_durations = json.dumps(payload.get('stage_durations', {}))
        session.add(job)
        session.commit()


def write_job_config(config_path: str, rest_dir: str, valsalva_dir: str, threshold: int,
        params: JobParameters, output_dir: str, status_file: str):
    '''Snapshot this run's full HEDI configuration as a YAML file in the same
    format as demo_config.yaml -- lets an admin inspect/reproduce exactly
    what a job ran with (e.g. `python HEDI_main.py --config job_N/config.yaml`
    reruns it standalone, series dirs and all; only `patient_name`, which the
    web app pins to `WebCase_{case_id}` instead of reading it from DICOM, and
    `force`/`open_result`, which the web app always sets non-interactively,
    aren't representable in the file format and would fall back to defaults).'''
    config = {
        'rest': rest_dir,
        'valsalva': valsalva_dir,
        'threshold': threshold,
        'force': True,
        'save_level': params.save_level,
        'scaling': params.scaling,
        'batch_size': params.batch_size,
        'x_scale': params.x_scale,
        'y_scale': params.y_scale,
        'z_scale': params.z_scale,
        'stride_size': params.stride_size,
        'registration_iters': [int(x) for x in params.registration_iters.split(',')],
        'registration_inv_iter': params.registration_inv_iter,
        'output_dir': output_dir,
        'status_file': status_file,
    }
    with open(config_path, 'w', encoding='utf-8') as f:
        f.write('# Snapshot of the HEDI configuration used for this job -- see\n')
        f.write('# demo_config.yaml (repo root) for a fully documented template.\n')
        yaml.safe_dump(config, f, sort_keys=False)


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
    logger.info(f'Starting job {job.id} for case {job.case_id}')

    job_dir = os.path.join(WEBAPP_DIR, 'storage', 'cases', str(job.case_id), f'job_{job.id}')
    os.makedirs(job_dir, exist_ok=True)
    status_file_path = os.path.join(job_dir, 'status.json')
    config_path = os.path.join(job_dir, 'config.yaml')

    write_job_config(
        config_path, rest_series.storage_dir, valsalva_series.storage_dir, job.threshold,
        params, job_dir, status_file_path,
    )
    with Session(engine) as session:
        job = session.get(Job, job_id)
        job.config_path = config_path
        session.add(job)
        session.commit()

    reporter = hernia_helper.StatusReporter(
        status_file_path, on_update=lambda payload: sync_job_from_status(job_id, payload),
    )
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
            output_dir=job_dir,
            status_reporter=reporter,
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
