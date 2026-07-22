import FreeCAD
import Part
import math

import lib_common
from core_tools import EPS

# Metric thread database
METRIC_THREADS = {
    'M4': (4.0, 0.7, 7.0, 2.8),
    'M5': (5.0, 0.8, 8.0, 3.5),
    'M6': (6.0, 1.0, 10.0, 4.0),
    'M8': (8.0, 1.25, 13.0, 5.3),
    'M10': (10.0, 1.5, 16.0, 6.4)
}

# DIN 912 socket head cap screw dimensions (approximate standard values):
# thread_size -> (thread_diameter, head_diameter, head_height, hex_socket_across_flats)
SOCKET_HEAD_SCREWS = {
    'M4': (4.0, 7.0, 4.0, 3.0),
    'M5': (5.0, 8.5, 5.0, 4.0),
    'M6': (6.0, 10.0, 6.0, 5.0),
    'M8': (8.0, 13.0, 8.0, 6.0),
    'M10': (10.0, 16.0, 10.0, 8.0)
}

def create_precision_shoulder_screw(d, b, ds, l, dk, k, s, t, r1, g1, g2, chamf):
    """
    ISO 7379 Precision Shoulder Screw (Lícovaný šroub).
    Generováno pokročilou metodou rotace 2D profilu pro absolutní přesnost
    včetně odlehčovacích zápichů a přechodových rádiusů.
    """
    # 1. Definice 2D profilu (polovina řezu šroubu)
    # Počátek osy Z (0) je přesně na spodní hraně hlavy (začátek dříku)
    
    # Hloubka zápichu závitu (odhad pro vizualizaci, např. 0.6 mm pod úroveň závitu)
    thread_undercut_r = (d / 2.0) - 0.6 
    
    body_profilu = [
        FreeCAD.Vector(0, 0, k),                           # Střed vršku hlavy
        FreeCAD.Vector(dk/2.0, 0, k),                      # Vnější hrana hlavy nahoře
        FreeCAD.Vector(dk/2.0, 0, 0),                      # Vnější hrana hlavy dole
        
        # Detail zápichu a rádiusu pod hlavou (g1, r1)
        FreeCAD.Vector((ds/2.0) - g1, 0, 0),               # Začátek zápichu pod hlavou
        FreeCAD.Vector((ds/2.0) - g1, 0, -r1),             # Hloubka zápichu
        FreeCAD.Vector(ds/2.0, 0, -2.0 * r1),              # Přechod zpět na dřík (zjednodušený rádius)
        
        # Lícovaný dřík
        FreeCAD.Vector(ds/2.0, 0, -l + g2),                # Dřík končí u zápichu před závitem
        
        # Zápich závitu (g2)
        FreeCAD.Vector(thread_undercut_r, 0, -l + g2),     # Zanoření do zápichu závitu
        FreeCAD.Vector(thread_undercut_r, 0, -l),          # Spodek zápichu závitu
        
        # Závitová část
        FreeCAD.Vector(d/2.0, 0, -l),                      # Začátek vnějšího průměru závitu
        FreeCAD.Vector(d/2.0, 0, -l - b + chamf),          # Konec závitu těsně před sražením
        
        # Sražení konce šroubu (30° podle výkresu -> tan(30) = ~0.577)
        FreeCAD.Vector((d/2.0) - (chamf * 0.577), 0, -l - b), 
        
        # Návrat na středovou osu a uzavření polygonu
        FreeCAD.Vector(0, 0, -l - b),                      # Úplný spodek na ose Z
        FreeCAD.Vector(0, 0, k)                            # Zpět na začátek
    ]

    # Vytvoření tělesa rotací
    polygon = Part.makePolygon(body_profilu)
    face = Part.Face(polygon)
    screw_body = face.revolve(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 360)

    # 2. Vyříznutí imbusového šestihranu do hlavy
    # Stejný postup jako u socket_screw, ale aplikovaný na naše orotované těleso
    circumscribed_radius = (s / 2.0) / math.cos(math.pi / 6)
    hex_points = []
    for i in range(7):
        angle = i * (math.pi / 3)
        x = circumscribed_radius * math.cos(angle)
        y = circumscribed_radius * math.sin(angle)
        hex_points.append(FreeCAD.Vector(x, y, 0))
    
    hex_face = Part.Face(Part.makePolygon(hex_points))
    # Přidáme EPS k výšce nástroje pro čistý řez na horní stěně hlavy
    socket_tool = hex_face.extrude(FreeCAD.Vector(0, 0, t + EPS))
    socket_tool.translate(FreeCAD.Vector(0, 0, k - t))

    # Finální operace
    result = screw_body.cut(socket_tool)
    return lib_common.finish(result)

def create_hex_bolt(thread_size, bolt_length):
    if thread_size not in METRIC_THREADS:
        raise ValueError(f"Unknown thread size: {thread_size}")

    thread_dia, pitch, width_across_flats, head_height = METRIC_THREADS[thread_size]
    shaft_radius = thread_dia / 2.0

    # Dřík: stejný trik jako u hřídele -> mírně zasahuje DO hlavy
    # (ne jen na ni navazuje v jedné rovině), aby fuse měl jasný,
    # ne koplanární průnik.
    shaft = Part.makeCylinder(shaft_radius, bolt_length + EPS)

    circumscribed_radius = (width_across_flats / 2.0) / math.cos(math.pi / 6)
    hex_points = []
    for i in range(7):
        angle = i * (math.pi / 3)
        x = circumscribed_radius * math.cos(angle)
        y = circumscribed_radius * math.sin(angle)
        hex_points.append(FreeCAD.Vector(x, y, 0))
    boundary = Part.makePolygon(hex_points)
    face = Part.Face(boundary)
    head = face.extrude(FreeCAD.Vector(0, 0, head_height))

    # Přesah dolů o EPS, aby se dřík s hlavou překryl, ne jen dotýkal
    shaft.translate(FreeCAD.Vector(0, 0, head_height - EPS))

    bolt = head.fuse(shaft)
    return lib_common.finish(bolt)


