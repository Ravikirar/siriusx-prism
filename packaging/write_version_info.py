"""Writes build/version_info.txt (Windows file properties) from the package version."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
text = (ROOT / "src" / "siriusx_prism" / "__init__.py").read_text(encoding="utf-8")
version = re.search(r'__version__ = "([^"]+)"', text).group(1)
numbers = [int(n) for n in re.findall(r"\d+", version)[:3]] + [0]
tuple_text = ", ".join(str(n) for n in numbers[:4])
template = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tuple_text}), prodvers=({tuple_text}), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'SiriusXAI'),
      StringStruct('FileDescription', 'SiriusX Prism'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'SiriusXPrism'),
      StringStruct('LegalCopyright', 'Copyright (c) 2026 Avinash Kumar (SiriusXAI)'),
      StringStruct('OriginalFilename', 'SiriusXPrism.exe'),
      StringStruct('ProductName', 'SiriusX Prism'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
out = ROOT / "build" / "version_info.txt"
out.parent.mkdir(exist_ok=True)
out.write_text(template, encoding="utf-8")
print(version)
sys.exit(0)
