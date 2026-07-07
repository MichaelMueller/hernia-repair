from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, select

from ..db import DEFAULT_SETTINGS, get_session, get_settings_dict
from ..models import Case, Job, Setting, User
from ..security import check_csrf, get_csrf_token, hash_password, require_admin
from ..templates_env import templates

router = APIRouter()


@router.get('/admin/users')
def list_users(
    request: Request, admin: User = Depends(require_admin), session: Session = Depends(get_session)
):
    users = session.exec(select(User).order_by(User.created_at)).all()
    return templates.TemplateResponse(
        request,
        'admin_users.html',
        {'users': users, 'current_user': admin, 'csrf_token': get_csrf_token(request)},
    )


def _admin_count(session: Session) -> int:
    return len(session.exec(select(User).where(User.is_admin == True)).all())  # noqa: E712


@router.post('/admin/users/{user_id}/toggle-admin')
def toggle_admin(
    request: Request,
    user_id: int,
    csrf_token: str = Form(...),
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    target = session.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail='User not found')
    if target.is_admin and _admin_count(session) <= 1:
        raise HTTPException(status_code=400, detail='Cannot remove the last remaining admin')
    target.is_admin = not target.is_admin
    session.add(target)
    session.commit()
    return RedirectResponse('/admin/users', status_code=303)


@router.post('/admin/users/{user_id}/toggle-active')
def toggle_active(
    request: Request,
    user_id: int,
    csrf_token: str = Form(...),
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    target = session.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail='User not found')
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail='Cannot deactivate your own account')
    target.is_active = not target.is_active
    session.add(target)
    session.commit()
    return RedirectResponse('/admin/users', status_code=303)


@router.post('/admin/users/{user_id}/reset-password')
def reset_password(
    request: Request,
    user_id: int,
    new_password: str = Form(...),
    csrf_token: str = Form(...),
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)
    target = session.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail='User not found')
    target.hashed_password = hash_password(new_password)
    session.add(target)
    session.commit()
    return RedirectResponse('/admin/users', status_code=303)


@router.get('/admin/settings')
def settings_form(
    request: Request, admin: User = Depends(require_admin), session: Session = Depends(get_session)
):
    settings = get_settings_dict(session)
    return templates.TemplateResponse(
        request,
        'admin_settings.html',
        {'settings': settings, 'current_user': admin, 'csrf_token': get_csrf_token(request)},
    )


# Reads the submitted keys directly from the form since the set of pipeline
# settings is data-driven from DEFAULT_SETTINGS rather than fixed Form(...) args.
@router.post('/admin/settings/save')
async def settings_save(
    request: Request,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    form = await request.form()
    check_csrf(request, form.get('csrf_token', ''))
    for key in DEFAULT_SETTINGS:
        if key in form:
            setting = session.get(Setting, key)
            if setting is None:
                setting = Setting(key=key, value=form[key])
            else:
                setting.value = form[key]
            session.add(setting)
    session.commit()
    return RedirectResponse('/admin/settings', status_code=303)


@router.get('/admin/jobs')
def list_jobs(
    request: Request, admin: User = Depends(require_admin), session: Session = Depends(get_session)
):
    jobs = session.exec(select(Job).order_by(Job.created_at.desc())).all()
    rows = []
    for job in jobs:
        case = session.get(Case, job.case_id)
        owner = session.get(User, case.owner_id) if case else None
        rows.append({'job': job, 'case': case, 'owner': owner})
    return templates.TemplateResponse(
        request,
        'admin_jobs.html',
        {'rows': rows, 'current_user': admin, 'csrf_token': get_csrf_token(request)},
    )
