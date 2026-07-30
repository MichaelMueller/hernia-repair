import io
import json
import mimetypes
import os
import shutil
import zipfile
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, RedirectResponse
from sqlmodel import Session, select

from .. import config
from ..db import get_session, get_settings_dict
from ..models import Case, Job, Series, User
from ..security import check_csrf, get_csrf_token, require_user
from ..services import preview
from ..services.dicom_store import AnonymizationError, store_slice
from ..services.jobs import JobCreationError, create_job
from ..templates_env import templates

router = APIRouter()


def _get_owned_case(session: Session, case_id: int, user: User) -> Case:
    case = session.get(Case, case_id)
    if case is None or case.owner_id != user.id:
        raise HTTPException(status_code=404, detail='Case not found')
    return case


def _latest_job(session: Session, case_id: int):
    return session.exec(select(Job).where(Job.case_id == case_id).order_by(Job.created_at.desc())).first()


@router.get('/cases')
def list_cases(request: Request, user: User = Depends(require_user), session: Session = Depends(get_session)):
    cases = session.exec(select(Case).where(Case.owner_id == user.id).order_by(Case.created_at.desc())).all()
    rows = []
    for case in cases:
        job = _latest_job(session, case.id)
        series_count = len(session.exec(select(Series).where(Series.case_id == case.id)).all())
        rows.append({'case': case, 'job': job, 'series_count': series_count})
    return templates.TemplateResponse(
        request,
        'cases_list.html',
        {'rows': rows, 'current_user': user, 'csrf_token': get_csrf_token(request)},
    )


@router.get('/cases/new')
def new_case_form(request: Request, user: User = Depends(require_user)):
    return templates.TemplateResponse(
        request, 'case_new.html', {'csrf_token': get_csrf_token(request), 'current_user': user}
    )


