"""Run the system checks from the repository root."""
from pathlib import Path
import os
import sys
import unittest

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parents[2])
    unittest.main(module=None, argv=[sys.argv[0], "discover", "-s", "03 共用资源/通用模块/体系自检", *sys.argv[1:]])
