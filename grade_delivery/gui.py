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
        root.geometry("780x570")
        root.minsize(630,430)
        root.protocol("WM_DELETE_WINDOW", self.close)
        body=ttk.Frame(root,padding=24)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text="Grade Delivery",font=("TkDefaultFont",25,"bold")).pack(anchor="w")
        ttk.Label(body,text="Your grades. Your device. Your inbox.").pack(anchor="w",pady=(0,18))
        self.state=tk.StringVar()
        ttk.Label(body,textvariable=self.state).pack(anchor="w",pady=(0,10))
        bar=ttk.Frame(body)
        bar.pack(fill="x",pady=(0,12))
        self.buttons=[]
        for title,callback in [("Check grades",lambda:self.run("check")),("Test email",lambda:self.run("test-email")),("Configuration",self.settings),("Review email",self.review),("Grade history",self.history)]:
            b=ttk.Button(bar,text=title,command=callback)
            b.pack(side="left",padx=(0,5))
            self.buttons.append(b)
        pane=ttk.Frame(body);pane.pack(fill="both",expand=True)
        self.output=tk.Text(pane,wrap="word",font=("TkDefaultFont",13),padx=12,pady=12,state="disabled")
        scroll=ttk.Scrollbar(pane,command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        self.output.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        ttk.Label(body,text=f"v{__version__}  •  Local only  •  No scheduled checks").pack(anchor="w",pady=(12,0))
        self.refresh()
        self.append("Ready. Configure your account if this is your first installation.\n")
        root.after(100,self.poll)
    def refresh(self):
        try:
            s=load_settings(DEFAULT_HOME)
            self.state.set("Configured • "+s.school+" • "+s.sender)
        except Exception:
            self.state.set("Setup required • choose Configuration")
    def append(self,text):
        self.output.configure(state="normal");self.output.insert("end",text);self.output.see("end");self.output.configure(state="disabled")
    def set_busy(self,busy):
        self.busy=busy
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
    def review(self):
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
    root=tk.Tk();App(root);root.mainloop()

if __name__=="__main__":main()
