import os

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, RedirectResponse
from sqlmodel import Session, select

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


@router.get('/cases')
def list_cases(request: Request, user: User = Depends(require_user), session: Session = Depends(get_session)):
    cases = session.exec(select(Case).where(Case.owner_id == user.id).order_by(Case.created_at.desc())).all()
    return templates.TemplateResponse(
        request,
        'cases_list.html',
        {'cases': cases, 'current_user': user, 'csrf_token': get_csrf_token(request)},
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
    return RedirectResponse(f'/cases/{case.id}', status_code=303)


def _case_detail_context(request: Request, session: Session, case: Case, user: User, error: str = None) -> dict:
    series_list = session.exec(select(Series).where(Series.case_id == case.id)).all()
    jobs = session.exec(select(Job).where(Job.case_id == case.id).order_by(Job.created_at.desc())).all()
    settings = get_settings_dict(session)
    return {
        'case': case,
        'series_list': series_list,
        'jobs': jobs,
        'default_threshold': settings.get('threshold', '15'),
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
    return templates.TemplateResponse(
        request, 'case_detail.html', _case_detail_context(request, session, case, user)
    )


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
    csrf_token: str = Form(...),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    case = _get_owned_case(session, case_id, user)
    try:
        create_job(session, case, threshold)
    except JobCreationError as exc:
        return templates.TemplateResponse(
            request,
            'case_detail.html',
            _case_detail_context(request, session, case, user, error=str(exc)),
            status_code=400,
        )
    return RedirectResponse(f'/cases/{case_id}', status_code=303)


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
    return JSONResponse(
        {
            'status': job.status,
            'error_message': job.error_message,
            'result_ready': job.status == 'done' and bool(job.result_dir),
        }
    )


@router.get('/cases/{case_id}/jobs/{job_id}/result')
def job_result(
    case_id: int,
    job_id: int,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    case = _get_owned_case(session, case_id, user)
    job = session.get(Job, job_id)
    if job is None or job.case_id != case.id:
        raise HTTPException(status_code=404, detail='Job not found')
    if job.status != 'done' or not job.result_dir:
        raise HTTPException(status_code=404, detail='Result not available')

    result_png = os.path.join(job.result_dir, 'Combined_Results.png')
    if not os.path.exists(result_png):
        raise HTTPException(status_code=404, detail='Result image not found')
    return FileResponse(result_png, media_type='image/png')
