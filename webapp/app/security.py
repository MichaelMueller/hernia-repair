import secrets
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from sqlmodel import Session

from .db import get_session
from .models import User


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed_password.encode('utf-8'))


def login_user(request: Request, user: User) -> None:
    request.session.clear()
    request.session['user_id'] = user.id
    request.session['csrf_token'] = secrets.token_hex(16)


def logout_user(request: Request) -> None:
    request.session.clear()


def get_current_user(request: Request, session: Session = Depends(get_session)) -> Optional[User]:
    user_id = request.session.get('user_id')
    if user_id is None:
        return None
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


class NotAuthenticated(Exception):
    pass


def require_user(request: Request, session: Session = Depends(get_session)) -> User:
    user = get_current_user(request, session)
    if user is None:
        raise NotAuthenticated()
    return user


def require_admin(request: Request, session: Session = Depends(get_session)) -> User:
    user = require_user(request, session)
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Admin access required')
    return user


def get_csrf_token(request: Request) -> str:
    token = request.session.get('csrf_token')
    if not token:
        token = secrets.token_hex(16)
        request.session['csrf_token'] = token
    return token


def check_csrf(request: Request, submitted_token: str) -> None:
    expected = request.session.get('csrf_token')
    if not expected or not submitted_token or not secrets.compare_digest(expected, submitted_token):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Invalid or missing CSRF token')
