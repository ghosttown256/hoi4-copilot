"""Shared test setup.

The tests always exercise this checkout. pyproject.toml puts src/ and scripts/ on the import
path of the test process; the line below does the same for the child processes some tests
start (the CLI, the stdio server), so an older installed copy is never tested by mistake.
"""
import os
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / 'src'
os.environ['PYTHONPATH'] = os.pathsep.join(filter(None, [str(SOURCE), os.environ.get('PYTHONPATH')]))
