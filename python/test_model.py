import FreeCAD
import Part
import lib_fasteners

def test_screw():
    # 1. Zadej stejné parametry, jaké máš v LabVIEW
    params = [6.0, 11.0, 8.0, 20.0, 13.0, 5.5, 4.0, 2.5, 0.25, 0.5, 1.5, 0.75]
    
    # 2. Vygeneruj model
    shape = lib_fasteners.create_precision_shoulder_screw(*params)
    
    # 3. Změř klíčové hodnoty (Bounding Box)
    bbox = shape.BoundBox
    print("--- INŽENÝRSKÝ TEST MODELU ---")
    print(f"Celková výška (Z): {bbox.ZLength:.3f} mm (Očekáváno: {params[5] + params[3] + params[1]})")
    print(f"Průměr hlavy (X): {bbox.XLength:.3f} mm (Očekáváno: {params[4]})")
    print(f"Průměr dříku (X): {params[2]:.3f} mm (Zadáno)")
    
    # Export pro vizuální kontrolu
    shape.exportStl("test_vystup.stl", 0.005)
    print("Testovací model uložen jako 'test_vystup.stl'")

if __name__ == '__main__':
    test_screw()