import FreeCAD
import Part
import math
from core_tools import EPS

def create_spur_gear(module, num_teeth, thickness, bore_diameter):
    """
    Generates a professional spur gear based on standard metric module.
    """
    if num_teeth < 3:
        raise ValueError("A gear must have at least 3 teeth.")
        
    # Standardní výpočty ozubeného kola
    pitch_radius = (module * num_teeth) / 2.0
    outer_radius = pitch_radius + module
    root_radius = pitch_radius - (1.25 * module)
    
    # 1. Vytvoření základního disku (polotovaru)
    gear = Part.makeCylinder(outer_radius, thickness)
    
    # 2. Vyříznutí středové díry (Bore) pro hřídel
    if bore_diameter > 0:
        bore = Part.makeCylinder(bore_diameter / 2.0, thickness + 2 * EPS)
        bore.translate(FreeCAD.Vector(0, 0, -EPS))
        gear = gear.cut(bore)
        
    # 3. Vytvoření nástroje pro vyříznutí mezery mezi zuby (Cutter)
    # Pro zjednodušení používáme aproximaci evolventy pomocí lichoběžníku,
    # což pro 3D tisk a vizualizaci naprosto dostačuje.
    tooth_angle_rad = (2 * math.pi) / num_teeth
    gap_angle_rad = tooth_angle_rad / 2.0
    
    gap_bottom_half_angle = gap_angle_rad * 0.4
    gap_top_half_angle = gap_angle_rad * 0.75
    cut_outer = outer_radius + module
    
    p1 = FreeCAD.Vector(root_radius * math.cos(-gap_bottom_half_angle), root_radius * math.sin(-gap_bottom_half_angle), 0)
    p2 = FreeCAD.Vector(cut_outer * math.cos(-gap_top_half_angle), cut_outer * math.sin(-gap_top_half_angle), 0)
    p3 = FreeCAD.Vector(cut_outer * math.cos(gap_top_half_angle), cut_outer * math.sin(gap_top_half_angle), 0)
    p4 = FreeCAD.Vector(root_radius * math.cos(gap_bottom_half_angle), root_radius * math.sin(gap_bottom_half_angle), 0)
    
    boundary = Part.makePolygon([p1, p2, p3, p4, p1])
    face = Part.Face(boundary)
    cutter_base = face.extrude(FreeCAD.Vector(0, 0, thickness + 2 * EPS))
    cutter_base.translate(FreeCAD.Vector(0, 0, -EPS))
    
    # 4. Odečtení všech mezer po obvodu
    for i in range(int(num_teeth)):
        c = cutter_base.copy()
        c.rotate(FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,0,1), i * (360.0 / num_teeth))
        gear = gear.cut(c)
        
    gear.sewShape()
    return gear.removeSplitter()

def create_v_belt_pulley(d_out, w_pulley, v_angle, v_depth, v_width, d_hub, l_hub, d_bore, key_w, key_h):
    """
    Vygeneruje klínovou řemenici s nábojem a drážkou pro pero.
    
    Parametry:
    d_out    - Vnější průměr řemenice
    w_pulley - Šířka hlavní části řemenice
    v_angle  - Úhel klínové drážky ve stupních (obvykle 34 nebo 38)
    v_depth  - Hloubka klínové drážky
    v_width  - Šířka klínové drážky na horním okraji
    d_hub    - Průměr náboje
    l_hub    - Přesah náboje (o kolik mm náboj vystupuje z řemenice)
    d_bore   - Průměr vnitřní díry pro hřídel
    key_w    - Šířka drážky pro pero
    key_h    - Výška drážky pro pero (měřeno od stěny vnitřní díry)
    """
    
    # 1. Základní tělo (hlavní válec + válec náboje)
    body = Part.makeCylinder(d_out / 2.0, w_pulley)
    hub = Part.makeCylinder(d_hub / 2.0, w_pulley + l_hub)
    pulley_solid = body.fuse(hub)
    
    # 2. Vyřezání klínové drážky (Rotace 2D profilu drážky a následný Boolean Cut)
    alpha = math.radians(v_angle / 2.0)
    bot_w_half = (v_width / 2.0) - (v_depth * math.tan(alpha))
    
    z_center = w_pulley / 2.0
    r_outer = (d_out / 2.0) + 5.0  # Přesah pro čistý řez
    
    p1 = FreeCAD.Vector(r_outer, 0, z_center - v_width/2.0)
    p2 = FreeCAD.Vector((d_out/2.0) - v_depth, 0, z_center - bot_w_half)
    p3 = FreeCAD.Vector((d_out/2.0) - v_depth, 0, z_center + bot_w_half)
    p4 = FreeCAD.Vector(r_outer, 0, z_center + v_width/2.0)
    
    # Uzavření řezáku z vnější strany
    p5 = FreeCAD.Vector(r_outer + 10, 0, z_center + v_width/2.0)
    p6 = FreeCAD.Vector(r_outer + 10, 0, z_center - v_width/2.0)
    
    wire = Part.makePolygon([p1, p2, p3, p4, p5, p6, p1])
    face = Part.Face(wire)
    
    # Ortočení profilu kolem osy Z (vytvoří kruhový prstenec drážky)
    groove_cut = face.revolve(FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,0,1), 360)
    pulley_solid = pulley_solid.cut(groove_cut)
    
    # 3. Vyřezání středové díry a drážky pro pero s využitím bezpečné tolerance (EPS)
    total_length = w_pulley + l_hub + (2 * EPS)
    bore = Part.makeCylinder(d_bore / 2.0, total_length)
    bore.translate(FreeCAD.Vector(0, 0, -EPS))
    
    # Drážka pro pero (Keyway) jako hranol
    keyway = Part.makeBox(key_w, (d_bore / 2.0) + key_h, total_length)
    # Vycentrování hranolu na osu X a posun po ose Z
    keyway.translate(FreeCAD.Vector(-key_w / 2.0, 0, -EPS))
    
    # Spojení díry a drážky pro pero do jednoho nástroje
    center_hole = bore.fuse(keyway)
    pulley_solid = pulley_solid.cut(center_hole)
    
    pulley_solid.sewShape()
    return pulley_solid.removeSplitter()