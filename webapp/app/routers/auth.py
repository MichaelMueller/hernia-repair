from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, select

from ..db import get_session
from ..models import User
from ..security import (
    check_csrf,
    get_csrf_token,
    get_current_user,
    hash_password,
    login_user,
    logout_user,
    verify_password,
)
from ..templates_env import templates

router = APIRouter()


@router.get('/register')
def register_form(request: Request, session: Session = Depends(get_session)):
    if get_current_user(request, session):
        return RedirectResponse('/cases', status_code=303)
    return templates.TemplateResponse(
        request, 'register.html', {'csrf_token': get_csrf_token(request), 'error': None}
    )


@router.post('/register')
def register_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(...),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)

    existing = session.exec(select(User).where(User.email == email)).first()
    if existing:
        return templates.TemplateResponse(
            request,
            'register.html',
            {'csrf_token': get_csrf_token(request), 'error': 'An account with that email already exists.'},
            status_code=400,
        )

    is_first_user = session.exec(select(User)).first() is None
    user = User(email=email, hashed_password=hash_password(password), is_admin=is_first_user)
    session.add(user)
    session.commit()
    session.refresh(user)

    login_user(request, user)
    return RedirectResponse('/cases', status_code=303)


@router.get('/login')
def login_form(request: Request, session: Session = Depends(get_session)):
    if get_current_user(request, session):
        return RedirectResponse('/cases', status_code=303)
    return templates.TemplateResponse(
        request, 'login.html', {'csrf_token': get_csrf_token(request), 'error': None}
    )


@router.post('/login')
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(...),
    session: Session = Depends(get_session),
):
    check_csrf(request, csrf_token)

    user = session.exec(select(User).where(User.email == email)).first()
    if not user or not user.is_active or not verify_password(password, user.hashed_password):
        return templates.TemplateResponse(
            request,
            'login.html',
            {'csrf_token': get_csrf_token(request), 'error': 'Invalid email or password.'},
            status_code=400,
        )

    login_user(request, user)
    return RedirectResponse('/cases', status_code=303)


@router.post('/logout')
def logout(request: Request):
    logout_user(request)
    return RedirectResponse('/login', status_code=303)
