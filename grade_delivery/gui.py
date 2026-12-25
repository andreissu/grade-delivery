"""Native desktop front end for manual and optional local scheduled checks."""
from __future__ import annotations
import os, sys, subprocess, threading, queue, fcntl
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from . import __version__
from .config import DEFAULT_HOME, private_directory, load_settings, keychain_get
from .scheduling import CheckSchedule, SchedulePreferences, load_preferences, save_preferences

class Cancelled(Exception): pass

class App:
    def __init__(self, root):
        self.root=root
        self.busy=False
        self.events=queue.Queue()
        self.menu_commands=queue.SimpleQueue()
        self.menu_bar=None
        self.active_command=None
        self.schedule_error=False
        try:
            preferences=load_preferences(DEFAULT_HOME)
        except (OSError, ValueError, TypeError):
            preferences=SchedulePreferences()
            self.schedule_error=True
        self.schedule=CheckSchedule(preferences)
        from .scheduling import PowerAssertion
        self.power=PowerAssertion()
        self.power.set_enabled(preferences.keep_awake)
        self.remote_paused=False
        root.title("Grade Delivery")
        root.geometry("1000x680")
        root.minsize(820,570)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.palette = dict(bg="#F4F3EE", paper="#FFFFFF", ink="#20382F",
                            muted="#66766D", green="#225B45", pale="#E5EFE8",
                            line="#DCE3DC", sidebar="#173A30")
        p=self.palette
        root.configure(bg=p["bg"])
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("GD.TButton",font=("Helvetica Neue",12,"bold"),padding=(13,11),
                        background=p["paper"],foreground=p["ink"],bordercolor=p["line"],relief="flat")
        style.map("GD.TButton",background=[("active",p["pale"]),("disabled",p["bg"])],
                  foreground=[("disabled",p["muted"])])
        style.configure("Primary.GD.TButton",background=p["green"],foreground="white",bordercolor=p["green"])
        style.map("Primary.GD.TButton",background=[("active","#34765B"),("disabled","#9BAFA3")],
                  foreground=[("disabled","white")])
        style.configure("Nav.GD.TButton",background=p["sidebar"],foreground="#EAF2ED",
                        bordercolor=p["sidebar"],anchor="w",padding=(13,13))
        style.map("Nav.GD.TButton",background=[("active","#305648"),("disabled",p["sidebar"])],
                  foreground=[("disabled","#91ADA0")])
        style.configure("GD.Horizontal.TProgressbar",background=p["green"],troughcolor=p["pale"],bordercolor=p["pale"],lightcolor=p["green"],darkcolor=p["green"])
        shell=tk.Frame(root,bg=p["bg"]);shell.pack(fill="both",expand=True)
        self.shell=shell
        self.form_page=None
        nav=tk.Frame(shell,bg=p["sidebar"],width=218);nav.pack(side="left",fill="y");nav.pack_propagate(False)
        try:
            self.brand=tk.PhotoImage(file=str(__import__("pathlib").Path(__file__).with_name("brand.png"))).subsample(2,2)
            tk.Label(nav,image=self.brand,bg=p["sidebar"],borderwidth=0).pack(anchor="w",padx=23,pady=(24,12))
        except tk.TclError:
            tk.Label(nav,text="GD",font=("Helvetica Neue",22,"bold"),bg="#386752",fg="white",padx=12,pady=8).pack(anchor="w",padx=23,pady=(28,15))
        tk.Label(nav,text="Grade Delivery",font=("Helvetica Neue",18,"bold"),bg=p["sidebar"],fg="white").pack(anchor="w",padx=23)
        tk.Label(nav,text="Your private grade inbox.",font=("Helvetica Neue",11),bg=p["sidebar"],fg="#B6CDC0").pack(anchor="w",padx=23,pady=(5,30))
        tk.Label(nav,text="WORKSPACE",font=("Helvetica Neue",10,"bold"),bg=p["sidebar"],fg="#A4BFAF").pack(anchor="w",padx=23,pady=(0,6))
        self.buttons=[]
        for title,callback in [("Overview",self.overview),("Grade history",self.history),("Email review",self.review),("Configuration",self.settings),("Scheduled checks",self.schedule_settings),("DPDash integration",self.dpdash),("Software updates",self.open_updater)]:
            b=ttk.Button(nav,text=title,command=callback,style="Nav.GD.TButton")
            b.pack(fill="x",padx=10,pady=2);self.buttons.append(b)
        tk.Label(nav,text="PRIVATE BY DESIGN",font=("Helvetica Neue",10,"bold"),bg=p["sidebar"],fg="#B6CDC0").pack(side="bottom",anchor="w",padx=23,pady=(0,23))
        tk.Label(nav,text=f"macOS  /  v{__version__}",font=("Helvetica Neue",11),bg=p["sidebar"],fg="#EAF2ED").pack(side="bottom",anchor="w",padx=23,pady=(0,7))
        body=tk.Frame(shell,bg=p["bg"],padx=30,pady=25);body.pack(side="left",fill="both",expand=True)
        self.body=body
        tk.Label(body,text="YOUR WORKSPACE",font=("Helvetica Neue",10,"bold"),bg=p["bg"],fg=p["green"]).pack(anchor="w")
        self.heading=tk.StringVar(value="Overview")
        tk.Label(body,textvariable=self.heading,font=("Helvetica Neue",30,"bold"),bg=p["bg"],fg=p["ink"]).pack(anchor="w",pady=(4,4))
        self.state=tk.StringVar()
        tk.Label(body,textvariable=self.state,font=("Helvetica Neue",12),bg=p["bg"],fg=p["muted"],anchor="w",wraplength=550,justify="left").pack(fill="x",pady=(0,20))
        hero=tk.Frame(body,bg=p["paper"],highlightbackground=p["line"],highlightthickness=1,padx=19,pady=17);hero.pack(fill="x",pady=(0,15))
        tk.Label(hero,text="Check for new grades",font=("Helvetica Neue",17,"bold"),bg=p["paper"],fg=p["ink"]).pack(anchor="w")
        tk.Label(hero,text="Check now or enable local scheduled checks. Updates go to your inbox and DPDash if connected.",font=("Helvetica Neue",11),bg=p["paper"],fg=p["muted"],wraplength=520,justify="left").pack(anchor="w",pady=(5,13))
        bar=tk.Frame(hero,bg=p["paper"]);bar.pack(fill="x")
        for title,command,sty in [("Check grades","check","Primary.GD.TButton"),("Send test email","test-email","GD.TButton")]:
            b=ttk.Button(bar,text=title,command=lambda cmd=command:self.run(cmd),style=sty)
            b.pack(side="left",padx=(0,9));self.buttons.append(b)
        self.activity=tk.StringVar(value="Ready")
        status=tk.Frame(body,bg=p["bg"]);status.pack(fill="x",pady=(0,9))
        self.section=tk.StringVar(value="Activity")
        tk.Label(status,textvariable=self.section,font=("Helvetica Neue",15,"bold"),bg=p["bg"],fg=p["ink"]).pack(side="left")
        tk.Label(status,textvariable=self.activity,font=("Helvetica Neue",11,"bold"),bg=p["bg"],fg=p["green"]).pack(side="right")
        self.progress=ttk.Progressbar(body,mode="indeterminate",style="GD.Horizontal.TProgressbar")
        pane=tk.Frame(body,bg=p["paper"],highlightbackground=p["line"],highlightthickness=1);pane.pack(fill="both",expand=True)
        self.output=tk.Text(pane,wrap="word",font=("Helvetica Neue",12),padx=16,pady=15,state="disabled",
                            bg=p["paper"],fg=p["ink"],borderwidth=0,highlightthickness=0,spacing3=5,
                            selectbackground=p["pale"],selectforeground=p["ink"])
        self.output.tag_configure("heading",font=("Helvetica Neue",13,"bold"),foreground=p["green"],spacing1=8)
        self.output.tag_configure("error",foreground="#A43D35")
        self.output.tag_configure("muted",foreground=p["muted"])
        scroll=ttk.Scrollbar(pane,command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        self.output.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        self.schedule_status=tk.StringVar()
        tk.Label(body,textvariable=self.schedule_status,font=("Helvetica Neue",10),bg=p["bg"],fg=p["muted"],wraplength=530,justify="left").pack(anchor="w",pady=(12,0))
        self.refresh()
        self.overview()
        root.after(100,self.poll)
        self.schedule_tick()
        root.after(3000,self.remote_tick)
    def install_menu_bar(self):
        from .menu_bar import MenuBar
        try:
            self.menu_bar=MenuBar(self.menu_commands)
            self.root.createcommand("::tk::mac::ReopenApplication", self.show_window)
            self.update_menu()
        except Exception:
            # The desktop and CLI still work if the optional native surface cannot load.
            if self.menu_bar:
                self.menu_bar.close()
                self.menu_bar=None
            self.append("Menu bar unavailable. Reinstall using the current installer to repair dependencies.\n")

    def update_menu(self):
        if self.menu_bar:
            self.menu_bar.update(busy=self.busy, form_open=self.form_page is not None,
                                 status="Checking grades…" if self.active_command=="check" else
                                 "Working…" if self.busy else "Ready")

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        if self.menu_bar:
            self.menu_bar.activate()

    def hide_window(self):
        if self.menu_bar and not self.busy:
            self.root.withdraw()

    def menu_check(self):
        self.show_window()
        # Never discard an open settings form (including unsaved secrets).
        if not self.busy and self.form_page is None:
            self.run("check")

    def schedule_settings(self):
        from .settings_ui import SchedulePage
        self.show_form(SchedulePage)

    def save_schedule(self, preferences):
        save_preferences(DEFAULT_HOME, preferences)
        self.schedule.configure(preferences)
        self.power.set_enabled(preferences.keep_awake)
        self.schedule_error=False
        self.update_schedule_status()

    def update_schedule_status(self):
        self.schedule_status.set("Scheduled checks off • invalid saved preferences; reopen Scheduled checks"
                                 if self.schedule_error else self.schedule.summary())

    def schedule_tick(self):
        # Defer while a form or check is active; never interrupt an unsaved form.
        if self.schedule.due() and not self.busy and self.form_page is None:
            if (DEFAULT_HOME/"settings.json").is_file():
                self.run("check", scheduled=True)
            else:
                self.schedule.finished(False)
        self.update_schedule_status()
        self.root.after(1000,self.schedule_tick)

    def remote_tick(self):
        # Poll only while explicitly paired, idle, and no unsaved form is open.
        # The same local lock and noninteractive collector are retained.
        if not self.busy and self.form_page is None and not self.remote_paused and (DEFAULT_HOME/"remote-enabled").is_file():
            self.set_busy(True)
            def poll_remote():
                from .remote import claim
                from .dpdash import APIError
                try:
                    self.events.put(("remote", claim(DEFAULT_HOME)))
                except APIError as exc:
                    self.events.put(("remote_error", exc.status in (401,403,404)))
                except Exception:
                    self.events.put(("remote_error", False))
            threading.Thread(target=poll_remote,daemon=True).start()
        self.root.after(30000,self.remote_tick)

    def open_updater(self):
        from pathlib import Path
        path=Path.home()/"Applications"/"Update Grade Delivery.app"
        if not (path/"Contents"/"Info.plist").is_file():
            messagebox.showwarning("Updater not installed","Download the current official release and open Install Grade Delivery.app.",parent=self.root)
            return
        subprocess.Popen(["/usr/bin/open",str(path)])
    def show_workspace(self):
        if self.form_page is not None:
            self.form_page.destroy()
            self.form_page=None
        if not self.body.winfo_manager():
            self.body.pack(side="left",fill="both",expand=True)
        self.update_menu()

    def show_form(self, page):
        if self.busy:return
        if self.form_page is not None:
            self.form_page.destroy()
        self.body.pack_forget()
        self.form_page=page(self.shell,self,DEFAULT_HOME)
        self.form_page.pack(side="left",fill="both",expand=True)
        self.update_menu()

    def overview(self):
        if self.busy:return
        self.show_workspace()
        self.heading.set("Overview")
        self.section.set("Activity")
        self.clear()
        self.append("Welcome to Grade Delivery.\n")
        self.append("Check grades to retrieve your latest assessments, or send a fictional test email to verify delivery.\n")
        self.append("Your credentials stay on this Mac. Optional DPDash sync sends grades only when you connect it.\n")
    def clear(self):
        self.output.configure(state="normal");self.output.delete("1.0","end");self.output.configure(state="disabled")
    def refresh(self):
        try:
            s=load_settings(DEFAULT_HOME)
            self.state.set("Configured • "+s.school+" • "+s.sender)
        except Exception:
            self.state.set("Setup required • choose Configuration")
    def append(self,text):
        tag = "error" if any(word in text.lower() for word in ("failed:", "stopped.", "check stopped:")) else "heading" if text.startswith(("Retrieved ", "No changes", "Baseline established", "Recorded changes", "Stored grades", "SMTP accepted")) else None
        self.output.configure(state="normal")
        self.output.insert("end",text,tag or ())
        self.output.see("end");self.output.configure(state="disabled")
    def set_busy(self,busy):
        self.busy=busy
        if busy:
            self.activity.set("Working…")
            self.progress.pack(fill="x",before=self.output.master,pady=(0,8))
            self.progress.start(12)
        else:
            self.progress.stop();self.progress.pack_forget();self.activity.set("Ready")
        for button in self.buttons: button.configure(state="disabled" if busy else "normal")
        self.update_menu()
    def close(self):
        if self.busy:
            self.show_window()
            messagebox.showinfo("Operation running","Finish the current operation before closing Grade Delivery.",parent=self.root)
            return False
        else:
            if self.menu_bar:
                self.menu_bar.close()
                self.menu_bar=None
            self.power.set_enabled(False)
            self.root.destroy()
            return True
    def run(self,command, *, scheduled=False, remote_id=None):
        if self.busy:return
        if not (DEFAULT_HOME/"settings.json").exists():
            if scheduled:
                self.schedule.finished(False)
            else:
                self.settings()
            return
        if scheduled and (command!="check" or not self.schedule.due() or self.form_page is not None):
            return
        if remote_id is not None and (command!="check" or self.form_page is not None or not (DEFAULT_HOME/"remote-enabled").is_file()):
            return
        self.active_command=command
        if command=="check":
            self.schedule.started()
        self.show_workspace()
        self.heading.set("Overview");self.section.set("Check results" if command=="check" else "Email test");self.clear()
        self.set_busy(True)
        self.update_schedule_status()
        self.append("\n"+("Phone-requested check…" if remote_id else "Scheduled check…" if scheduled else "Checking grades…" if command=="check" else "Sending fictional test email…")+"\n")
        def worker():
            try:
                args=[sys.executable,"-u","-m","grade_delivery"]
                if scheduled or remote_id:args.append("--scheduled")
                args.append(command)
                p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,stdin=subprocess.DEVNULL)
                with p.stdout:
                    for line in p.stdout:self.events.put(("line",line))
                result=p.wait()
                if remote_id:
                    from .remote import finish
                    try:finish(DEFAULT_HOME,remote_id,result==0)
                    except Exception:self.events.put(("line","Remote completion could not be reported; the request will expire.\n"))
                self.events.put(("done",result))
            except Exception as e:
                self.events.put(("line","Operation failed: "+type(e).__name__+"\n"));self.events.put(("done",1))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=="line":self.append(value)
                elif kind in ("remote","remote_error"):
                    self.set_busy(False)
                    if kind=="remote" and value:
                        self.run("check",remote_id=value)
                    elif kind=="remote_error" and value:
                        self.remote_paused=True
                else:
                    self.append("\n"+("Finished." if value==0 else "Stopped. Review the message above.")+"\n")
                    if self.active_command=="check":
                        self.remote_paused=value!=0
                        self.schedule.finished(value==0)
                        self.update_schedule_status()
                        if self.schedule.paused:
                            self.append("Scheduled checks paused. Complete a manual check or save the schedule again to resume.\n")
                    self.active_command=None
                    self.set_busy(False)
        except queue.Empty:pass
        # Drain native actions only from the ordinary Tk event loop.
        if not self.poll_menu_commands():
            self.root.after(100,self.poll)

    def poll_menu_commands(self):
        while True:
            try:
                action=self.menu_commands.get_nowait()
            except queue.Empty:
                return False
            if action=="check":
                self.menu_check()
            elif action=="show":
                self.show_window()
            elif action=="hide":
                self.hide_window()
            elif action=="quit" and self.close():
                return True
    def locked(self,action):
        if self.busy:return
        os.umask(0o077)
        self.set_busy(True)
        try:
            home=private_directory(DEFAULT_HOME)
            with (home/"run.lock").open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                return action(home)
        except Cancelled:self.append("Cancelled.\n")
        except BlockingIOError:messagebox.showwarning("Busy","Another Grade Delivery operation is running.",parent=self.root)
        except Exception as e:messagebox.showerror("Operation stopped",type(e).__name__+": check configuration, Keychain and local data permissions.",parent=self.root)
        finally:self.set_busy(False)
    def settings(self):
        from .settings_ui import EmailPage
        self.show_form(EmailPage)
    def dpdash(self):
        from .settings_ui import DPDashPage
        self.show_form(DPDashPage)
    def review(self):
        if self.busy:return
        self.show_workspace()
        self.heading.set("Email review");self.section.set("Delivery records");self.clear()
        def action(home):
            from .store import Store
            s=load_settings(home);key=keychain_get(s.installation_id,"data-key")
            with Store(home/"state.sqlite",key,s.school,s.student_name) as store:
                items=store.review_items()
                if not items:self.append("No messages need review.\n");return
                self.append("\nMessages requiring review:\n")
                for mid,when,status in items:self.append(f"{mid} | {status}\n")
                mid=simpledialog.askstring("Review delivery","Verify inbox/provider records against Message-ID first. Enter the message ID to resolve.",parent=self.root)
                if not mid:return
                if mid not in {x[0] for x in items}:raise ValueError("Unknown ID")
                decision=simpledialog.askstring("Review delivery","Type DELIVERED or CONFIRMED-NOT-DELIVERED",parent=self.root)
                if decision not in ("DELIVERED","CONFIRMED-NOT-DELIVERED"):return
                store.resolve(mid,decision=="DELIVERED");self.append("Review saved. Any approved retry occurs on a later check.\n")
        self.locked(action)
    def history(self):
        if self.busy:return
        self.show_workspace()
        self.heading.set("Grade history");self.section.set("Saved assessments");self.clear()
        def action(home):
            from .store import Store
            from .mailer import result
            s=load_settings(home);key=keychain_get(s.installation_id,"data-key")
            with Store(home/"state.sqlite",key,s.school,s.student_name) as store:
                self.append("\nStored grades:\n")
                # Use the store's encrypted payload decoder, not raw database output.
                for row in store.db.execute("SELECT v FROM tasks ORDER BY id"):
                    item=store.unpack(row[0])
                    self.append(f"{item['subject']} | {item['title']} | {result(item)}\n")
                self.append("\nRecorded changes:\n")
                from datetime import datetime
                for when,payload in store.db.execute("SELECT t,v FROM history ORDER BY t DESC,rowid DESC"):
                    label,old,item=store.unpack(payload)
                    self.append(f"{datetime.fromtimestamp(when).astimezone():%Y-%m-%d %H:%M} | {label} | {item['title']} | {result(item)}\n")
        self.locked(action)

