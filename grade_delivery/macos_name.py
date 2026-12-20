"""macOS application-menu branding, independent of the Python launcher."""
import ctypes
import sys

APPLICATION_NAME = "Sisu's MB Collect"


def set_application_name(name=APPLICATION_NAME):
    """Set the Cocoa process and bundle names before creating the first Tk root.

    Only the in-memory metadata of this process is changed; the Python
    installation and its on-disk Info.plist are never modified.
    """
    if sys.platform != "darwin":
        return False
    try:
        foundation = ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        ptr = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.objc_getClass.restype = ptr
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ptr
        address = ctypes.cast(objc.objc_msgSend, ptr).value
        get = ctypes.CFUNCTYPE(ptr, ptr, ptr)(address)
        string = ctypes.CFUNCTYPE(ptr, ptr, ptr, ctypes.c_char_p)(address)
        send = ctypes.CFUNCTYPE(None, ptr, ptr, ptr)(address)
        is_kind = ctypes.CFUNCTYPE(ctypes.c_bool, ptr, ptr, ptr)(address)
        set_value = ctypes.CFUNCTYPE(None, ptr, ptr, ptr, ptr)(address)
        cls, sel = objc.objc_getClass, objc.sel_registerName

        def nsstring(value):
            return string(cls(b"NSString"), sel(b"stringWithUTF8String:"), value.encode("utf-8"))

        process = get(cls(b"NSProcessInfo"), sel(b"processInfo"))
        title = nsstring(name)
        if not process or not title:
            return False
        send(process, sel(b"setProcessName:"), title)
        bundle = get(cls(b"NSBundle"), sel(b"mainBundle"))
        # Aqua Tk looks up CFBundleName before consulting the process name.
        # Guard against read-only Foundation dictionaries.
        if bundle:
            for selector in (b"infoDictionary", b"localizedInfoDictionary"):
                info = get(bundle, sel(selector))
                if info and is_kind(info, sel(b"isKindOfClass:"), cls(b"NSMutableDictionary")):
                    for key in ("CFBundleName", "CFBundleDisplayName"):
                        set_value(info, sel(b"setObject:forKey:"), title, nsstring(key))
        return True
    except (OSError, AttributeError, ValueError, TypeError):
        return False


def install_application_menu(root, close, product_name):
    """Install the labelled app menu even when Cocoa keeps Python's name.

    Aqua inserts a special default app menu if none is supplied. Register the
    special 'apple' menu, then remove that placeholder and install a real
    labelled menu. The ordinary Tk menu label does not depend on Python.app.
    """
    if root.tk.call("tk", "windowingsystem") != "aqua":
        return
    import tkinter as tk
    from tkinter import messagebox
    from . import __version__

    menu = tk.Menu(root, tearoff=False)
    placeholder = tk.Menu(menu, name="apple", tearoff=False)
    menu.add_cascade(menu=placeholder, label=APPLICATION_NAME)
    root.configure(menu=menu)
    placeholder.destroy()

    app = tk.Menu(menu, tearoff=False)
    menu.add_cascade(menu=app, label=APPLICATION_NAME)
    app.add_command(label=f"About {APPLICATION_NAME}",
                    command=lambda: messagebox.showinfo(
                        APPLICATION_NAME, f"{product_name}\nVersion {__version__}", parent=root))
    app.add_separator()
    app.add_command(label=f"Quit {APPLICATION_NAME}", accelerator="⌘Q", command=close)

    edit = tk.Menu(menu, tearoff=False)
    menu.add_cascade(menu=edit, label="Edit")

    def edit_event(event):
        widget = root.focus_get()
        if widget is not None:
            widget.event_generate(event)

    for label, key, event in (("Undo", "Z", "<<Undo>>"), ("Cut", "X", "<<Cut>>"),
                              ("Copy", "C", "<<Copy>>"), ("Paste", "V", "<<Paste>>"),
                              ("Select All", "A", "<<SelectAll>>")):
        edit.add_command(label=label, accelerator="⌘" + key,
                         command=lambda event=event: edit_event(event))

    # Respect the app's busy-state guard for both menu and keyboard Quit.
    root.createcommand("::tk::mac::Quit", close)

    def quit_key(_event):
        close()
        return "break"

    root.bind_all("<Command-q>", quit_key)
    return menu
