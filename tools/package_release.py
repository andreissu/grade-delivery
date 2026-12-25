"""Build the canonical release ZIP, including a Finder installer app."""
import ast, shutil, tempfile, zipfile, stat
from pathlib import Path
from tools.make_icons import build
from tools.native_launcher import build as build_native
ROOT=Path(__file__).resolve().parents[1]
def main():
    version=next(n.value.value for n in ast.parse((ROOT/"grade_delivery/__init__.py").read_text()).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="__version__" for t in n.targets))
    installer = (ROOT / "install.sh").read_text()
    if f'version="{version}"' not in installer.splitlines():
        raise ValueError("Installer version must match grade_delivery.__version__.")
    out=ROOT/"dist";out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)/"grade-delivery";base.mkdir()
        for filename in ("install.sh","requirements.txt","README.md","ROADMAP.md","LICENSE"):
            shutil.copy2(ROOT/filename,base/filename)
        shutil.copytree(ROOT/"grade_delivery",base/"grade_delivery",ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
        shutil.copytree(ROOT/"tools",base/"tools",ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
        build_native(base/"tools"/"native")
        app=base/"Install Grade Delivery.app"/"Contents"
        resources=app/"Resources";macos=app/"MacOS"
        resources.mkdir(parents=True);macos.mkdir()
        for filename in ("install.sh","requirements.txt"):
            shutil.copy2(base/filename,resources/filename)
        shutil.copytree(base/"grade_delivery",resources/"grade_delivery")
        shutil.copytree(base/"tools",resources/"tools")
        shutil.copy2(ROOT/"tools/installer_gui.py",resources/"installer_gui.py")
        shutil.copy2(ROOT/"tools/installer-launch.sh",macos/"Install")
        (macos/"Install").chmod(0o755)
        build(resources)
        import plistlib
        (app/"Info.plist").write_bytes(plistlib.dumps(dict(CFBundleExecutable="Install",CFBundleIdentifier="org.grade-delivery.installer",CFBundleName="Install Grade Delivery",CFBundlePackageType="APPL",CFBundleShortVersionString=version,CFBundleIconFile="GradeDelivery.icns",NSHighResolutionCapable=True)))
        target=out/f"Grade-Delivery-v{version}-macOS.zip"
        with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as z:
            for path in sorted(base.rglob("*")):
                z.write(path,path.relative_to(base.parent))
        print(target)
if __name__=="__main__":main()
