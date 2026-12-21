"""Standalone, user-initiated updater for the official public release assets."""
from __future__ import annotations
import ast
import hashlib
import json
import os
import plistlib
import re
import stat
import subprocess
import tempfile
import threading
import queue
import urllib.request
import urllib.parse
import zipfile
from pathlib import Path, PurePosixPath

REPOSITORY = "andreissu/grade-delivery"
RELEASES = "https://api.github.com/repos/" + REPOSITORY + "/releases?per_page=100"
APP = Path.home() / "Applications" / "Grade Delivery.app"
LIMIT = 25 * 1024 * 1024
EXTRACT_LIMIT = 100 * 1024 * 1024

def version(value):
    match = re.fullmatch(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value)
    if not match:
        raise ValueError("Unsupported version")
    return tuple(map(int, match.groups()))

def installed_version(app=APP):
    with (app / "Contents" / "Info.plist").open("rb") as f:
        info = plistlib.load(f)
    if info.get("CFBundleIdentifier") != "org.grade-delivery.desktop":
        raise ValueError("Unrecognised installed application")
    current = info["CFBundleShortVersionString"]
    version(current)
    return current

def choose_release(releases, current, previews=False):
    candidates = []
    for release in releases:
        if release.get("draft") or (release.get("prerelease") and not previews):
            continue
        tag = release.get("tag_name", "")
        try:
            if version(tag) <= version(current) or not tag.startswith("v"):
                continue
        except ValueError:
            continue
        name = f"Grade-Delivery-{tag}-macOS.zip"
        expected = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
        for asset in release.get("assets", []):
            digest = asset.get("digest") or ""
            size = asset.get("size", 0)
            if (asset.get("name") == name and asset.get("state") == "uploaded"
                and asset.get("browser_download_url") == expected
                and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                and isinstance(size, int) and 0 < size <= LIMIT):
                candidates.append((version(tag), tag, asset, bool(release.get("prerelease"))))
    return max(candidates, key=lambda x:x[0])[1:] if candidates else None

