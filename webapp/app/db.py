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


# Columns added after the job table already existed in deployed databases.
# SQLModel.metadata.create_all() only creates missing tables, not columns on
# existing ones, so new nullable/defaulted columns need a manual ALTER TABLE.
_JOB_COLUMN_MIGRATIONS = [
    ('progress', "ALTER TABLE job ADD COLUMN progress INTEGER NOT NULL DEFAULT 0"),
    ('status_message', "ALTER TABLE job ADD COLUMN status_message TEXT"),
]


def _migrate_job_table(connection):
    existing_columns = {row[1] for row in connection.exec_driver_sql('PRAGMA table_info(job)').fetchall()}
    if not existing_columns:
        return  # table doesn't exist yet; create_all() will create it with all columns
    for column_name, ddl in _JOB_COLUMN_MIGRATIONS:
        if column_name not in existing_columns:
            connection.exec_driver_sql(ddl)


def init_db():
    SQLModel.metadata.create_all(engine)
    with engine.begin() as connection:
        _migrate_job_table(connection)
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
