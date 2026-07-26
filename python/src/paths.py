"""
Single source for the src/ (human-written) vs output/ (generated) split.
Four places used to derive output from __file__ and would have written into
the source folder the moment the code moved.

FreeCAD-free on purpose: labview_api imports this and must load inside
LabVIEW's own Python session, where FreeCAD is absent.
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
