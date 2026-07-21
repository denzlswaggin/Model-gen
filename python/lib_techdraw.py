import os
import glob
import FreeCAD
import Part

def _default_template():
    # Získá přesnou cestu ke složce, kde se právě nachází tento skript
    current_dir = os.path.dirname(os.path.abspath(__file__))
    # Použije naši novou lokální šablonu
    template_path = os.path.join(current_dir, 'moje_sablona.svg')
    return template_path.replace('\\', '/')
    
    # Preferované šablony s rámečkem
    preferred = [
        'A4_Landscape_ISO7200TD.svg',
        'A4_Landscape_ISO7200.svg',
        'A4_Landscape_EN7200TD.svg',
        'Default_Template_A4_Landscape.svg'
    ]
    
    for name in preferred:
        test_path = os.path.join(template_dir, name)
        if os.path.exists(test_path):
            return test_path.replace('\\', '/')
            
    # Pokud nenajde preferovanou, vezme cokoliv A4
    fallback = glob.glob(os.path.join(template_dir, '*A4_Landscape*.svg'))
    if fallback:
        return fallback[0].replace('\\', '/')
        
    return os.path.join(template_dir, 'Default_Template_A4_Landscape.svg').replace('\\', '/')

def create_drawing(shape, part_type, params, output_dir,
                    material="Steel", thread_note=None, template=None,
                    close_document=True):
    import FreeCADGui as Gui

    template = template or _default_template()
    if not os.path.exists(template):
        raise FileNotFoundError(f"TechDraw template not found: {template}")

    if not Gui.getMainWindow():
        Gui.showMainWindow()

    doc = FreeCAD.newDocument("drawing_tmp")
    try:
        part_obj = doc.addObject("Part::Feature", "GeneratedPart")
        part_obj.Shape = shape
        doc.recompute()

        template_obj = doc.addObject('TechDraw::DrawSVGTemplate', 'Template')
        template_obj.Template = template

        page = doc.addObject('TechDraw::DrawPage', 'Page')
        page.Template = template_obj

        # DŮLEŽITÉ: Nejprve addView, až pak souřadnice!
        # Front view
        front = doc.addObject('TechDraw::DrawViewPart', 'FrontView')
        front.Source = [part_obj]
        front.Direction = FreeCAD.Vector(0, -1, 0)
        page.addView(front)
        front.X = 130
        front.Y = 110
        front.Scale = 1.0

        # Top view
        top = doc.addObject('TechDraw::DrawViewPart', 'TopView')
        top.Source = [part_obj]
        top.Direction = FreeCAD.Vector(0, 0, -1)
        page.addView(top)
        top.X = 190
        top.Y = 110
        top.Scale = 1.0

        # Iso view
        iso = doc.addObject('TechDraw::DrawViewPart', 'IsoView')
        iso.Source = [part_obj]
        iso.Direction = FreeCAD.Vector(1, -1, 1)
        page.addView(iso)
        iso.X = 250
        iso.Y = 110
        iso.Scale = 1.0

        # Parameter block
        note = doc.addObject('TechDraw::DrawViewAnnotation', 'ParamBlock')
        lines = [f"Part: {part_type}", f"Material: {material}"]
        if thread_note:
            lines.append(f"Thread: {thread_note}")
        for label, value in params.items():
            lines.append(f"{label} = {value}")
        note.Text = lines
        page.addView(note)
        note.X = 30
        note.Y = 150

        doc.recompute()

        output_file = os.path.join(output_dir, f"drawing_{part_type}.pdf")
        Gui.export([page], output_file)

        return output_file
    finally:
        if close_document:
            FreeCAD.closeDocument(doc.Name)