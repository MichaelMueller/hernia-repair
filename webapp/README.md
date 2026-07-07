# HEDI Web

A browser-based front end for HEDI: user accounts, DICOM upload with
browser-side anonymization, series preview and Rest/Valsalva selection, and
asynchronous analysis via a separate worker process. Admins manage users and
pipeline defaults.

## Setup

The webapp's dependencies (`fastapi`, `uvicorn`, `sqlmodel`, `bcrypt`,
`python-multipart`, `jinja2`, `itsdangerous`) are declared in the repo's
`environment.yml` pip section, so a fresh `conda env create -f
environment.yml` provisions everything needed by both the web app and
`worker.py` (which needs `hernia_analysis`/biomedisa/tensorflow, so both
processes must share the `biomedisa` conda env). Passwords are hashed with
the `bcrypt` package directly, not `passlib` (whose bundled bcrypt self-test
is broken on `bcrypt>=4.1`, which pip installs by default).

If you already have a `biomedisa` env and don't want to recreate it, either
sync it to the updated `environment.yml`:

```bash
conda env update -n biomedisa -f environment.yml --prune
```

or just install the webapp's deps directly:

```bash
conda activate biomedisa
pip install -r webapp/requirements.txt
```

## Running

Two processes, started separately, both from the `webapp/` directory:

```bash
# Terminal 1: the web app (defaults to port 4080; override with HEDI_WEB_PORT)
python -m app.main
# equivalently: uvicorn app.main:app --host 0.0.0.0 --port 4080

# Terminal 2: the worker (single instance only — one GPU, one job at a time)
python worker.py
```

The first account registered at `/register` is automatically an admin.

Set `HEDI_WEB_SECRET_KEY` to a fixed random value in production so sessions
survive an app restart; otherwise a new key (and therefore logged-out
sessions) is generated every time the app starts.

## Notes / limitations

- Browser-side DICOM anonymization (`app/static/js/dicom_anonymize.js`) is a
  best-effort scrub of common PHI tags (PS3.15 Basic Confidentiality Profile
  subset) plus all private tags, with sequence recursion for Explicit VR
  files. It is not a certified de-identification tool. Only uncompressed
  Explicit/Implicit VR Little Endian transfer syntaxes are supported;
  anything else (compressed pixel data, big endian) is rejected with an
  error asking for a different export.
- SQLite is used with WAL mode; run `uvicorn` with a single worker process
  (no `--workers>1`) and only run one `worker.py` instance at a time.
- Runtime data (`app.db`, uploaded DICOMs, job logs) lives under
  `webapp/storage/`, which is gitignored.
