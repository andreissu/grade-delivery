"""Build the native Finder entry point on a maintainer's Mac, not the user's."""
import ctypes
import os
from pathlib import Path
import platform
import subprocess
import sys


def python_library():
    """Find the shared library exporting this runtime's actual C entry point."""
    class DlInfo(ctypes.Structure):
        _fields_ = [("filename", ctypes.c_char_p), ("base", ctypes.c_void_p),
                    ("symbol", ctypes.c_char_p), ("address", ctypes.c_void_p)]

    dladdr = ctypes.CDLL(None).dladdr
    dladdr.argtypes = [ctypes.c_void_p, ctypes.POINTER(DlInfo)]
    dladdr.restype = ctypes.c_int
    info = DlInfo()
    if not dladdr(ctypes.cast(ctypes.pythonapi.Py_BytesMain, ctypes.c_void_p), ctypes.byref(info)):
        raise RuntimeError("Python does not provide a loadable shared library.")
    path = Path(os.fsdecode(info.filename)).resolve(strict=True)
    if path == Path(sys.executable).resolve():
        raise RuntimeError("Use a shared-library Python installation, such as python.org.")
    return path


def build(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).with_suffix(".c")
    for arch in ("arm64", "x86_64"):
        subprocess.run(["/usr/bin/clang", "-arch", arch, "-mmacosx-version-min=11.0",
                        "-Wall", "-Wextra", "-Werror", "-framework", "CoreFoundation",
                        str(source), "-o", str(folder / f"GradeDelivery-{arch}")], check=True)


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--runtime-library":
        print(python_library())
    elif len(sys.argv) == 2 and sys.argv[1] == "--architecture":
        print(platform.machine())
    else:
        build(sys.argv[1])
