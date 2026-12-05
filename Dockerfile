# HEDI -- headless command-line image: runs HEDI_main.py on one Rest/Valsalva
# pair of DICOM series and exits (see docker-compose.yml and README.md).
#
# Needs an NVIDIA GPU + the NVIDIA Container Toolkit on the Docker host
# (`docker run --gpus all` / compose's `deploy.resources.reservations.devices`
# below); the CUDA/cuDNN *runtime libraries* themselves come from conda
# (environment.docker.yml), not from the base image or the host.
#
# KNOWN RISK SPOTS (untested here -- no GPU/Linux box available while
# writing this; verify on a real machine before relying on it):
#   - Whether conda-forge still solves tensorflow-gpu=2.6 + cudatoolkit=11.3
#     for linux-64 (this stack is old; versions may need bumping).
#   - PARAVIEW_URL below: Kitware's own download-redirect endpoint, but the
#     exact filename must match a real published Linux release. Get the
#     correct one from https://www.paraview.org/download/ if this 404s.
FROM condaforge/mambaforge:24.3.0-0

# Headless VTK/ParaView rendering (offscreen mesh screenshots, no display).
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates \
        libgl1 libglu1-mesa libxrender1 libxext6 libsm6 libxi6 \
    && rm -rf /var/lib/apt/lists/*

# Headless (osmesa) ParaView 5.10.1 for Python 3.9, matching config_base.py's
# Linux path_names['paraview'] = /opt/ParaView-5.10.1 -- used by
# paraview_screenshot.py/x_ray.py for the result screenshots.
ARG PARAVIEW_URL="https://www.paraview.org/paraview-downloads/download.php?submit=Download&version=v5.10&type=binary&os=Linux&downloadFile=ParaView-5.10.1-osmesa-MPI-Linux-Python3.9-x86_64.tar.gz"
RUN mkdir -p /opt/ParaView-5.10.1 \
    && curl -fL "$PARAVIEW_URL" -o /tmp/paraview.tar.gz \
    && tar -xzf /tmp/paraview.tar.gz --strip-components=1 -C /opt/ParaView-5.10.1 \
    && rm /tmp/paraview.tar.gz

WORKDIR /app
COPY environment.docker.yml ./environment.docker.yml

# `docker build` has no GPU access (unlike `docker run --gpus`), so without
# this conda can't see a real CUDA driver and refuses to solve in
# tensorflow-gpu/cudatoolkit at all ("__cuda, which is missing on the
# system"). This tells conda's solver to assume CUDA 11.3 is available, the
# same way you'd build a GPU image on a CPU-only CI runner.
ENV CONDA_OVERRIDE_CUDA=11.3

# tensorflow-base/cudatoolkit/cudnn are several hundred MB each: on a slow
# line the default timeouts and parallel fetches end in "HTTP 000 CONNECTION
# FAILED" after the solve already succeeded
ENV CONDA_REMOTE_READ_TIMEOUT_SECS=900 \
    CONDA_REMOTE_CONNECT_TIMEOUT_SECS=60 \
    CONDA_REMOTE_MAX_RETRIES=10 \
    CONDA_FETCH_THREADS=2

# Split across several `mamba install` layers (each solving against the
# already-fixed env from the previous one) rather than one big
# `mamba env create` -- see environment.docker.yml for why.
RUN mamba env create -f environment.docker.yml && conda clean -afy

# --freeze-installed: without it, mamba is free to silently upgrade already
# -installed packages (observed pulling tensorflow-gpu 2.6.2 -> 2.11.0 and
# numpy far past what dipy=1.5 supports) to satisfy the new packages instead
# of finding a solution that keeps the pinned deep-learning core in place.
# No conda `opencv` here: its builds need a newer libprotobuf/hdf5 than a
# frozen tensorflow-gpu=2.6.2 allows; hernia_helper.py only ever calls
# cv2.resize(), so the pip wheel below covers it without that C++ chain.
#
# Retried up to 5 times: on a slow line mamba's downloader was observed to
# time out ("Download error (28)"). Packages already downloaded stay in the
# package cache (only cleaned once the install succeeded), so each retry
# only fetches what is still missing. (`conda install` instead is no
# option: its solver was observed to hang for over an hour with
# --freeze-installed here.)
RUN for i in 1 2 3 4 5; do \
        mamba install -n biomedisa -y --freeze-installed \
            scipy 'scikit-image=0.19.*' scikit-learn pandas matplotlib pillow \
            h5py imagecodecs tifffile pydicom nibabel medpy numpy-stl \
            networkx numba pyyaml requests python-dateutil tqdm \
        && break; [ $i -lt 5 ] || exit 1; sleep 10; \
    done && conda clean -afy

RUN for i in 1 2 3 4 5; do \
        mamba install -n biomedisa -y --freeze-installed \
            'dipy=1.5.*' 'vtk=9.1.*' 'itk=5.2.*' simpleitk mpi4py \
        && break; [ $i -lt 5 ] || exit 1; sleep 10; \
    done && conda clean -afy

# numpy==1.19.5 (whatever conda actually resolved above) is pinned here too:
# unlike `mamba install --freeze-installed`, plain pip has no notion of
# "don't touch what's already there" and was observed silently upgrading it
# to 2.0.2 to satisfy biomedisa/opencv-python-headless -- which would then
# break dipy/tensorflow-gpu at runtime despite conda's own metadata still
# claiming 1.19.5 is installed. Pinning it turns that into a visible
# resolver error instead, if it ever recurs after a version bump above.
RUN conda run -n biomedisa python -c "import numpy; print(numpy.__version__)" > /tmp/numpy_version.txt \
    && conda run -n biomedisa pip install --no-cache-dir \
        "numpy==$(cat /tmp/numpy_version.txt)" \
        itk-core==5.2.0 itk-filtering==5.2.0 itk-numerics==5.2.0 itk-registration==5.2.0 \
        biomedisa==25.7.1 opencv-python-headless

# Repo root (HEDI_main.py, hernia_helper.py, create_mesh.py,
# paraview_screenshot.py, x_ray.py, config_base.py) -- data/, tmp/ and var/
# are excluded via .dockerignore (patient data, results, neural net weights).
COPY . .

# Everything a run reads or writes lives under /app/var (mount a volume
# there, see docker-compose.yml): input DICOMs, results, the neural net
# weights (downloaded on first run if missing) and the debug log.
ENV HEDI_RESULTS_DIR=/app/var/output \
    HEDI_NEURALNET_DIR=/app/var/neuralnet \
    HEDI_LOG_FILE=/app/var/log/Debug.log \
    MPLBACKEND=Agg
RUN mkdir -p /app/var/input /app/var/output /app/var/neuralnet /app/var/log

# without this, Python block-buffers stdout when it's not a TTY (always the
# case under `docker logs`/compose), so the progress log would only show up
# once the run exits
ENV PYTHONUNBUFFERED=1

# see docker-entrypoint.sh: marks the status file as failed if HEDI crashes
ENV HEDI_STATUS_PATH_FILE=/tmp/hedi_status_path
RUN sed -i 's/\r$//' /app/docker-entrypoint.sh && chmod +x /app/docker-entrypoint.sh
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["--help"]
