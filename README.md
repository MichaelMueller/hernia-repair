<img src="res/hedi_logo.svg" alt="hedi" width="223" height="236"></img>
-----------
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.17705516.svg)](https://doi.org/10.5281/zenodo.17705516)
- [About](#about)
- [Install Dependencies](#install-dependencies)
- [Setup HEDI](#setup-hedi)
- [How to use HEDI](#how-to-use-hedi)
- [Command Line Usage](#command-line-usage)
- [Authors](#authors)
- [Citation](#citation)
- [License](#license)

## About
HEDI is a tool for the evaluation and visualization of abdominal wall instabilities, hernia size, and hernia volume, using abdominal computed tomography (CT) in combination with the Valsalva manoeuvre. The method enables biomechanical assessment of incisional hernias and supports improved clinical decision-making and surgical planning. For detailed methodology and clinical application, see the original publication:

> Lösel, P. D. *et al.* Clinical application of HEDI for biomechanical evaluation and visualisation in incisional hernia repair. *Commun. Med.* **6**, 68 (2026). https://doi.org/10.1038/s43856-025-01311-w

## __Install Dependencies__

#### __Install Git__
Download and install [Git](https://github.com/git-for-windows/git/releases/download/v2.45.1.windows.1/Git-2.45.1-64-bit.exe).

#### __Clone the HEDI repository__
The repository should be in the directory: `%Userprofile%\git`. Open the CMD shell and enter:
```
mkdir git
cd git
git clone https://github.com/biomedisa/hernia-repair.git
```

#### __Install Anaconda3__
Download and install [Anaconda3](https://repo.anaconda.com/archive/).  
**Important Note!!!**: Anaconda must be installed within the `%Userprofile%` directory (typically `C:\Users\%USERNAME%`).

#### __Install Paraview (Version 5.10.1 for Python 3.9)__
Install [Paraview](https://www.paraview.org/download/). If the installation directory differs from `C:\Program Files\ParaView 5.10.1-Windows-Python3.9-msvc2017-AMD64` you must create a copy of the `hernia-repair\config_base.py` file:
```
copy %Userprofile%\git\hernia-repair\config_base.py %Userprofile%\git\hernia-repair\config.py
```
and adjust the `paraview` entry in `config.py`.

#### __Install NVIDIA Driver for GPU support__
Use Windows Search: `Check for updates` and `View optional updates`  
Windows automatically detects your GPU and installs the required drivers.  
Alternatively, install them manually, e.g. Download and install [NVIDIA](https://www.nvidia.com/Download/Find.aspx?lang=en-us).

## __Setup HEDI__

#### __Automatic Setup__
Within the cloned repository lies the batchfile `setup.bat`
Running this file will automaticly create an enviornment 
with all dependencies needed to run HEDI.
Alternatively, you can run the commands manually as described in the next section.

#### __Manual Setup__
Open Anaconda Prompt (e.g. Windows Search `Anaconda Prompt`)
or activate conda within the CMD shell via:
```
call "%Userprofile%\anaconda3\Scripts\activate.bat"
```
Create and activate the conda environment:
```
conda env create -f %Userprofile%\git\hernia-repair\environment.yml
```
The .yml file contains all infos about the required packages
needed to run HEDI.

You can check if the enviornment was created by:
```
conda activate biomedisa
```

#### __Configure the config file__
Configuration paths are stored in the `config_base.py` file. If you want to adjust any path in this file, you must first create a copy of the `hernia-repair\config_base.py` file:
```
copy %Userprofile%\git\hernia-repair\config_base.py %Userprofile%\git\hernia-repair\config.py
```
and adjust the `config.py` file.

## __How to use HEDI__
HEDI can be started either by running the `HEDI.bat` batch file or directly from the Anaconda command prompt:
```
conda activate biomedisa
python "%Userprofile%\git\hernia-repair\HEDI_main.py"
```
When running the application the user will be asked by a popup window to select the dataset containing the Dicom data of a patient:
![Alt Text](res/SelectDataset.png)

The data is then sorted and stored in the directory `%Userprofile%\Hernia_Analysis_Results\Patient_Name\Dicom_Data`  
Next the user will be asked by a popup window to select the directory within the above directory that contains the data at rest in axial direction:
![Alt Text](res/SelectRest.png)

Afterwards the corresponding data during valslva needs to be selected in the same way:
![Alt Text](res/SelectValsalva.png)

Lastly the user is asked to select a threshold value for the area of instability (default = 15mm):
![Alt Text](res/SelectThreshold.png)

Depending on your machine the application now runs for 4-20 min. All files are stored in the above mentioned directory `%Userprofile%\Hernia_Analysis_Results\Patient_Name`. After completion, the final result is presented as an image.

#### Remove Biomedisa Environment
Deactivate Biomedisa environment (if activated):
```
conda deactivate
```
Remove the Biomedisa environment:
```
conda remove --name biomedisa --all
```

## __Command Line Usage__
Download and extract the test case: https://biomedisa.info/media/test_patient.zip.  
Activate Biomedisa environment:
```
conda activate biomedisa
```
Run HEDI:
```
python "%Userprofile%\git\hernia-repair\HEDI_main.py" --rest=C:\Users\%USERNAME%\Downloads\test_patient\rest --valsalva=C:\Users\%USERNAME%\Downloads\test_patient\valsalva
```

Instead of individual flags, all options can be given via a YAML config file with `-c`/`--config` (any flag also passed on the command line takes priority over the config file; relative paths inside the config resolve against the config file's own directory). See [`demo_config.yaml`](demo_config.yaml) for the full list of options, including an alternative to `--rest`/`--valsalva`: point `base_dir` at one unsorted directory and pick the two series out of it by `rest_series`/`valsalva_series` (a `SeriesInstanceUID` for an exact match, or a `SeriesDescription` substring for a first-match lookup):
```
python HEDI_main.py --config demo_config.yaml
```

By default, results are stored under the directory configured in `config.py`/`config_base.py`; pass `-o`/`--output_dir` (or `output_dir:` in the config) to use a different location for a single run instead.

For a GUI wrapper: pass `-sf`/`--status_file PATH` (or `status_file:` in the config) to have HEDI write machine-readable JSON progress to that file at least every 3 seconds (stage key, translatable message, overall percent, done/error, plus per-stage and overall runtime) — see the `status_file` section of [`demo_config.yaml`](demo_config.yaml) for the exact schema.

## __Docker (headless)__
The `Dockerfile` builds a headless Linux image that runs `HEDI_main.py` once on one Rest/Valsalva pair and exits. It is meant as a back end that other tools (e.g. a separate web interface) can start per case and monitor through the `--status_file`. Requirements: an NVIDIA GPU and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/) on the Docker host.

Everything the container reads or writes lives under `/app/var`. `docker-compose.yml` mounts these host directories there (configurable via `HEDI_INPUT_DIR`, `HEDI_OUTPUT_DIR`, `HEDI_NEURALNET_DIR`, `HEDI_LOG_DIR` in `.env`):

| Host (default)    | Container             | Content                                                 |
|-------------------|-----------------------|---------------------------------------------------------|
| `./var/input`     | `/app/var/input` (ro) | DICOM data                                              |
| `./var/output`    | `/app/var/output`     | results (`{patient_name}/Evaluation_*`), status files   |
| `./var/neuralnet` | `/app/var/neuralnet`  | `img_hernie.h5`, downloaded on the first run if missing |
| `./var/log`       | `/app/var/log`        | `Debug.log`                                             |

Build the image and run a case. Arguments after the service name go straight to `HEDI_main.py`:
```
docker compose build
docker compose run --rm hedi \
    --base_dir /app/var/input/case_0001 \
    --rest_series "Abdomen nativ" --valsalva_series "Valsalva" \
    --patient_name case_0001 \
    --status_file /app/var/output/case_0001/status.json
```
`--rest`/`--valsalva` (two directories with one series each) or `--config` work as well. Relative paths in a config file resolve against the config file's directory, so with the input mounted read-only, set `output_dir`/`status_file` in the config to absolute `/app/var/output/...` paths.

Without a display, HEDI never opens a dialog: the series must be given up front, `--patient_name` (or the PatientName DICOM tag, else `Patient_<timestamp>`) names the result directory, and a Rest/Valsalva mismatch in spacing or slice count stops the run unless `--force` is passed. For the caller, a run reports back through:
- the exit code: `0` on success, `1` on failure, `2` for invalid arguments, anything else if the process crashed (e.g. `139` for a segfault in the GPU stack). The exit code is authoritative;
- the `--status_file` (written at least every 3 s): `stage`/`overall_percent` while running, `warnings` as they occur, and at the end `"done": true` with either `result_dir`/`result_files` (the `Evaluation_*` directory, as a container path under `/app/var/output`) or `error`/`error_type`;
- stdout/stderr, the human-readable log.

If HEDI crashes without reporting, the image's `docker-entrypoint.sh` still marks the status file as `"done": true` with `"error_type": "ProcessCrashed"` and the `exit_code`. Only if the whole container is killed (e.g. `docker kill`) does the file stay at `"done": false`: then `updated_at` stops advancing (it normally does every 3 s), and the caller should treat a file older than about 30 s as failed.

The status file is replaced atomically, but on a Windows host a read can still briefly fail while it is being replaced, so retry a failed read.

Inside the Docker Desktop/WSL2 VM on a 4 GB laptop GPU, TensorFlow only gets about 1.6 GB, which is not enough for the segmentation even with `--batch_size 1`. For a test run there, add `-e CUDA_VISIBLE_DEVICES=-1` to `docker compose run` to segment on the CPU instead (much slower).

## Authors
* **Philipp D. Lösel**
* **Jacob J. Relle**

## Citation
> Lösel, P. D. *et al.* Clinical application of HEDI for biomechanical evaluation and visualisation in incisional hernia repair. *Commun. Med.* **6**, 68 (2026). https://doi.org/10.1038/s43856-025-01311-w

## License
This project is covered under the **EUROPEAN UNION PUBLIC LICENCE v. 1.2 (EUPL)**.

