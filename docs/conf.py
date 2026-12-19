import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

project = "ROV operator station (rovctl)"
author = "Zeina"
extensions = ["sphinx.ext.autodoc", "sphinx.ext.viewcode"]
autodoc_member_order = "bysource"
# Hardware / GUI libraries are not needed to build the docs.
autodoc_mock_imports = ["pygame", "pymavlink", "cv2", "PySide6", "serial", "numpy"]
html_theme = "alabaster"
exclude_patterns = ["_build"]
