"""A native macOS status item using the same running desktop application.

No separate collector, third-party service or grade data in the status menu.
Aqua Tk drives the Cocoa event loop; native callbacks only enqueue commands.
"""


from functools import lru_cache


@lru_cache(maxsize=1)
def _target_class():
    # Keep one Objective-C class for the lifetime of the Python process.
    from Foundation import NSObject
    import objc

    class GradeDeliveryStatusTarget(NSObject):
        # AppKit invokes these during native menu tracking. Do not call Tcl/Tk,
        # schedule Tk callbacks, or mutate the native menu from this stack.
        @objc.IBAction
        def checkGrades_(self, sender):
            self.commands.put("check")

        @objc.IBAction
        def showWindow_(self, sender):
            self.commands.put("show")

        @objc.IBAction
        def hideWindow_(self, sender):
            self.commands.put("hide")

        @objc.IBAction
        def quitApp_(self, sender):
            self.commands.put("quit")

    return GradeDeliveryStatusTarget


class MenuBar:
    def __init__(self, commands):
        from AppKit import NSApplication, NSImage, NSMenu, NSMenuItem, NSStatusBar, NSVariableStatusItemLength

        self.target = _target_class().alloc().init()
        self.target.commands = commands
        self.bar = NSStatusBar.systemStatusBar()
        self.item = self.bar.statusItemWithLength_(NSVariableStatusItemLength)
        try:
            button = self.item.button()
            image = NSImage.imageWithSystemSymbolName_accessibilityDescription_("tray.and.arrow.down", "Grade Delivery")
            if image is not None:
                image.setTemplate_(True)
                button.setImage_(image)
            else:
                button.setTitle_("MB")
            button.setToolTip_("Sisu's MB Collect")
            self.menu = NSMenu.alloc().init()
            self.menu.setAutoenablesItems_(False)
            self.status = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Ready", None, "")
            self.status.setEnabled_(False)
            self.menu.addItem_(self.status)
            self.menu.addItem_(NSMenuItem.separatorItem())

            def add(title, selector):
                item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, selector, "")
                item.setTarget_(self.target)
                self.menu.addItem_(item)
                return item

            self.check = add("Check grades now", "checkGrades:")
            self.show = add("Open Grade Delivery", "showWindow:")
            self.hide = add("Hide window", "hideWindow:")
            self.menu.addItem_(NSMenuItem.separatorItem())
            self.quit = add("Quit Grade Delivery", "quitApp:")
            self.item.setMenu_(self.menu)
            self.application = NSApplication.sharedApplication()
        except Exception:
            self.close()
            raise

    def update(self, *, busy, form_open, status):
        self.check.setEnabled_(not busy and not form_open)
        self.hide.setEnabled_(not busy)
        self.status.setTitle_(status)

    def activate(self):
        self.application.activateIgnoringOtherApps_(True)

    def close(self):
        self.bar.removeStatusItem_(self.item)
