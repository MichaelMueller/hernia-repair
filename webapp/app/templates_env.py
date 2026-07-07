import os

from fastapi.templating import Jinja2Templates

from . import config

templates = Jinja2Templates(directory=os.path.join(config.WEBAPP_DIR, 'app', 'templates'))
