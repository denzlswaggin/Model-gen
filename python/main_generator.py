import subprocess
import os

# Cesta k 64-bitovému interpretu uvnitř FreeCADu
FREECAD_PYTHON = r'C:\Program Files\FreeCAD 1.1\bin\python.exe'

def generate_model(part_type, args):
    """
    Tuto funkci volá přímo LabVIEW přes Python Node.
    'args' je seznam textů z tvého Array.
    """
    # Cesta ke skriptu, který skutečně provede modelování
    worker_script = os.path.join(os.path.dirname(__file__), 'freecad_worker.py')
    
    # Sestavení příkazu: freecad_python.exe freecad_worker.py part_type arg1 arg2...
    cmd = [FREECAD_PYTHON, worker_script, str(part_type)] + args

    try:
        # Spuštění odděleného 64-bit procesu
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        # Výstup (cesta k souboru) se vrátí zpět do LabVIEW
        return result.stdout.strip()
        
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.strip() or e.stdout.strip()
        return f"ERROR: {error_msg}"