class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme != "https" or parsed.hostname not in (
                "github.com", "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"):
            raise ValueError("Unexpected update download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def request(url):
    return urllib.request.build_opener(HTTPSOnly()).open(
        urllib.request.Request(url, headers={"User-Agent":"Grade-Delivery-Updater",
            "Accept":"application/vnd.github+json" if url == RELEASES else "application/octet-stream"}), timeout=30)

def find_update(current, previews):
    with request(RELEASES) as response:
        payload = response.read(4 * 1024 * 1024 + 1)
    if len(payload) > 4 * 1024 * 1024:
        raise ValueError("Release metadata too large")
    return choose_release(json.loads(payload), current, previews)

def download(asset, destination):
    hasher = hashlib.sha256()
    total = 0
    with request(asset["browser_download_url"]) as response, destination.open("wb") as out:
        while True:
            chunk = response.read(65536)
            if not chunk: break
            total += len(chunk)
            if total > min(asset["size"], LIMIT):
                raise ValueError("Unexpected download size")
            hasher.update(chunk)
            out.write(chunk)
    if total != asset["size"] or "sha256:"+hasher.hexdigest() != asset["digest"]:
        raise ValueError("Update integrity check failed")

def unpack(archive, directory, tag):
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        if len(entries) > 1000 or sum(i.file_size for i in entries) > EXTRACT_LIMIT:
            raise ValueError("Update archive too large")
        seen = set()
        for item in entries:
            path = PurePosixPath(item.filename)
            mode = (item.external_attr >> 16) & 0xFFFF
            if (path.is_absolute() or ".." in path.parts or not path.parts
                or path.parts[0] != "grade-delivery" or "\\" in item.filename
                or stat.S_ISLNK(mode) or path in seen):
                raise ValueError("Unsafe update archive")
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError("Unexpected archive member")
            seen.add(path)
        z.extractall(directory)
    source = directory / "grade-delivery"
    for filename in ("install.sh", "requirements.txt", "grade_delivery/__init__.py"):
        if not (source / filename).is_file():
            raise ValueError("Incomplete update archive")
    tree = ast.parse((source/"grade_delivery/__init__.py").read_text(encoding="utf-8"))
    values = [node.value.value for node in tree.body if isinstance(node, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id=="__version__" for t in node.targets)
              and isinstance(node.value, ast.Constant)]
    if values != [tag.removeprefix("v")]:
        raise ValueError("Package version mismatch")
    return source

# Keep installer diagnostics useful without displaying arbitrary command output
# (which can include personal filesystem paths or package-index credentials).
INSTALL_ERRORS = {
    "preflight": "Check macOS and access to your home Applications folder.",
    "not-installed": "Grade Delivery is not installed in your home Applications folder.",
    "running": "Quit Grade Delivery completely (including the menu bar) and try again.",
    "locked": "Another installation may be active. Quit installers and check whether an interrupted installation left a lock.",
    "bundle": "The existing application bundle could not be recognised. Check the installed app.",
    "downgrade": "The installer refused to downgrade your existing version.",
    "python": "A compatible Python 3.11+ installation with Tk was not found. Install Python from python.org.",
    "environment": "Could not create a new Python environment. Check disk space and Python installation.",
    "dependencies": "Python dependencies could not be installed. Check the internet connection and Python compatibility.",
    "chromium": "Chromium could not be installed. Check the internet connection and disk space.",
    "runtime-validation": "The replacement Python or Chromium environment failed validation.",
    "bundles": "Could not construct the new application bundles.",
    "replacement": "Could not replace the application bundles. Check Applications folder permissions.",
    "bundle-validation": "The installed application bundle could not be verified.",
    "launch": "The application could not be opened.",
}


def installer_failure(output, returncode):
    for line in reversed(output.splitlines()):
        if line.startswith("GRADE_INSTALL_ERROR: "):
            code = line.removeprefix("GRADE_INSTALL_ERROR: ").strip()
            if code in INSTALL_ERRORS:
                return "Installer stopped: " + INSTALL_ERRORS[code]
    # Older release scripts did not provide stage information.
    for line in output.splitlines():
        if line == "Quit Grade Delivery before updating.":
            return "Installer stopped: " + INSTALL_ERRORS["running"]
        if line == "Another installer is running (or a previous one was interrupted).":
            return "Installer stopped: " + INSTALL_ERRORS["locked"]
    return f"Installer stopped (exit {returncode}). Open the official release's graphical installer for details."


def apply_installer(source, *, python=None):
    """Use the same Python already running this updater, not Finder's PATH."""
    import sys
    env = os.environ.copy()
    env["GRADE_INSTALL_PYTHON"] = str(python or sys.executable)
    process = subprocess.run(["/bin/bash", str(source / "install.sh"), "--update", "--no-open"],
                             cwd=source, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, timeout=900)
    if process.returncode:
        raise RuntimeError(installer_failure(process.stdout, process.returncode))


class Updater:
    def __init__(self, root):
        self.root=root
        self.busy=False
        self.candidate=None
        self.events=queue.Queue()
        root.title("Update Grade Delivery")
        root.geometry("570x320")
        root.minsize(500,290)
        root.protocol("WM_DELETE_WINDOW", self.close)
        body=ttk.Frame(root,padding=24);body.pack(fill="both",expand=True)
        ttk.Label(body,text="Grade Delivery updates",font=("Helvetica Neue",23,"bold")).pack(anchor="w")
        try:
            self.current=installed_version()
            status="Installed version: "+self.current
        except Exception:
            self.current=None
            status="Grade Delivery is not installed in your Applications folder."
        self.installed=tk.StringVar(value=status)
        ttk.Label(body,textvariable=self.installed,wraplength=500).pack(anchor="w",pady=(8,14))
        self.previews=tk.BooleanVar(value=bool(self.current and version(self.current)[0]==0))
        self.channel_button=ttk.Checkbutton(body,text="Include early-access releases",variable=self.previews,
                        command=self.invalidate)
        self.channel_button.pack(anchor="w")
        self.status=tk.StringVar(value="Check for an update. No GitHub account is required.")
        ttk.Label(body,textvariable=self.status,wraplength=500,justify="left").pack(anchor="w",fill="x",pady=18)
        bar=ttk.Frame(body);bar.pack(fill="x")
        self.check_button=ttk.Button(bar,text="Check for updates",command=self.check)
        self.check_button.pack(side="left")
        self.install_button=ttk.Button(bar,text="Download and update",command=self.install,state="disabled")
        self.install_button.pack(side="left",padx=8)
        if not self.current:self.check_button.configure(state="disabled")
        root.after(100,self.poll)
    def invalidate(self):
        if not self.busy:
            self.candidate=None
            self.install_button.configure(state="disabled")
            self.status.set("Check for updates using the selected release channel.")
    def close(self):
        if self.busy:messagebox.showinfo("Update in progress","Finish the current operation before closing.",parent=self.root)
        else:self.root.destroy()
    def work(self,fn):
        self.busy=True
        self.channel_button.configure(state="disabled")
        self.check_button.configure(state="disabled")
        self.install_button.configure(state="disabled")
        def worker():
            try:self.events.put(("result",fn()))
            except Exception as e:self.events.put(("error",type(e).__name__+": "+str(e)[:160]))
        threading.Thread(target=worker,daemon=True).start()
    def check(self):
        self.candidate=None
        previews=self.previews.get()
        self.status.set("Checking the official public releases…")
        self.work(lambda:("check",find_update(self.current,previews)))
    def install(self):
        if not self.candidate:return
        tag,asset,preview=self.candidate
        if not messagebox.askyesno("Install "+tag,"Quit Grade Delivery first. Install this "+("early-access " if preview else "")+"update from the official GitHub repository? Your local settings and records will be retained.",parent=self.root):
            return
        self.status.set("Downloading and verifying "+tag+"…")
        def apply():
            with tempfile.TemporaryDirectory(prefix="grade-delivery-update-") as tmp:
                folder=Path(tmp);archive=folder/"release.zip"
                download(asset,archive)
                source=unpack(archive,folder,tag)
                self.events.put(("status","Verified download. Applying the update…"))
                apply_installer(source)
                if installed_version()!=tag.removeprefix("v"):
                    raise RuntimeError("Installed version could not be verified")
            return ("installed",tag)
        self.work(apply)
    def poll(self):
        try:
            while True:
                kind,payload=self.events.get_nowait()
                if kind=="status":self.status.set(payload);continue
                self.busy=False
                self.channel_button.configure(state="normal")
                self.check_button.configure(state="normal" if self.current else "disabled")
                if kind=="error":
                    self.status.set("Update stopped: "+payload)
                elif payload[0]=="check":
                    self.candidate=payload[1]
                    if self.candidate:
                        tag,_,preview=self.candidate
                        self.status.set(tag+(" (early access)" if preview else "")+" is available.")
                        self.install_button.configure(state="normal")
                    else:self.status.set("No newer compatible release with a verified ZIP was found.")
                else:
                    self.current=payload[1].removeprefix("v")
                    self.installed.set("Installed version: "+self.current)
                    self.candidate=None
                    self.status.set("Updated to "+self.current+". You can now open Grade Delivery.")
                    if messagebox.askyesno("Update complete","Open Grade Delivery now?",parent=self.root):
                        subprocess.Popen(["/usr/bin/open",str(APP)])
        except queue.Empty:pass
        self.root.after(100,self.poll)

def main():
    global tk, ttk, messagebox
    import tkinter as tk
    from tkinter import ttk, messagebox
    from .macos_name import APPLICATION_NAME, set_application_name, install_application_menu
    set_application_name()
    root = tk.Tk(className=APPLICATION_NAME)
    app = Updater(root)
    install_application_menu(root, app.close, "Update Grade Delivery")
    root.mainloop()

if __name__=="__main__":main()

