"""Set the native macOS application menu name before Tk creates its windows."""
import ctypes
import sys

def set_application_name(name):
    if sys.platform != "darwin":
        return False
    try:
        # Foundation's process name is used by Tk/Aqua when building the app menu.
        foundation = ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        address = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        get = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(address)
        string = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)(address)
        send = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(address)
        cls = objc.objc_getClass
        sel = objc.sel_registerName
        process = get(cls(b"NSProcessInfo"), sel(b"processInfo"))
        title = string(cls(b"NSString"), sel(b"stringWithUTF8String:"), name.encode("utf-8"))
        if not process or not title:
            return False
        send(process, sel(b"setProcessName:"), title)
        return True
    except (OSError, AttributeError, ValueError, TypeError):
        return False
