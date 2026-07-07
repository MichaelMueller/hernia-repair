from sqlalchemy import event
from sqlmodel import SQLModel, Session, create_engine, select

from . import config
from .models import Setting

engine = create_engine(f'sqlite:///{config.DB_PATH}', connect_args={'timeout': 30})


@event.listens_for(engine, 'connect')
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute('PRAGMA journal_mode=WAL')
    cursor.execute('PRAGMA busy_timeout=30000')
    cursor.close()


# Pipeline defaults an admin can tune; regular users only choose a per-case
# threshold, everything else comes from here.
DEFAULT_SETTINGS = {
    'threshold': '15',
    'scaling': '3',
    'batch_size': '',
    'x_scale': '256',
    'y_scale': '256',
    'z_scale': '256',
    'stride_size': '32',
    'registration_iters': '200,100,50,25',
    'registration_inv_iter': '50',
    'save_level': '1',
}


def init_db():
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for key, value in DEFAULT_SETTINGS.items():
            existing = session.get(Setting, key)
            if existing is None:
                session.add(Setting(key=key, value=value))
        session.commit()


def get_session():
    with Session(engine) as session:
        yield session


def get_settings_dict(session: Session) -> dict:
    settings = session.exec(select(Setting)).all()
    return {s.key: s.value for s in settings}
