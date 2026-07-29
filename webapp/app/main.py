import os

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config
from .db import init_db
from .routers import admin, auth, cases
from .security import NotAuthenticated

app = FastAPI(title='HEDI Web')

app.add_middleware(
    SessionMiddleware,
    secret_key=config.SECRET_KEY,
    session_cookie='hedi_session',
    same_site='strict',
    https_only=False,
)

app.mount(
    '/static', StaticFiles(directory=os.path.join(config.WEBAPP_DIR, 'app', 'static')), name='static'
)


@app.exception_handler(NotAuthenticated)
def not_authenticated_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse('/login', status_code=303)


@app.on_event('startup')
def on_startup():
    init_db()


@app.get('/')
def index():
    return RedirectResponse('/cases', status_code=303)


app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(admin.router)

if __name__ == '__main__':
    import uvicorn

    uvicorn.run(app, host='127.0.0.1', port=int(os.environ.get('HEDI_WEB_PORT', 4080)))
