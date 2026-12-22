"""Regression tests for both desktop entry points and the Aqua menu label."""
import ctypes
import sys
import unittest
from unittest.mock import Mock, patch

from grade_delivery import macos_name


class MenuTests(unittest.TestCase):
    def test_exact_label_and_non_aqua_noop(self):
        self.assertEqual(macos_name.APPLICATION_NAME, "Sisu's MB Collect")
        root = Mock()
        root.tk.call.return_value = "x11"
        self.assertIsNone(macos_name.install_application_menu(root, Mock(), "Grade Delivery"))
        root.configure.assert_not_called()

    def test_both_entry_points_use_shared_menu_and_guarded_quit(self):
        from grade_delivery import gui, updater
        for module, model, product in (
            (gui, "App", "Grade Delivery"), (updater, "Updater", "Update Grade Delivery")
        ):
            with self.subTest(product=product), patch.object(sys, "platform", "darwin"), \
                 patch("tkinter.Tk") as tk, patch.object(module, model) as app, \
                 patch.object(macos_name, "set_application_name") as rename, \
                 patch.object(macos_name, "install_application_menu") as menu:
                with patch.object(sys, "argv", ["grade_delivery"]):
                    module.main()
                rename.assert_called_once_with()
                tk.assert_called_once_with(className=macos_name.APPLICATION_NAME)
                menu.assert_called_once_with(tk.return_value, app.return_value.close, product)
                tk.return_value.mainloop.assert_called_once()
                if module is gui:
                    tk.return_value.after_idle.assert_called_once_with(app.return_value.install_menu_bar)

    @unittest.skipUnless(sys.platform == "darwin", "Requires Aqua Tk")
    def test_actual_aqua_menu(self):
        import tkinter as tk

        macos_name.set_application_name()
        try:
            root = tk.Tk(className=macos_name.APPLICATION_NAME)
        except tk.TclError as exc:
            self.skipTest(f"Aqua display unavailable: {exc}")
        try:
            menu = macos_name.install_application_menu(root, root.destroy, "Grade Delivery")
            self.assertEqual(menu.entrycget(0, "label"), macos_name.APPLICATION_NAME)
            self.assertEqual(str(root.cget("menu")), str(menu))
            root.update()
            # Inspect the actual native NSMenu, not only the Tk configuration.
            objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
            ptr = ctypes.c_void_p
            objc.objc_getClass.argtypes = [ctypes.c_char_p]
            objc.objc_getClass.restype = ptr
            objc.sel_registerName.argtypes = [ctypes.c_char_p]
            objc.sel_registerName.restype = ptr
            address = ctypes.cast(objc.objc_msgSend, ptr).value
            get = ctypes.CFUNCTYPE(ptr, ptr, ptr)(address)
            count = ctypes.CFUNCTYPE(ctypes.c_long, ptr, ptr)(address)
            item_at = ctypes.CFUNCTYPE(ptr, ptr, ptr, ctypes.c_long)(address)
            utf8 = ctypes.CFUNCTYPE(ctypes.c_char_p, ptr, ptr)(address)
            sel = objc.sel_registerName
            app = get(objc.objc_getClass(b"NSApplication"), sel(b"sharedApplication"))
            native = get(app, sel(b"mainMenu"))
            self.assertTrue(native)
            titles = []
            for index in range(count(native, sel(b"numberOfItems"))):
                item = item_at(native, sel(b"itemAtIndex:"), index)
                title = get(item, sel(b"title"))
                titles.append(utf8(title, sel(b"UTF8String")).decode() if title else "")
            self.assertIn(macos_name.APPLICATION_NAME, titles)
            self.assertNotIn("Python", titles)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
