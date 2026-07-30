from datetime import datetime
from typing import Optional

from sqlmodel import SQLModel, Field


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    hashed_password: str
    is_admin: bool = False
    is_active: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Case(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key='user.id', index=True)
    label: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Series(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key='case.id', index=True)
    series_instance_uid: str
    series_description: str = ''
    series_number: str = ''
    num_slices: int = 0
    rows: int = 0
    cols: int = 0
    # 'none' | 'rest' | 'valsalva'
    role: str = 'none'
    storage_dir: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Job(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key='case.id', index=True)
    rest_series_id: int = Field(foreign_key='series.id')
    valsalva_series_id: int = Field(foreign_key='series.id')
    threshold: int = 15
    # 'pending' | 'running' | 'done' | 'failed'
    status: str = 'pending'
    # approximate, stage-weighted 0-100 (see hernia_helper.STAGE_PROGRESS)
    progress: int = 0
    status_message: Optional[str] = None
    # mirrors HEDI's status_file JSON (see hernia_helper.StatusReporter),
    # pushed in live via its on_update callback (worker.py)
    runtime_seconds: float = 0.0
    stage_durations: Optional[str] = None  # JSON-encoded {stage_key: seconds}
    config_path: Optional[str] = None  # YAML snapshot of this run's config
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    result_dir: Optional[str] = None
    error_message: Optional[str] = None
    log_path: Optional[str] = None


class JobParameters(SQLModel, table=True):
    '''
    Snapshot of the full pipeline parameter set for one Job, taken at
    creation time from the wizard's submitted values (themselves defaulted
    from Setting). Kept as its own 1:1 table rather than more columns on
    Job so later Setting changes never retroactively affect an already
    -queued job, and Job (polled every few seconds) stays lean.
    '''
    job_id: int = Field(primary_key=True, foreign_key='job.id')
    scaling: int = 3
    batch_size: Optional[int] = None
    x_scale: int = 256
    y_scale: int = 256
    z_scale: int = 256
    stride_size: int = 32
    registration_iters: str = '200,100,50,25'
    registration_inv_iter: int = 50
    save_level: int = 1


class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str