@router.post('/cases')
def create_case(
    request: Request,
    label: str = Form(...),
    csrf_token: str = Form(...),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    case = Case(owner_id=user.id, label=label)
    session.add(case)
    session.commit()
    session.refresh(case)
    return RedirectResponse(f'/cases/{case.id}/wizard', status_code=303)


@router.post('/cases/{case_id}/delete')
def delete_case(
    request: Request,
    case_id: int,
    csrf_token: str = Form(...),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    case = _get_owned_case(session, case_id, user)
    if _latest_job(session, case.id) is not None:
        raise HTTPException(status_code=400, detail='Cannot delete a case that already has a job.')

    for series in session.exec(select(Series).where(Series.case_id == case.id)).all():
        session.delete(series)
    session.delete(case)
    session.commit()

    case_dir = os.path.join(config.CASES_DIR, str(case_id))
    if os.path.isdir(case_dir):
        shutil.rmtree(case_dir, ignore_errors=True)

    return RedirectResponse('/cases', status_code=303)


def _case_detail_context(request: Request, session: Session, case: Case, user: User, error: str = None) -> dict:
    series_list = session.exec(select(Series).where(Series.case_id == case.id)).all()
    jobs = session.exec(select(Job).where(Job.case_id == case.id).order_by(Job.created_at.desc())).all()
    return {
        'case': case,
        'series_list': series_list,
        'jobs': jobs,
        'settings': get_settings_dict(session),
        'csrf_token': get_csrf_token(request),
        'current_user': user,
        'error': error,
    }


@router.get('/cases/{case_id}')
def case_detail(
    request: Request,
    case_id: int,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    if _latest_job(session, case.id) is None:
        return RedirectResponse(f'/cases/{case_id}/wizard', status_code=303)
    return templates.TemplateResponse(
        request, 'case_detail.html', _case_detail_context(request, session, case, user)
    )


def _wizard_context(
    request: Request, session: Session, case: Case, user: User,
    step_override: Optional[int] = None, error: Optional[str] = None,
) -> dict:
    series_list = session.exec(select(Series).where(Series.case_id == case.id)).all()
    rest_series = next((s for s in series_list if s.role == 'rest'), None)
    valsalva_series = next((s for s in series_list if s.role == 'valsalva'), None)

    if rest_series and valsalva_series:
        natural_step = 3
    elif len(series_list) >= 2:
        natural_step = 2
    else:
        natural_step = 1

    current_step = natural_step
    if step_override:
        current_step = max(1, min(natural_step, step_override))

    return {
        'case': case,
        'series_list': series_list,
        'rest_series': rest_series,
        'valsalva_series': valsalva_series,
        'natural_step': natural_step,
        'current_step': current_step,
        'settings': get_settings_dict(session),
        'csrf_token': get_csrf_token(request),
        'current_user': user,
        'error': error,
    }


@router.get('/cases/{case_id}/wizard')
def case_wizard(
    request: Request,
    case_id: int,
    step: Optional[int] = Query(None),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    if _latest_job(session, case.id) is not None:
        return RedirectResponse(f'/cases/{case_id}', status_code=303)
    return templates.TemplateResponse(
        request, 'case_wizard.html', _wizard_context(request, session, case, user, step_override=step)
    )


@router.post('/cases/{case_id}/wizard/select-series')
def wizard_select_series(
    request: Request,
    case_id: int,
    rest_series_id: int = Form(...),
    valsalva_series_id: int = Form(...),
    csrf_token: str = Form(...),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    case = _get_owned_case(session, case_id, user)

    if rest_series_id == valsalva_series_id:
        return templates.TemplateResponse(
            request,
            'case_wizard.html',
            _wizard_context(
                request, session, case, user, step_override=2,
                error='Normal (Rest) and Valsalva must be two different series.',
            ),
            status_code=400,
        )

    rest_series = _get_owned_series(session, case, rest_series_id)
    valsalva_series = _get_owned_series(session, case, valsalva_series_id)

    for series in session.exec(
        select(Series).where(Series.case_id == case.id, Series.role.in_(['rest', 'valsalva']))
    ).all():
        series.role = 'none'
        session.add(series)
    rest_series.role = 'rest'
    valsalva_series.role = 'valsalva'
    session.add(rest_series)
    session.add(valsalva_series)
    session.commit()
    return RedirectResponse(f'/cases/{case_id}/wizard', status_code=303)


@router.post('/cases/{case_id}/series')
async def upload_series_slice(
    request: Request,
    case_id: int,
    file: UploadFile,
    series_instance_uid: str = Form(...),
    series_description: str = Form(''),
    series_number: str = Form(''),
    instance_number: int = Form(...),
    csrf_token: str = Form(...),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    case = _get_owned_case(session, case_id, user)

    file_bytes = await file.read()
    try:
        series = store_slice(
            session, case, file_bytes, series_instance_uid, series_description, series_number, instance_number
        )
    except AnonymizationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return JSONResponse({'series_id': series.id, 'num_slices': series.num_slices})


def _get_owned_series(session: Session, case: Case, series_id: int) -> Series:
    series = session.get(Series, series_id)
    if series is None or series.case_id != case.id:
        raise HTTPException(status_code=404, detail='Series not found')
    return series


@router.get('/cases/{case_id}/series/{series_id}/slice/{index}.png')
def series_slice_png(
    case_id: int,
    series_id: int,
    index: int,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    series = _get_owned_series(session, case, series_id)
    try:
        png_bytes = preview.render_slice_png(series, index)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='No slices in series')
    return Response(content=png_bytes, media_type='image/png')


@router.post('/cases/{case_id}/series/{series_id}/role')
def set_series_role(
    request: Request,
    case_id: int,
    series_id: int,
    role: str = Form(...),
    csrf_token: str = Form(...),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    if role not in ('none', 'rest', 'valsalva'):
        raise HTTPException(status_code=400, detail='Invalid role')

    case = _get_owned_case(session, case_id, user)
    series = _get_owned_series(session, case, series_id)

    if role in ('rest', 'valsalva'):
        previous_holder = session.exec(
            select(Series).where(Series.case_id == case.id, Series.role == role, Series.id != series.id)
        ).first()
        if previous_holder:
            previous_holder.role = 'none'
            session.add(previous_holder)

    series.role = role
    session.add(series)
    session.commit()
    return RedirectResponse(f'/cases/{case_id}', status_code=303)


@router.post('/cases/{case_id}/run')
def run_case(
    request: Request,
    case_id: int,
    threshold: int = Form(...),
    scaling: int = Form(...),
    batch_size: str = Form(''),
    x_scale: int = Form(...),
    y_scale: int = Form(...),
    z_scale: int = Form(...),
    stride_size: int = Form(...),
    registration_iter_1: int = Form(...),
    registration_iter_2: int = Form(...),
    registration_iter_3: int = Form(...),
    registration_iter_4: int = Form(...),
    registration_inv_iter: int = Form(...),
    save_level: int = Form(...),
    csrf_token: str = Form(...),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    case = _get_owned_case(session, case_id, user)
    parameters = {
        'scaling': scaling,
        'batch_size': int(batch_size) if batch_size.strip() else None,
        'x_scale': x_scale,
        'y_scale': y_scale,
        'z_scale': z_scale,
        'stride_size': stride_size,
        'registration_iters': f'{registration_iter_1},{registration_iter_2},{registration_iter_3},{registration_iter_4}',
        'registration_inv_iter': registration_inv_iter,
        'save_level': save_level,
    }
    try:
        create_job(session, case, threshold, parameters)
    except JobCreationError as exc:
        return templates.TemplateResponse(
            request,
            'case_wizard.html',
            _wizard_context(request, session, case, user, step_override=3, error=str(exc)),
            status_code=400,
        )
    return RedirectResponse('/cases', status_code=303)


@router.get('/cases/{case_id}/jobs/{job_id}/status')
def job_status(
    case_id: int,
    job_id: int,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    job = session.get(Job, job_id)
    if job is None or job.case_id != case.id:
        raise HTTPException(status_code=404, detail='Job not found')
    try:
        stage_durations = json.loads(job.stage_durations) if job.stage_durations else {}
    except ValueError:
        stage_durations = {}
    return JSONResponse(
        {
            'status': job.status,
            'progress': job.progress,
            'status_message': job.status_message,
            'error_message': job.error_message,
            'result_ready': job.status == 'done' and bool(job.result_dir),
            'runtime_seconds': job.runtime_seconds,
            'stage_durations': stage_durations,
            'config_ready': bool(job.config_path and os.path.isfile(job.config_path)),
        }
    )


@router.get('/cases/{case_id}/jobs/{job_id}/config')
def job_config(
    case_id: int,
    job_id: int,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    job = _get_owned_job(session, case, job_id)
    if not job.config_path or not os.path.isfile(job.config_path):
        raise HTTPException(status_code=404, detail='Config not available')
    return FileResponse(job.config_path, filename=f'hedi_job_{job.id}_config.yaml')


def _get_owned_job(session: Session, case: Case, job_id: int) -> Job:
    job = session.get(Job, job_id)
    if job is None or job.case_id != case.id:
        raise HTTPException(status_code=404, detail='Job not found')
    return job


def _require_result_dir(job: Job) -> str:
    if job.status != 'done' or not job.result_dir or not os.path.isdir(job.result_dir):
        raise HTTPException(status_code=404, detail='Result not available')
    return job.result_dir


@router.get('/cases/{case_id}/jobs/{job_id}/files')
def job_files(
    case_id: int,
    job_id: int,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    job = _get_owned_job(session, case, job_id)
    result_dir = _require_result_dir(job)

    files = []
    for name in sorted(os.listdir(result_dir)):
        path = os.path.join(result_dir, name)
        if os.path.isfile(path):
            content_type, _ = mimetypes.guess_type(name)
            files.append({
                'name': name,
                'size': os.path.getsize(path),
                'is_image': bool(content_type and content_type.startswith('image/')),
            })
    return JSONResponse({'files': files})


@router.get('/cases/{case_id}/jobs/{job_id}/file/{filename}')
def job_file(
    case_id: int,
    job_id: int,
    filename: str,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    job = _get_owned_job(session, case, job_id)
    result_dir = _require_result_dir(job)

    # basename-only match against an actual file in result_dir -- rejects
    # path separators/".." so this can't escape the result directory.
    if filename != os.path.basename(filename):
        raise HTTPException(status_code=400, detail='Invalid filename')
    path = os.path.join(result_dir, filename)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail='File not found')
    return FileResponse(path)


@router.get('/cases/{case_id}/jobs/{job_id}/download')
def job_download(
    case_id: int,
    job_id: int,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    job = _get_owned_job(session, case, job_id)
    result_dir = _require_result_dir(job)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(os.listdir(result_dir)):
            path = os.path.join(result_dir, name)
            if os.path.isfile(path):
                zf.write(path, arcname=name)
    buffer.seek(0)

    filename = f'case_{case_id}_job_{job_id}_results.zip'
    return Response(
        content=buffer.getvalue(),
        media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )
