import subprocess
import os

# Cesta k 64-bitovému interpretu uvnitř FreeCADu
FREECAD_PYTHON = r'C:\Program Files\FreeCAD 1.1\bin\python.exe'

def generate_model(part_type, args, drawing=True):
    """
    Tuto funkci volá přímo LabVIEW přes Python Node.
    'args' je seznam textů z tvého Array.

    'drawing' zapíná generování výkresu (SVG + DXF). Je to třetí,
    NEPOVINNÝ parametr, takže stávající Python Node se dvěma vstupy
    funguje dál beze změny - výkres se vygeneruje. Připoj Boolean, když
    chceš mít nad tím kontrolu: výkres stojí 1 az 5 sekund navíc.

    Cesty k výkresům si vyžádej přes labview_api.query("drawing_paths",
    part_id) - stdout je vyhrazený pro cestu k modelu.
    """
    # Cesta ke skriptu, který skutečně provede modelování
    worker_script = os.path.join(os.path.dirname(__file__), 'freecad_worker.py')

    # Sestavení příkazu: freecad_python.exe freecad_worker.py part_type arg1 arg2...
    cmd = [FREECAD_PYTHON, worker_script, str(part_type)] + args

    # Přepínač jde prostředím, ne dalším argumentem: sys.argv[2:] jsou
    # Measurements a coerce_args by cokoliv navíc tiše ignoroval.
    env = dict(os.environ)
    env['MODELGEN_DRAWING'] = '1' if drawing else '0'

    try:
        # Spuštění odděleného 64-bit procesu
        result = subprocess.run(cmd, capture_output=True, text=True, check=True,
                                env=env)
        # Výstup (cesta k souboru) se vrátí zpět do LabVIEW
        return result.stdout.strip()

    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.strip() or e.stdout.strip()
        return f"ERROR: {error_msg}"