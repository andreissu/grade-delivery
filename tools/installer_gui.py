"""Finder installer UI; runs the local package after explicit confirmation."""
import os, subprocess, threading, queue
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
ROOT=Path(__file__).resolve().parent
APPS=Path.home()/"Applications"
class Installer:
    def __init__(self,root):
        self.root=root;self.busy=False;self.events=queue.Queue()
        root.title("Install Grade Delivery");root.geometry("600x420")
        root.protocol("WM_DELETE_WINDOW",self.close)
        body=ttk.Frame(root,padding=24);body.pack(fill="both",expand=True)
        ttk.Label(body,text="Grade Delivery",font=("Helvetica Neue",25,"bold")).pack(anchor="w")
        self.existing=(APPS/"Grade Delivery.app").exists()
        ttk.Label(body,text=("Update your existing installation." if self.existing else "Install your private grade inbox.")+" Your saved data stays on this Mac.",wraplength=530).pack(anchor="w",pady=12)
        self.log=tk.Text(body,height=10,wrap="word",state="disabled");self.log.pack(fill="both",expand=True)
        self.bar=ttk.Progressbar(body,mode="indeterminate");self.bar.pack(fill="x",pady=12)
        self.button=ttk.Button(body,text="Update" if self.existing else "Install",command=self.start);self.button.pack(side="right")
        root.after(100,self.poll)
    def close(self):
        if not self.busy:self.root.destroy()
        else:messagebox.showinfo("Installation running","Please finish the installation before closing.",parent=self.root)
    def start(self):
        if self.busy:return
        if not messagebox.askokcancel("Install Grade Delivery","Quit Grade Delivery if it is open. Install the app and separate updater in your home Applications folder?",parent=self.root):return
        self.busy=True;self.button.configure(state="disabled");self.bar.start(12)
        def worker():
            try:
                p=subprocess.Popen(["/bin/bash",str(ROOT/"install.sh"),"--no-open"],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=os.environ.copy())
                with p.stdout:
                    for line in p.stdout:self.events.put(("line",line))
                code=p.wait()
                ok=code==0 and all((APPS/name/"Contents/Info.plist").is_file() for name in ("Grade Delivery.app","Update Grade Delivery.app"))
                self.events.put(("done",ok))
            except Exception as e:self.events.put(("line",str(e)+"\n"));self.events.put(("done",False))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                k,v=self.events.get_nowait()
                if k=="line":
                    self.log.configure(state="normal");self.log.insert("end",v);self.log.see("end");self.log.configure(state="disabled")
                else:
                    self.busy=False;self.bar.stop();self.button.configure(state="normal")
                    if v:
                        self.button.configure(text="Open Grade Delivery",command=lambda:subprocess.Popen(["/usr/bin/open",str(APPS/"Grade Delivery.app")]))
                        messagebox.showinfo("Installation complete","Grade Delivery and Update Grade Delivery are installed. Click Open Grade Delivery to begin.",parent=self.root)
                    else:messagebox.showerror("Installation stopped","Review the installer output. Your existing private data was not removed.",parent=self.root)
        except queue.Empty:pass
        self.root.after(100,self.poll)
if __name__=="__main__":
    from grade_delivery.macos_name import set_application_name
    set_application_name("Install Grade Delivery")
    root=tk.Tk(className="Install Grade Delivery");Installer(root);root.mainloop()
