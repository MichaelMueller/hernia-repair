# HEDI Web

A browser-based front end for HEDI: user accounts, DICOM upload (single files
or whole folders, drag-and-drop) with browser-side anonymization and a
pre-upload preview/confirm step, series preview and Rest/Valsalva selection
with a side-by-side compare viewer, asynchronous analysis via a separate
worker process with a live progress bar, and downloadable/inline-viewable
results. Admins manage users and pipeline defaults. UI is Material 3, themed
from mbits' brand colors.

## Setup

The webapp's own dependencies (`fastapi`, `uvicorn`, `sqlmodel`, `bcrypt`,
`python-multipart`, `jinja2`, `itsdangerous`, plus `numpy`/`pydicom`/`Pillow`
for series preview generation) are declared in the repo's `environment.yml`
pip section (the first three of those also as top-level conda packages,
since HEDI's own CLI needs them too), so a fresh `conda env create -f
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
Alternatively, set `HEDI_WEB_ADMIN_EMAIL`/`HEDI_WEB_ADMIN_PASSWORD` (e.g. in
Docker's `.env`) to seed that account non-interactively on first startup --
it only ever acts on an empty user table, so it's harmless to leave set
afterwards.

Set `HEDI_WEB_SECRET_KEY` to a fixed random value in production so sessions
survive an app restart; otherwise a new key (and therefore logged-out
sessions) is generated every time the app starts.

## Running with Docker

`docker-compose.yml` (repo root) builds two images: `web` (plain FastAPI/
uvicorn, no GPU deps -- fast to build) and `worker` (conda + CUDA/cuDNN +
biomedisa + a headless ParaView, per `Dockerfile.worker` -- large, slow to
build). They share one named volume (`app.db`, uploaded series, job
outputs); the neural net weights (`data/neuralnet/img_hernie.h5`) are
bind-mounted from the host into the worker container rather than baked into
the image, since they're large/confidential like the rest of `data/`.

```bash
cp .env.example .env   # fill in HEDI_WEB_SECRET_KEY, see .env.example
docker compose up --build
```

Requires an NVIDIA GPU, its driver, and the
[NVIDIA Container Toolkit](https://github.com/NVIDIA/nvidia-container-toolkit)
on the Docker host for the `worker` service (`web` has no GPU requirement).

This setup was written and reviewed but not build-tested end to end (no
Linux/GPU machine was available while writing it) -- before relying on it,
expect to need to adjust: whether conda still solves the pinned
`tensorflow-gpu=2.6`/`cudatoolkit=11.3` combo for linux-64 (see
`environment.docker.yml`), and the ParaView download URL/filename in
`Dockerfile.worker` (get the current one from
[paraview.org/download](https://www.paraview.org/download/) — Version
5.10.1 for Python 3.9 — if the build-time download 404s).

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
- The Material 3 UI (`app/static/vendor/material-web.bundle.js`,
  `app/static/css/m3-theme.css`) is pre-built and checked in — see
  `webapp/tools/README.md` if you need to regenerate either (adding a
  component, changing the seed brand colors). No Node/npm is needed at
  runtime, only for that one-off regeneration step.
- Job progress is stage-level, not a true percentage: `worker.py` passes
  `hernia_analysis` a `hernia_helper.StatusReporter` (the same machine
  -readable status file HEDI's CLI writes for `--status_file`, see the
  `status_file` section of [`demo_config.yaml`](../demo_config.yaml)) with
  an `on_update` callback that mirrors each update into the `Job` row
  (`progress`, `status_message`, `runtime_seconds`, `stage_durations`) for
  the UI to poll, since no finer per-iteration hook exists in the underlying
  pipeline (see `hernia_helper.STAGE_PROGRESS`).
- Each job also gets its own `webapp/storage/cases/{case_id}/job_{job_id}/`
  directory: HEDI's results (instead of `config.py`'s global default),
  `status.json` (the live status file above), and a `config.yaml` snapshot
  of the exact parameters that job ran with, in the same format as
  [`demo_config.yaml`](../demo_config.yaml) — downloadable from the case
  detail page and directly rerunnable via `python HEDI_main.py --config`.
