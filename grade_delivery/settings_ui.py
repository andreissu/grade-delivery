"""Native, scrollable desktop settings pages with explicit save/verify actions."""
from __future__ import annotations

import fcntl
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import webbrowser

from .config import load_settings, private_directory, save_settings
from .dpdash import APIError, DOCS, find_subject
from . import settings_service as svc


class FormPage(tk.Frame):
    def __init__(self, parent, app, home, title, subtitle):
        self.app, self.home, self.p = app, home, app.palette
        p = self.p
        super().__init__(parent, bg=p["bg"], padx=28, pady=23)
        style = ttk.Style(self)
        style.configure("Form.GD.TEntry", fieldbackground=p["paper"], foreground=p["ink"],
                        bordercolor=p["line"], lightcolor=p["line"], darkcolor=p["line"], padding=6)
        style.map("Form.GD.TEntry", bordercolor=[("focus", p["green"])],
                  fieldbackground=[("readonly", p["pale"]), ("disabled", p["bg"])])
        style.configure("Form.GD.TCombobox", fieldbackground=p["paper"], foreground=p["ink"],
                        bordercolor=p["line"], arrowcolor=p["green"], padding=6)
        style.map("Form.GD.TCombobox", fieldbackground=[("readonly", p["paper"])],
                  selectbackground=[("readonly", p["paper"])], selectforeground=[("readonly", p["ink"])])
        style.configure("Form.GD.TRadiobutton", background=p["paper"], foreground=p["ink"],
                        font=("Helvetica Neue", 12), padding=(3, 5))
        self.controls = []
        self.status = tk.StringVar(value="")
        self.label(self, title, size=27, bold=True).pack(anchor="w")
        self.label(self, subtitle, muted=True, wrap=480).pack(anchor="w", pady=(4, 15))
        footer = tk.Frame(self, bg=p["bg"])
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        self.actions = tk.Frame(footer, bg=p["bg"])
        self.actions.pack(fill="x")
        self.status_label = self.label(footer, "", muted=True, wrap=480, textvariable=self.status)
        self.status_label.pack(anchor="w", fill="x", pady=(7, 0))
        region = tk.Frame(self, bg=p["bg"])
        region.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(region, bg=p["bg"], highlightthickness=0, borderwidth=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(region, orient="vertical", command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.content = tk.Frame(self.canvas, bg=p["bg"])
        window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        # A private bindtag provides wheel scrolling over entries, cards and labels.
        self.wheel_tag = "GradeSettingsWheel" + str(id(self))
        self.bind_class(self.wheel_tag, "<MouseWheel>", self.wheel)
        self.bind("<Destroy>", self.cleaned, add="+")

    def cleaned(self, event):
        if event.widget is self:
            self.unbind_class(self.wheel_tag, "<MouseWheel>")

    def wheel(self, event):
        if isinstance(event.widget, ttk.Combobox):
            return
        if event.delta:
            self.canvas.yview_scroll(-max(1, abs(event.delta) // 120) * (1 if event.delta > 0 else -1), "units")
            return "break"

    def wire_scroll(self, widget=None):
        widget = self.content if widget is None else widget
        tags = widget.bindtags()
        if self.wheel_tag not in tags:
            widget.bindtags((tags[0], self.wheel_tag, *tags[1:]))
        for child in widget.winfo_children():
            self.wire_scroll(child)

    def label(self, parent, text, *, size=12, bold=False, muted=False, wrap=0, **kwargs):
        return tk.Label(parent, text=text, font=("Helvetica Neue", size, "bold" if bold else "normal"),
                        fg=self.p["muted"] if muted else self.p["ink"],
                        bg=parent.cget("bg"), anchor="w", justify="left", wraplength=wrap, **kwargs)

    def card(self, title, detail=""):
        outer = tk.Frame(self.content, bg=self.p["paper"], highlightbackground=self.p["line"],
                         highlightthickness=1, padx=17, pady=14)
        outer.pack(fill="x", pady=(0, 12))
        self.label(outer, title, size=16, bold=True).pack(anchor="w", pady=(0, 4))
        if detail:
            self.label(outer, detail, muted=True, wrap=460).pack(anchor="w", pady=(0, 8))
        return outer

    def button(self, parent, label, fn, *, primary=False, side="left"):
        b = ttk.Button(parent, text=label, command=fn,
                       style="Primary.GD.TButton" if primary else "GD.TButton")
        b.pack(side=side, padx=(0, 8) if side == "left" else (8, 0), pady=3)
        self.controls.append(b)
        return b

    def field(self, parent, title, var, *, secret=False, readonly=False, choices=None):
        box = tk.Frame(parent, bg=parent.cget("bg"))
        self.label(box, title, size=11, bold=True).pack(anchor="w", pady=(0, 4))
        if choices is not None:
            widget = ttk.Combobox(box, textvariable=var, values=choices, state="readonly",
                                  font=("Helvetica Neue", 12), style="Form.GD.TCombobox")
        else:
            widget = ttk.Entry(box, textvariable=var, font=("Helvetica Neue", 12),
                               show="•" if secret else "", state="readonly" if readonly else "normal", style="Form.GD.TEntry")
        widget.pack(fill="x", ipady=3)
        self.controls.append(widget)
        return box, widget

    def feedback(self, message, error=False):
        self.status.set(message)
        self.status_label.configure(fg="#A43D35" if error else self.p["green"])

    def job(self, message, action, done):
        if self.app.busy:
            return
        self.feedback(message)
        self.app.set_busy(True)
        states = []
        for widget in self.controls:
            if widget.winfo_exists():
                states.append((widget, widget.cget("state")))
                widget.configure(state="disabled")
        results = queue.Queue()
        def worker():
            try:
                os.umask(0o077)
                home = private_directory(self.home)
                with (home / "run.lock").open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    value = action(home)
                results.put((True, value))
            except BlockingIOError:
                results.put((False, "Another Grade Delivery operation is running. Try again when it finishes."))
            except (ValueError, RuntimeError, APIError) as error:
                results.put((False, str(error)))
            except Exception as error:
                results.put((False, "Operation failed: " + type(error).__name__ +
                             ". Check your connection, permissions and configuration."))
        threading.Thread(target=worker, daemon=True).start()
        def poll():
            try:
                ok, value = results.get_nowait()
            except queue.Empty:
                self.after(100, poll)
                return
            self.app.set_busy(False)
            for widget, state in states:
                if widget.winfo_exists():
                    widget.configure(state=state)
            if ok:
                done(value)
            else:
                self.feedback(value, error=True)
        self.after(100, poll)



class SchedulePage(FormPage):
    def __init__(self, parent, app, home):
        from .scheduling import INTERVALS
        super().__init__(parent, app, home, "Scheduled checks",
                         "Choose whether Grade Delivery should check automatically on this Mac.")
        preferences = app.schedule.preferences
        self.enabled = tk.BooleanVar(value=preferences.enabled)
        self.minutes = tk.StringVar(value=str(preferences.minutes))
        self.keep_awake = tk.BooleanVar(value=preferences.keep_awake)
        card = self.card("Local schedule", "Off by default. Checks use the same visible browser and existing email and DPDash settings.")
        toggle = ttk.Checkbutton(card, text="Enable scheduled grade checks", variable=self.enabled)
        toggle.pack(anchor="w", pady=(0, 10))
        self.controls.append(toggle)
        field, _ = self.field(card, "Interval (minutes)", self.minutes, choices=tuple(map(str, INTERVALS)))
        field.pack(fill="x", pady=(0, 8))
        power = self.card("Power adapter", "Optional. Prevent automatic system sleep while Grade Delivery is open and the Mac is plugged in. The display can still turn off. Does not wake a sleeping Mac or override lid closure.")
        check=ttk.Checkbutton(power,text="Keep Mac awake on AC power",variable=self.keep_awake)
        check.pack(anchor="w");self.controls.append(check)
        limits = self.card("When checks run")
        for detail in (
            "Grade Delivery must remain open on an awake Mac. Use the Grade Delivery menu bar icon to hide the window, check manually or quit.",
            "There is no cloud service, login agent or wake-up task. Missed intervals are not replayed.",
            "If a check fails or sign-in is required, automatic checks pause for this session. Run a successful manual check or save the schedule again to resume.",
            "Only enable this if your school and ManageBac permit automated checks at the selected interval. The existing rate-limit cooldown still applies."
        ):
            self.label(limits, detail, muted=True, wrap=460).pack(anchor="w", pady=(0, 9))
        self.button(self.actions, "Save schedule", self.save, primary=True)
        self.button(self.actions, "Back to overview", app.overview, side="right")
        self.wire_scroll()
        self.feedback(app.schedule.summary() if not app.schedule_error else
                      "Saved schedule is invalid. Checks are off until you save valid preferences.", app.schedule_error)

    def save(self):
        from .scheduling import SchedulePreferences
        try:
            candidate = SchedulePreferences(self.enabled.get(), int(self.minutes.get()), self.keep_awake.get())
            if candidate.keep_awake and not self.app.schedule.preferences.keep_awake and not messagebox.askyesno("Keep Mac awake?", "This uses macOS’s temporary AC-only power assertion while Grade Delivery is open and may increase energy use. It never wakes a sleeping Mac.",parent=self):return
            if candidate.enabled:
                load_settings(self.home)
                if candidate != self.app.schedule.preferences and not messagebox.askyesno(
                    "Enable automatic checks?",
                    "Confirm that your school and ManageBac permit scheduled checks at this interval. "
                    "The existing configured email and optional DPDash delivery will run automatically.",
                    parent=self):
                    return
            self.app.save_schedule(candidate)
        except (ValueError, TypeError, OSError):
            self.feedback("Save a valid account configuration first, then select a supported interval.", True)
            return
        self.feedback("Schedule saved. Return to Overview to allow checks to run." if candidate.enabled
                      else "Scheduled checks disabled." + (" Keep-awake is enabled on AC power." if candidate.keep_awake else ""))


class EmailPage(FormPage):
    def __init__(self, parent, app, home):
        super().__init__(parent, app, home, "Configuration", "Manage your school account and email delivery.")
        self.previous = None
        try:
            if (home / "settings.json").exists():
                self.previous = load_settings(home)
        except Exception:
            self.feedback("Your saved settings could not be read. Restore the file before changing configuration.", True)
            return
        prior = self.previous
        defaults = dict(school="", student_name="", smtp_host="", smtp_port="465", smtp_user="",
                        sender="", sender_name="Grade Delivery", recipient="")
        if prior:
            defaults.update({key: str(getattr(prior, key)) for key in defaults})
        self.values = {key: tk.StringVar(value=value) for key, value in defaults.items()}
        self.password = tk.StringVar()
        self.provider = tk.StringVar(value="gmail" if prior and prior.smtp_host.lower() == "smtp.gmail.com" else "custom")
        identity = self.card("ManageBac account", "Your school and exact student profile name. The account is locked once saved to protect your history." if prior
                             else "Use your authorised student account. You will sign in through ManageBac on your first check.")
        self.identity_widgets = []
        for key, title in (("school", "School URL"), ("student_name", "Student profile name")):
            field, widget = self.field(identity, title, self.values[key], readonly=bool(prior))
            field.pack(fill="x", pady=(4, 8))
            self.identity_widgets.append(widget)
        delivery = self.card("Email provider", "Choose Gmail or your own SMTP mail server.")
        provider_row = tk.Frame(delivery, bg=self.p["paper"])
        provider_row.pack(fill="x", pady=(2, 8))
        for label, value in (("Gmail · App Password", "gmail"), ("Custom SMTP", "custom")):
            radio = ttk.Radiobutton(provider_row, text=label, value=value, variable=self.provider,
                                    command=self.provider_changed, style="Form.GD.TRadiobutton")
            radio.pack(side="left", padx=(0, 18))
            self.controls.append(radio)
        self.provider_fields = tk.Frame(delivery, bg=self.p["paper"])
        self.provider_fields.pack(fill="x")
        field, self.sender_widget = self.field(delivery, "Sender email address", self.values["sender"])
        field.pack(fill="x", pady=(4, 8))
        self.smtp_fields = tk.Frame(delivery, bg=self.p["paper"])
        self.smtp_fields.pack(fill="x")
        self.smtp_fields.columnconfigure(0, weight=3)
        self.smtp_fields.columnconfigure(1, weight=1)
        host, _ = self.field(self.smtp_fields, "SMTP hostname", self.values["smtp_host"])
        host.grid(row=0, column=0, sticky="ew", padx=(0, 10), pady=(0, 8))
        port, _ = self.field(self.smtp_fields, "Secure port", self.values["smtp_port"], choices=("465", "587"))
        port.grid(row=0, column=1, sticky="ew", pady=(0, 8))
        user, _ = self.field(self.smtp_fields, "SMTP username", self.values["smtp_user"])
        user.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.password_label = tk.StringVar()
        password_box = tk.Frame(delivery, bg=self.p["paper"])
        password_box.pack(fill="x", pady=(4, 2))
        self.label(password_box, "", size=11, bold=True, textvariable=self.password_label).pack(anchor="w")
        self.password_entry = ttk.Entry(password_box, textvariable=self.password, show="•",
                                        font=("Helvetica Neue", 12), style="Form.GD.TEntry")
        self.password_entry.pack(fill="x", ipady=3, pady=(4, 0))
        self.controls.append(self.password_entry)
        self.label(password_box, "Leave blank to retain the saved password if the mailbox login is unchanged.",
                   size=11, muted=True, wrap=460).pack(anchor="w", pady=(4, 4))
        recipient = self.card("Delivery details")
        for key, title in (("sender_name", "Sender display name"), ("recipient", "Send grades to")):
            field, _ = self.field(recipient, title, self.values[key])
            field.pack(fill="x", pady=(4, 8))
        self.label(recipient, "Test emails contain fictional grades only. Passwords are stored in macOS Keychain.",
                   size=11, muted=True, wrap=460).pack(anchor="w")
        self.button(self.actions, "Save changes", self.save, primary=True)
        self.button(self.actions, "Send test email", self.test)
        self.button(self.actions, "Back to overview", app.overview, side="right")
        self.provider_changed()
        self.wire_scroll()
        self.feedback("Settings loaded. Your saved password is never displayed." if prior else "Complete the fields and save to get started.")

    def provider_changed(self):
        gmail = self.provider.get() == "gmail"
        for child in self.provider_fields.winfo_children():
            child.destroy()
        if gmail:
            self.smtp_fields.pack_forget()
            self.password_label.set("Google App Password")
            self.label(self.provider_fields, "Gmail uses secure port 465. Create an App Password, not your Google account password.",
                       muted=True, wrap=460).pack(anchor="w")
            self.button(self.provider_fields, "Open Google App Passwords",
                        lambda: webbrowser.open("https://myaccount.google.com/apppasswords"))
        else:
            self.smtp_fields.pack(fill="x", before=self.password_entry.master)
            self.password_label.set("SMTP password")
        self.controls = [w for w in self.controls if w.winfo_exists()]
        self.wire_scroll()

    def collect(self):
        values = {key: var.get() for key, var in self.values.items()}
        if self.provider.get() == "custom" and not values["smtp_user"].strip():
            values["smtp_user"] = values["sender"]
        return svc.email_settings(values, self.provider.get(), self.previous)

    def save(self):
        try:
            candidate = self.collect()
        except Exception as exc:
            self.feedback(str(exc) if isinstance(exc, ValueError) else "Check your school URL and email addresses.", True)
            return
        password = self.password.get()
        previous = self.previous
        def saved(value):
            self.previous = value
            self.password.set("")
            for key, var in self.values.items():
                var.set(str(getattr(value, key)))
            for widget in self.identity_widgets:
                widget.configure(state="readonly")
            self.app.refresh()
            self.feedback("Saved. Your password and encryption key are protected by macOS Keychain.")
        self.job("Saving settings…", lambda home: save_settings(home, candidate, password, previous=previous), saved)

    def test(self):
        try:
            if self.previous is None or self.collect() != self.previous or self.password.get():
                self.feedback("Save your email changes before sending a test.", True)
                return
        except Exception:
            self.feedback("Save valid email settings before sending a test.", True)
            return
        self.job("Sending one fictional email to " + self.previous.recipient + "…",
                 svc.test_saved_email, lambda result: self.feedback(result, "uncertain" in result.lower()))


class DPDashPage(FormPage):
    def __init__(self, parent, app, home):
        super().__init__(parent, app, home, "DPDash integration", "Connect your personal gradebook, optionally import upcoming assignments, and manage subject matching.")
        self.config = {}
        self.verified = None
        self.pending_token = None
        self.mapping_controls = {}
        if not (home / "settings.json").exists():
            box = self.card("Set up Grade Delivery first", "Save your student and email settings before connecting DPDash.")
            self.button(box, "Open configuration", app.settings, primary=True)
            return
        connect = self.card("Connection")
        self.connection = self.label(connect, "Loading local connection…", size=14, bold=True)
        self.connection.pack(anchor="w", pady=(3, 8))
        self.label(connect, "In DPDash, open Settings → API & Integrations and create a key with Add grades, Read subjects and Read grades.",
                   muted=True, wrap=460).pack(anchor="w")
        links = tk.Frame(connect, bg=self.p["paper"])
        links.pack(fill="x", pady=(2, 5))
        self.button(links, "Developer instructions", lambda: webbrowser.open(DOCS))
        self.token = tk.StringVar()
        field, _ = self.field(connect, "Personal API key", self.token, secret=True)
        field.pack(fill="x", pady=(3, 7))
        self.label(connect, "Paste a dpd_ key to connect or replace your existing key. Saved keys are never displayed.",
                   size=11, muted=True, wrap=460).pack(anchor="w")
        row = tk.Frame(connect, bg=self.p["paper"])
        row.pack(fill="x", pady=(7, 3))
        self.button(row, "Verify key", self.verify, primary=True)
        self.refresh_button = self.button(row, "Refresh subjects", self.refresh_subjects)
        self.disable_button = self.button(row, "Disconnect", self.disconnect)
        self.confirm_card = self.card("Confirm connection")
        self.confirm_card.pack_forget()
        self.confirm_text = self.label(self.confirm_card, "", wrap=460, bold=True)
        self.confirm_text.pack(anchor="w", pady=(4, 5))
        self.label(self.confirm_card,
                   "Confirming sends a connection marker to DPDash to hide its download recommendation. On your next check, eligible titles, marks and due dates will be synced.",
                   muted=True, wrap=460).pack(anchor="w", pady=(0, 8))
        self.button(self.confirm_card, "Connect & enable sync", self.connect, primary=True)
        self.button(self.confirm_card, "Cancel", self.cancel_verification)
        assignment_card = self.card("Upcoming assignments", "Optional. Import upcoming ManageBac tasks into the DPDash Assignments tab on successful checks. Existing DPDash tasks will never be edited or deleted.")
        self.assignment_state = self.label(assignment_card, "Loading…", bold=True, size=12)
        self.assignment_state.pack(anchor="w", pady=(2, 5))
        self.label(assignment_card, "Requires assignments:read and assignments:write on your connected key. Upcoming, ungraded tasks with a verified due date and matched subject are imported; review their completion status in DPDash.",
                   muted=True, wrap=460).pack(anchor="w", pady=(0, 5))
        self.assignment_button = self.button(assignment_card, "Enable assignment sync", self.toggle_assignments)
        self.assignment_button.configure(state="disabled")
        remote_card = self.card("Phone checks", "Optional. Pair one phone with a one-time code. The app must remain open and your school must permit remote-requested checks. No grade data is sent through the control channel.")
        self.button(remote_card, "Generate pairing code", self.pair_phone)
        self.button(remote_card, "Disable phone checks", self.disable_phone)
        boundaries = self.card("Grade boundaries", "Import a verified subject percentage scale. Preview changes before sending them to DPDash.")
        self.button(boundaries, "Import grade boundaries", lambda: self.app.show_form(BoundaryPage))
        self.mapping_card = self.card("Subject mapping", "Refresh to compare your saved ManageBac subjects with your DPDash subjects.")
        self.mapping_area = tk.Frame(self.mapping_card, bg=self.p["paper"])
        self.mapping_area.pack(fill="x")
        self.button(self.actions, "Back to overview", app.overview, side="right")
        self.wire_scroll()
        self.job("Loading saved connection…", svc.integration_status, self.set_config)

    def set_config(self, config):
        self.config = config
        connected = config.get("enabled", False)
        self.connection.configure(text="Connected · " + config.get("account", "") if connected else "Not connected",
                                  fg=self.p["green"] if connected else self.p["muted"])
        self.refresh_button.configure(state="normal" if connected else "disabled")
        self.disable_button.configure(state="normal" if connected else "disabled")
        assignment_enabled = connected and config.get("assignments_enabled", False)
        self.assignment_state.configure(text="Enabled" if assignment_enabled else "Off",
                                        fg=self.p["green"] if assignment_enabled else self.p["muted"])
        self.assignment_button.configure(text="Disable assignment sync" if assignment_enabled else "Enable assignment sync",
                                         state="normal" if connected else "disabled")
        self.feedback("Connection saved. Refresh subjects to manage mappings." if connected else "Connect whenever you're ready. Email delivery works independently.")

    def cancel_verification(self):
        self.pending_token = None
        self.verified = None
        self.confirm_card.pack_forget()
        self.token.set("")
        self.feedback("Verification cancelled. Existing connection unchanged.")

    def verify(self):
        token = self.token.get().strip()
        if not token:
            self.feedback("Paste your personal DPDash API key first.", True)
            return
        self.cancel_verification()
        def done(result):
            self.pending_token = token
            self.verified = result
            for child in self.mapping_area.winfo_children():
                child.destroy()
            self.mapping_controls = {}
            self.confirm_text.configure(text="Verified DPDash account: " + result["account"])
            self.confirm_card.pack(fill="x", pady=(0, 12), before=self.mapping_card)
            self.feedback("Key verified. Confirm the account to enable grade sync.")
            self.canvas.yview_moveto(1)
        self.job("Verifying API key and permissions…", lambda home: svc.verify_connection(home, token), done)

    def connect(self):
        if not self.pending_token or not self.verified:
            return
        token, verified = self.pending_token, self.verified
        def done(config):
            self.pending_token = None
            self.verified = None
            self.confirm_card.pack_forget()
            self.token.set("")
            self.set_config(config)
            self.render_mapping(verified)
            self.feedback("Connected. Grade sync is enabled; assignment sync is off until you enable it separately.")
        self.job("Saving your verified connection…", lambda home: svc.enable_connection(home, token, verified), done)

    def toggle_assignments(self):
        if not self.config.get("enabled"):
            return
        enable = not self.config.get("assignments_enabled", False)
        if enable and not messagebox.askyesno(
                "Enable assignment sync?",
                "Future manual and enabled scheduled checks will send upcoming assignment titles, subjects, types, due dates and stable task IDs to this DPDash account. Existing DPDash tasks will not be edited or deleted. Continue?",
                parent=self):
            return
        self.cancel_verification()
        account = self.config["account"]
        def done(config):
            self.set_config(config)
            self.feedback("Assignment sync enabled. The next successful check will import eligible tasks." if enable
                          else "Assignment sync disabled. Existing DPDash tasks remain unchanged.")
        self.job("Verifying assignment permissions…" if enable else "Disabling assignment sync…",
                 lambda home: svc.set_assignment_sync(home, account, enable), done)

    def refresh_subjects(self):
        self.cancel_verification()
        self.job("Loading DPDash subjects…", svc.verify_connection, self.render_mapping)

    def disconnect(self):
        if not messagebox.askyesno("Disconnect DPDash?", "Stop future grade and assignment sync? Existing DPDash records and email delivery remain unchanged. You can revoke the key in DPDash.",
                                   parent=self):
            return
        self.cancel_verification()
        def done(config):
            for child in self.mapping_area.winfo_children():
                child.destroy()
            self.mapping_controls = {}
            self.set_config(config)
            self.feedback("Disconnected locally. Existing DPDash records are unchanged. Revoke the old key in DPDash if its connection marker remains.")
        self.job("Disconnecting…", svc.disable_connection, done)

    def pair_phone(self):
        from .remote import pair
        if not self.config.get("enabled"):
            self.feedback("Connect DPDash first.",True);return
        if not messagebox.askyesno("Enable phone-triggered checks?", "Allow the paired device to request normal, noninteractive checks, including your configured email and DPDash sync. Generate a new code to replace the previous pairing. Make sure your school and ManageBac permit this use.",parent=self):return
        def done(code):
            self.app.remote_paused=False
            # Code is never put in logs or settings: show a copyable, transient field.
            win=tk.Toplevel(self);win.title("Pair your phone");win.transient(self.winfo_toplevel());win.resizable(False,False)
            tk.Label(win,text="Open DPDash on your phone and paste this one-time code. It expires in 5 minutes.",wraplength=400,padx=15,pady=12).pack()
            val=tk.StringVar(value=code);entry=ttk.Entry(win,textvariable=val,width=53,state="readonly");entry.pack(padx=15,pady=5)
            def copy():
                self.clipboard_clear();self.clipboard_append(code)
            ttk.Button(win,text="Copy code",command=copy).pack(pady=5)
            ttk.Button(win,text="Done",command=win.destroy).pack(pady=8)
            win.after(300000,lambda:win.destroy() if win.winfo_exists() else None)
            self.feedback("Phone checks enabled. Pair in DPDash and return to Overview.")
        self.job("Generating pairing code…",pair,done)

    def disable_phone(self):
        from .remote import disable
        self.job("Disabling phone checks…",disable,lambda ok:self.feedback("Phone checks disabled." if ok else "Disabled locally. Revoke the key in DPDash to invalidate the remote credential."))

    def render_mapping(self, result):
        for child in self.mapping_area.winfo_children():
            child.destroy()
        self.controls = [w for w in self.controls if w.winfo_exists()]
        subjects = result["subjects"]
        self.mapping_controls = {}
        self.mapping_result = result
        labels = {}
        for subject in subjects:
            text = f"{subject['name']} {subject.get('level') or ''}".strip()
            choice = text
            if choice in labels:
                choice += f" ({subject['id']})"
            labels[choice] = subject["id"]
        self.choices = labels
        if not result["rows"]:
            self.label(self.mapping_area, "No ManageBac subjects saved yet. Run a grade check, then refresh subjects.",
                       muted=True, wrap=460).pack(anchor="w", pady=5)
            self.feedback("DPDash subjects loaded. No local subjects to map yet.")
            return
        for row in sorted(result["rows"], key=lambda r: r["subject"].casefold()):
            name = row["subject"]
            automatic = find_subject(row, subjects, {})
            hint = "Automatic · " + automatic["name"] if automatic else "Automatic · not matched"
            options = [hint, *labels]
            saved = result["mapping"].get(name)
            value = next((label for label, sid in labels.items() if sid == saved), hint)
            if saved and saved not in labels.values():
                self.label(self.mapping_area, "⚠ Saved mapping unavailable for " + name, muted=True, wrap=460).pack(anchor="w")
            var = tk.StringVar(value=value)
            field, _ = self.field(self.mapping_area, name, var, choices=options)
            field.pack(fill="x", pady=(4, 8))
            self.mapping_controls[name] = var
        self.button(self.mapping_area, "Save subject mappings", self.save_mapping, primary=True)
        self.wire_scroll()
        self.feedback("Subject list refreshed. Choose a match where automatic matching is unavailable.")

    def save_mapping(self):
        result = self.mapping_result
        mapping = {name: self.choices[var.get()] for name, var in self.mapping_controls.items()
                   if var.get() in self.choices}
        allowed_ids, names = set(self.choices.values()), set(self.mapping_controls)
        self.job("Saving subject mappings…", lambda home: svc.save_mapping(
            home, result["account"], mapping, allowed_ids, names),
            lambda config: (self.set_config(config), self.feedback("Subject mappings saved. They will be used on your next check.")))

 
class BoundaryPage(FormPage):
    def __init__(self, parent, app, home):
        super().__init__(parent, app, home, "Import grade boundaries", "Copy the complete minimum percentage scale from an authorised source. Existing grades are not edited.")
        self.rows = []
        self.selected = tk.StringVar()
        self.values = tk.StringVar()
        card = self.card("Subject and scale", "Requires Change subjects permission. Enter seven lower thresholds, grades 1 through 7, separated by commas. Do not enter raw marks or guess missing thresholds.")
        field, self.combo = self.field(card, "DPDash subject", self.selected, choices=[])
        field.pack(fill="x", pady=6)
        field, _ = self.field(card, "Minimum percentages (1 → 7)", self.values)
        field.pack(fill="x", pady=6)
        self.preview_button = self.button(self.actions, "Preview import", self.review, primary=True)
        self.button(self.actions, "Back", app.dpdash, side="right")
        self.wire_scroll()
        from .boundaries import subjects
        self.job("Loading subjects…", subjects, self.loaded)

    def loaded(self, rows):
        self.rows = rows
        self.combo.configure(values=[f"{s['name']} · {s.get('level') or ''} [{i+1}]" for i, s in enumerate(rows)])
        if rows:
            self.combo.current(0)
        self.feedback("Select a subject and enter the seven verified thresholds." if rows else "No eligible subjects.")

    def review(self):
        from .boundaries import parse, preview, apply
        i = self.combo.current()
        if i < 0:
            self.feedback("Choose a subject first.", True)
            return
        try:
            values = parse(self.values.get())
        except ValueError as exc:
            self.feedback(str(exc), True)
            return
        selected = self.rows[i]
        def confirm(reviewed):
            lines = [f"Grade {n}: {reviewed['old'][str(n)]:g}% → {reviewed['new'][str(n)]:g}%" for n in range(7, 0, -1)]
            if messagebox.askyesno("Confirm boundary import", reviewed["name"] + " · " + str(reviewed["level"] or "") + "\n\n" + "\n".join(lines) + "\n\nReplace this subject's grade boundaries?", parent=self):
                self.job("Sending reviewed boundaries…", lambda home: apply(home, reviewed), self.feedback)
            else:
                self.feedback("Cancelled. No changes sent.")
        self.job("Reading current boundaries…", lambda home: preview(home, selected, values), confirm)
