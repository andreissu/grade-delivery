"""Small native Tk desktop front end; operations remain on demand."""
from __future__ import annotations
import os, sys, subprocess, threading, queue, fcntl
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from . import __version__
from .config import DEFAULT_HOME, private_directory, configure, load_settings, keychain_get

class Cancelled(Exception): pass

class App:
    def __init__(self, root):
        self.root=root
        self.busy=False
        self.events=queue.Queue()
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
        for title,callback in [("Overview",self.overview),("Grade history",self.history),("Email review",self.review),("Configuration",self.settings),("DPDash integration",self.dpdash),("Software updates",self.open_updater)]:
            b=ttk.Button(nav,text=title,command=callback,style="Nav.GD.TButton")
            b.pack(fill="x",padx=10,pady=2);self.buttons.append(b)
        tk.Label(nav,text="PRIVATE BY DESIGN",font=("Helvetica Neue",10,"bold"),bg=p["sidebar"],fg="#B6CDC0").pack(side="bottom",anchor="w",padx=23,pady=(0,23))
        tk.Label(nav,text=f"macOS  /  v{__version__}",font=("Helvetica Neue",11),bg=p["sidebar"],fg="#EAF2ED").pack(side="bottom",anchor="w",padx=23,pady=(0,7))
        body=tk.Frame(shell,bg=p["bg"],padx=30,pady=25);body.pack(side="left",fill="both",expand=True)
        tk.Label(body,text="YOUR WORKSPACE",font=("Helvetica Neue",10,"bold"),bg=p["bg"],fg=p["green"]).pack(anchor="w")
        self.heading=tk.StringVar(value="Overview")
        tk.Label(body,textvariable=self.heading,font=("Helvetica Neue",30,"bold"),bg=p["bg"],fg=p["ink"]).pack(anchor="w",pady=(4,4))
        self.state=tk.StringVar()
        tk.Label(body,textvariable=self.state,font=("Helvetica Neue",12),bg=p["bg"],fg=p["muted"],anchor="w",wraplength=550,justify="left").pack(fill="x",pady=(0,20))
        hero=tk.Frame(body,bg=p["paper"],highlightbackground=p["line"],highlightthickness=1,padx=19,pady=17);hero.pack(fill="x",pady=(0,15))
        tk.Label(hero,text="Check for new grades",font=("Helvetica Neue",17,"bold"),bg=p["paper"],fg=p["ink"]).pack(anchor="w")
        tk.Label(hero,text="One check, only when you choose. Updates go to your inbox and DPDash if connected.",font=("Helvetica Neue",11),bg=p["paper"],fg=p["muted"],wraplength=520,justify="left").pack(anchor="w",pady=(5,13))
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
        tk.Label(body,text="Local storage  •  No background checks  •  Your own email provider",font=("Helvetica Neue",10),bg=p["bg"],fg=p["muted"]).pack(anchor="w",pady=(12,0))
        self.refresh()
        self.overview()
        root.after(100,self.poll)
    def open_updater(self):
        from pathlib import Path
        path=Path.home()/"Applications"/"Update Grade Delivery.app"
        if not (path/"Contents"/"Info.plist").is_file():
            messagebox.showwarning("Updater not installed","Download the current official release and open Install Grade Delivery.app.",parent=self.root)
            return
        subprocess.Popen(["/usr/bin/open",str(path)])
    def overview(self):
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
    def close(self):
        if self.busy:
            messagebox.showinfo("Operation running","Finish the current operation before closing Grade Delivery.",parent=self.root)
        else:self.root.destroy()
    def run(self,command):
        if self.busy:return
        if not (DEFAULT_HOME/"settings.json").exists():
            self.settings()
            if not (DEFAULT_HOME/"settings.json").exists():return
        self.heading.set("Overview");self.section.set("Check results" if command=="check" else "Email test");self.clear()
        self.set_busy(True);self.append("\n"+("Checking grades…" if command=="check" else "Sending fictional test email…")+"\n")
        def worker():
            try:
                p=subprocess.Popen([sys.executable,"-u","-m","grade_delivery",command],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,stdin=subprocess.DEVNULL)
                with p.stdout:
                    for line in p.stdout:self.events.put(("line",line))
                self.events.put(("done",p.wait()))
            except Exception as e:
                self.events.put(("line","Operation failed: "+type(e).__name__+"\n"));self.events.put(("done",1))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=="line":self.append(value)
                else:self.append("\n"+("Finished." if value==0 else "Stopped. Review the message above.")+"\n");self.set_busy(False)
        except queue.Empty:pass
        self.root.after(100,self.poll)
    def locked(self,action):
        if self.busy:return
        os.umask(0o077)
        try:
            home=private_directory(DEFAULT_HOME)
            with (home/"run.lock").open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                return action(home)
        except Cancelled:self.append("Cancelled.\n")
        except BlockingIOError:messagebox.showwarning("Busy","Another Grade Delivery operation is running.",parent=self.root)
        except Exception as e:messagebox.showerror("Operation stopped",type(e).__name__+": check configuration, Keychain and local data permissions.",parent=self.root)
    def settings(self):
        self.heading.set("Configuration");self.section.set("Setup activity");self.clear()
        def prompt(label,default=""):
            if label=="Choose 1 or 2":label="Email provider: 1 = Custom SMTP; 2 = Gmail"
            v=simpledialog.askstring("Configuration",label,initialvalue=default,parent=self.root)
            if v is None:raise Cancelled()
            return v.strip() or default
        def secret(label):
            v=simpledialog.askstring("Email password",label,show="•",parent=self.root)
            if v is None:raise Cancelled()
            return v
        def action(home):
            configure(home,prompt=prompt,secret=secret,notify=lambda s:self.append(s+"\n"))
            self.refresh()
        self.locked(action)
    def dpdash(self):
        self.heading.set("DPDash integration");self.section.set("Connection settings");self.clear()
        if not (DEFAULT_HOME/"settings.json").exists():
            self.append("Configure Grade Delivery first.\n");return
        def action(home):
            from .store import Store, graded
            from .config import keychain_save
            from .dpdash import Client, APIError, DOCS, find_subject
            s=load_settings(home);key=keychain_get(s.installation_id,"data-key")
            with Store(home/"state.sqlite",key,s.school,s.student_name) as store:
                config=store.get("dpdash",{}) or {}
                enabled=config.get("enabled",False)
                self.append("Connected to "+config["account"]+"\n" if enabled else "Not connected. Email checks still work.\n")
                self.append("Create your own key in DPDash → Settings → API & Integrations. Enable Add grades, Read subjects and Read grades.\n"+DOCS+"\n")
                choice=simpledialog.askstring("DPDash integration",
                    "1 — Connect / replace API key\n2 — Map unmatched subjects\n3 — Disable integration\n\nEnter a number (Cancel to leave unchanged).",
                    initialvalue="2" if enabled else "1",parent=self.root)
                if choice=="3":
                    with store.db: store.put("dpdash",dict(config,enabled=False))
                    self.append("DPDash disabled. Revoke the key in DPDash Settings if no longer needed.\n")
                    return
                try:
                    if choice=="1":
                        import webbrowser
                        if messagebox.askyesno("Create API key","Open the DPDash developer instructions?",parent=self.root):
                            webbrowser.open(DOCS)
                        token=simpledialog.askstring("DPDash API key","Paste your personal dpd_ key (not your PIN).",show="•",parent=self.root)
                        if not token:return
                        token=token.strip()
                        client=Client(token);account=client.account()
                        subjects=client.subjects()
                        if not messagebox.askyesno("Connect DPDash",
                            f"Send your ManageBac assessment titles, marks and due dates to DPDash account {account}? The first check also imports historical grades. Existing emails are unchanged.",
                            parent=self.root):return
                        keychain_save(s.installation_id,"dpdash-api-key",token)
                        config=dict(enabled=True,account=account,mapping=config.get("mapping",{}) if config.get("account")==account else {})
                        with store.db:store.put("dpdash",config)
                        self.append("Connected. Run Check grades for the first import.\n")
                    elif choice=="2" and enabled:
                        client=Client(keychain_get(s.installation_id,"dpdash-api-key"))
                        if client.account()!=config["account"]:raise APIError("Account mismatch; reconnect.")
                        subjects=client.subjects()
                    else:return
                    mapping=dict(config.get("mapping",{}))
                    rows=[store.unpack(v) for (v,) in store.db.execute("SELECT v FROM tasks")]
                    unique={r["subject"]:r for r in rows if graded(r)}
                    offered="\n".join(f"{x['id']} — {x['name']} {x.get('level','')}" for x in subjects)
                    for name,row in sorted(unique.items()):
                        match=find_subject(row,subjects,mapping)
                        if match and choice=="1":continue
                        value=simpledialog.askstring("Match DPDash subject",
                            f"ManageBac: {name}\nEnter the matching DPDash subject ID, or leave blank to skip.\n\n{offered}",
                            initialvalue=match["id"] if match else "",parent=self.root)
                        if value is None:break
                        value=value.strip()
                        if value in {x["id"] for x in subjects}:mapping[name]=value
                        elif value:self.append("Invalid subject ID; mapping unchanged.\n")
                    with store.db:store.put("dpdash",dict(config,mapping=mapping))
                    self.append("Subject mapping saved. Unmatched subjects will be reported during checks.\n")
                except APIError as exc:
                    messagebox.showerror("DPDash connection",str(exc),parent=self.root)
        self.locked(action)
    def review(self):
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
                store.resolve(mid,decision=="DELIVERED");self.append("Review saved. Any approved retry occurs on a later manual check.\n")
        self.locked(action)
    def history(self):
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
    from .macos_name import APPLICATION_NAME, set_application_name, install_application_menu
    set_application_name()
    root = tk.Tk(className=APPLICATION_NAME)
    app = App(root)
    install_application_menu(root, app.close, "Grade Delivery")
    root.mainloop()

if __name__=="__main__":main()

