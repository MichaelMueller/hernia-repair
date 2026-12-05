import os,sys
'''
main     :   Main directory for result storage
neuralnet:   Directory containing the neuralnetworks 
paraview :   Directory containing the Paraview files
multipath:   Txt file containing the File paths for multi automatic evaluation
log      :   Debug log file (optional, default: data/Debug.log)
'''

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

if sys.platform == "win32":
    # Windows
    path_names = {
        'userprofile': os.environ["userprofile"],
        'main': f'{os.environ["userprofile"]}\\Hernia_Analysis_Results',
        'neuralnet': BASE_DIR+'/data/neuralnet',
        'paraview' : 'C:\\Program Files\\ParaView 5.10.1-Windows-Python3.9-msvc2017-AMD64',
        'multipath': BASE_DIR+'/data/Paths/Paths.txt',
    }
else:
    # Linux
    path_names = {
        'userprofile': os.path.expanduser("~"),
        'main': BASE_DIR+'/data/Hernia_Analysis_Results',
        'neuralnet': BASE_DIR+'/data/neuralnet',
        'paraview' : '/opt/ParaView-5.10.1',
        'multipath': BASE_DIR+'/data/Paths/Paths.txt',
    }

# environment overrides, e.g. to point everything at /app/var in the Docker
# image (see Dockerfile)
for key, env_name in (('main', 'HEDI_RESULTS_DIR'), ('neuralnet', 'HEDI_NEURALNET_DIR'),
                      ('paraview', 'HEDI_PARAVIEW_DIR'), ('log', 'HEDI_LOG_FILE')):
    if os.environ.get(env_name):
        path_names[key] = os.environ[env_name]
