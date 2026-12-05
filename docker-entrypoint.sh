#!/bin/sh
# Runs HEDI_main.py with the given arguments. If the process dies without
# having finished its --status_file (e.g. a segfault in the GPU stack, or
# killed for running out of memory), marks that file as failed, so a caller
# polling it does not wait forever. HEDI_main.py records the status file's
# path in $HEDI_STATUS_PATH_FILE for this.

rm -f "$HEDI_STATUS_PATH_FILE"
conda run --no-capture-output -n biomedisa python /app/HEDI_main.py "$@"
rc=$?

if [ "$rc" -ne 0 ] && [ -s "$HEDI_STATUS_PATH_FILE" ]; then
    /opt/conda/bin/python - "$(cat "$HEDI_STATUS_PATH_FILE")" "$rc" <<'EOF'
import json, os, sys
from datetime import datetime
path, rc = sys.argv[1], int(sys.argv[2])
try:
    with open(path, encoding='utf-8') as f:
        status = json.load(f)
except (OSError, ValueError):
    status = {}
if not status.get('done'):
    status.update(
        done=True,
        error=f'HEDI process terminated unexpectedly (exit code {rc})',
        error_type='ProcessCrashed',
        exit_code=rc,
        updated_at=datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
    )
    with open(f'{path}.tmp', 'w', encoding='utf-8') as f:
        json.dump(status, f)
    os.replace(f'{path}.tmp', path)
EOF
fi

exit "$rc"
