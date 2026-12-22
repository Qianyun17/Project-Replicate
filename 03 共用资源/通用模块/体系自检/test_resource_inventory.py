"""Check the shipped inventory, beyond synthetic resource fixtures."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / '.agents/skills/rae-app-build/scripts'))
import resources


class ResourceInventory(unittest.TestCase):
    def test_shipped_resources_are_usable(self):
        previous = Path.cwd()
        try:
            os.chdir(ROOT)
            self.assertTrue(resources.resources([]))
        finally:
            os.chdir(previous)
