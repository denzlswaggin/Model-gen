"""
Where the code lives and where its output goes.

    python/src/      this file and every other .py, plus the drawing
                     template - things a human wrote
    python/output/   models, drawings and the generated catalog config -
                     things the generator wrote

One module so the split is stated once. Four places used to derive their
output directory from __file__ and would all have started writing into
the source folder the moment the code moved.

Deliberately FreeCAD-free: labview_api imports this, and labview_api has
to load inside LabVIEW's own Python session where FreeCAD is absent.
"""

import os

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON_DIR = os.path.dirname(SRC_DIR)
OUTPUT_DIR = os.path.join(PYTHON_DIR, 'output')


def output_dir():
    """The output directory, created on first use."""
    if not os.path.isdir(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    return OUTPUT_DIR


def output(name):
    """Full path to a named file in the output directory."""
    return os.path.join(output_dir(), name)