def create_socket_head_screw(thread_size, screw_length):
    """
    DIN 912 socket head cap screw: cylindrical head with a hex socket
    (Allen key recess) machined into the top - a BLIND hole, unlike every
    other hole in this project so far. It must stop inside the material,
    not cut through, so the EPS trick is used differently here: only the
    top opening gets an EPS margin (for a clean cut at the surface); the
    bottom of the socket floats inside the head with no epsilon needed,
    since it isn't shared with any other face.
    """
    if thread_size not in SOCKET_HEAD_SCREWS:
        raise ValueError(f"Unknown thread size: {thread_size}")

    thread_dia, head_dia, head_height, socket_af = SOCKET_HEAD_SCREWS[thread_size]
    shaft_radius = thread_dia / 2.0
    head_radius = head_dia / 2.0

    # Socket depth: standard practice leaves a solid base under the
    # socket rather than machining all the way through the head.
    socket_depth = head_height * 0.75

    if socket_depth >= head_height:
        raise ValueError("Socket depth would cut through the head")

    # Head sits at z: [0, head_height]. Shaft hangs below it, overlapping
    # up into the head by EPS (same trick as vytvor_hridel/create_hex_bolt).
    head = Part.makeCylinder(head_radius, head_height)

    shaft = Part.makeCylinder(shaft_radius, screw_length + EPS)
    shaft.translate(FreeCAD.Vector(0, 0, -screw_length))

    # Not sewn here. Sewing mid-build turns the solid into a Shell, and
    # cutting a shell yields a shell, so the finished screw could never
    # be promoted back to a Solid. All sewing happens once, at the end,
    # in lib_common.finish.
    body = head.fuse(shaft)

    # Hex socket: a hexagonal prism cut down from the top of the head.
    # Extends EPS above the top face (clean open cut at the surface),
    # but its bottom face stops exactly at socket_depth - never reaching
    # z=0, so it never touches the shaft or exits the far side.
    circumscribed_radius = (socket_af / 2.0) / math.cos(math.pi / 6)
    hex_points = []
    for i in range(7):
        angle = i * (math.pi / 3)
        x = circumscribed_radius * math.cos(angle)
        y = circumscribed_radius * math.sin(angle)
        hex_points.append(FreeCAD.Vector(x, y, 0))
    boundary = Part.makePolygon(hex_points)
    face = Part.Face(boundary)

    socket_tool = face.extrude(FreeCAD.Vector(0, 0, socket_depth + EPS))
    socket_tool.translate(FreeCAD.Vector(0, 0, head_height - socket_depth))

    result = body.cut(socket_tool)
    return lib_common.finish(result)


def vytvor_hridel(p1, p2, p3, p4):
    priruba = Part.makeCylinder(p1, 2)
    hridel = Part.makeCylinder(p2, p3 + EPS)
    hridel.translate(FreeCAD.Vector(0, 0, 2 - EPS))
    vysledek = priruba.fuse(hridel)
    return lib_common.finish(vysledek)


def vytvor_podlozku(p1, p2, p3, p4):
    """
    Spacer / washer. p1 = inner DIAMETER, p2 = outer DIAMETER, p3 = thickness.

    Both diameters are halved because makeCylinder takes a radius. They
    were not, so every washer came out at exactly twice its stated size -
    the M8 defaults of 8.4 / 16.0, which are the DIN 125 dimensions,
    built a 16.8 / 32.0 ring. Nothing caught it: the shape was valid, and
    the catalog labels said "diameter" while the geometry read them as
    radii. It only showed up once the drawings started dimensioning what
    was actually there rather than what the parameters claimed.
    """
    vnejsi_valec = Part.makeCylinder(p2 / 2.0, p3)
    vnitrni_valec = Part.makeCylinder(p1 / 2.0, p3 + 2 * EPS)
    vnitrni_valec.translate(FreeCAD.Vector(0, 0, -EPS))
    vysledek = vnejsi_valec.cut(vnitrni_valec)
    return lib_common.finish(vysledek)


def vytvor_l_profil(p1, p2, p3, p4):
    plny_blok = Part.makeBox(p1, p2, p3)
    vyrez = Part.makeBox((p1 - p4) + EPS, p2 + 2 * EPS, (p3 - p4) + EPS)
    vyrez.translate(FreeCAD.Vector(p4, -EPS, p4))
    vysledek = plny_blok.cut(vyrez)
    return lib_common.finish(vysledek)


def vytvor_housing(p1, p2, p3, p4):
    vnejsi = Part.makeBox(p1, p2, p3)
    vnitrni = Part.makeBox(p1 - 2 * p4, p2 - 2 * p4, p3 - p4 + EPS)
    vnitrni.translate(FreeCAD.Vector(p4, p4, p4))
    vysledek = vnejsi.cut(vnitrni)
    return lib_common.finish(vysledek)