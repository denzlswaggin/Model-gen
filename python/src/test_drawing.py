import FreeCAD
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
import lib_fasteners
import lib_techdraw

def test_pdf():
    # 1. Vygenerujeme tvar šroubu (hodnoty z našeho předchozího testu)
    params_list = [6.0, 11.0, 8.0, 20.0, 13.0, 5.5, 4.0, 2.5, 0.25, 0.5, 1.5, 0.75]
    print("Generuji 3D model...")
    shape = lib_fasteners.create_precision_shoulder_screw(*params_list)

    # 2. Parametry, které se vypíšou do textového bloku na výkresu
    params_dict = {
        "d (závit)": 6.0,
        "l (délka)": 20.0,
        "ds (dřík)": 8.0
    }

    # 3. Složka pro uložení (použije aktuální složku, kde je skript)
    output_dir = paths.output_dir()
    if not output_dir:
        output_dir = r"C:\Users\danie\OneDrive\Plocha\Model generator\python"

    # 4. Spuštění tvorby výkresu
    print("Skládám výkres...")
    pdf_path = lib_techdraw.create_drawing(
        shape=shape,
        part_type="ISO_7379_Test",
        params=params_dict,
        output_dir=output_dir,
        material="Steel",
        thread_note="M6 - 6g",
        close_document=False  # DŮLEŽITÉ: Nechá výkres otevřený ve FreeCADu!
    )
    
    print(f"Hotovo! PDF uloženo do: {pdf_path}")

if __name__ == '__main__':
    test_pdf()