def main():
    if sys.platform!="darwin":raise SystemExit("macOS required.")
    if sys.argv[1:] == ["--diagnose-menu-bar"]:
        return diagnose_menu_bar()
    from .macos_name import APPLICATION_NAME, set_application_name, install_application_menu
    set_application_name()
    root = tk.Tk(className=APPLICATION_NAME)
    app = App(root)
    install_application_menu(root, app.close, "Grade Delivery")
    # Register after Tk has mapped its initial native window.
    root.after_idle(app.install_menu_bar)
    root.mainloop()

def diagnose_menu_bar():
    """Exercise the real GUI startup with fictional, isolated settings.

    No collection, email, Keychain access or grade history is involved.
    """
    import json
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from AppKit import NSRunningApplication
    from Foundation import NSBundle
    from .macos_name import APPLICATION_NAME, set_application_name, install_application_menu
    global DEFAULT_HOME
    previous_home = DEFAULT_HOME
    with TemporaryDirectory() as temp:
        DEFAULT_HOME = Path(temp)
        try:
            set_application_name()
            root = tk.Tk(className=APPLICATION_NAME)
            app = App(root)
            install_application_menu(root, app.close, "Grade Delivery")
            root.after_idle(app.install_menu_bar)

            # Replace only the grade collection entry point with a fictional
            # recorder. Native Cocoa menu dispatch and real Tk window
            # show/hide/quit behaviour are still exercised.
            checks = []
            app.run = lambda command: checks.append(command)
            result = {"bundle": NSBundle.mainBundle().bundleIdentifier(),
                      "running_bundle": NSRunningApplication.currentApplication().bundleIdentifier(),
                      "item_created": False, "item_visible": False,
                      "button_window": False, "hide": False, "show": False,
                      "check": False, "quit": False}

            def dispatch(item):
                menu = app.menu_bar.menu
                menu.performActionForItemAtIndex_(menu.indexOfItem_(item))

            def test_hide():
                menu = app.menu_bar
                if menu is None:
                    original_close()
                    return
                result.update(item_created=True, item_visible=bool(menu.item.isVisible()),
                              button_window=menu.item.button().window() is not None)
                dispatch(menu.hide)
                root.after(350, test_show)

            def test_show():
                result["hide"] = root.state() == "withdrawn"
                dispatch(app.menu_bar.show)
                root.after(350, test_check)

            def test_check():
                result["show"] = root.state() == "normal"
                dispatch(app.menu_bar.check)
                root.after(350, test_quit)

            def test_quit():
                result["check"] = checks == ["check"]
                dispatch(app.menu_bar.quit)
                # If the native Quit action fails, terminate with a failed test.
                root.after(1500, fallback_quit)

            # A normal Tk-side close triggered by the queued native Quit must
            # be distinguishable from the diagnostic timeout fallback.
            original_close = app.close

            def observe_close():
                result["quit"] = True
                return original_close()

            app.close = observe_close
            # The fallback calls the original close, not the observed action.
            def fallback_quit():
                original_close()

            root.after(1600, test_hide)
            root.mainloop()
            print(json.dumps(result), flush=True)
        finally:
            DEFAULT_HOME = previous_home

if __name__=="__main__":main()

