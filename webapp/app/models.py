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
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    result_dir: Optional[str] = None
    error_message: Optional[str] = None
    log_path: Optional[str] = None


class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str
