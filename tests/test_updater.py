"""Offline updater checks: no GitHub connection or installed application."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from grade_delivery.updater import version, choose_release, download, unpack, REPOSITORY

def release(tag, preview=False, digest=None):
    data=b"fictional release archive"
    name=f"Grade-Delivery-{tag}-macOS.zip"
    return dict(tag_name=tag, prerelease=preview, draft=False, assets=[
        dict(name=name,state="uploaded",size=len(data),
             digest=digest if digest is not None else "sha256:"+hashlib.sha256(data).hexdigest(),
             browser_download_url=f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}")])

class UpdateTests(unittest.TestCase):
    def test_numeric_version_order(self):
        self.assertGreater(version("v0.10.0"), version("0.2.2"))
        self.assertIsNone(choose_release([release("v0.2.2")],"0.2.2"))
        self.assertIsNone(choose_release([release("v0.1.0")],"0.2.2"))

    def test_release_channel_and_newest(self):
        data=[release("v0.3.0",True),release("v0.2.3"),release("v0.2.4")]
        self.assertEqual(choose_release(data,"0.2.2")[0],"v0.2.4")
        self.assertEqual(choose_release(data,"0.2.2",True)[0],"v0.3.0")

    def test_no_unsigned_digest_or_unexpected_url(self):
        self.assertIsNone(choose_release([release("v0.3.0",digest="")],"0.2.2"))
        r=release("v0.3.0")
        r["assets"][0]["browser_download_url"]="https://example.invalid/fake.zip"
        self.assertIsNone(choose_release([r],"0.2.2"))

    def test_verified_download(self):
        asset=release("v0.3.0")["assets"][0]
        with tempfile.TemporaryDirectory() as tmp, patch("grade_delivery.updater.request",return_value=io.BytesIO(b"fictional release archive")):
            dest=Path(tmp)/"test.zip"
            download(asset,dest)
            self.assertEqual(dest.read_bytes(),b"fictional release archive")

    def test_corrupt_download_rejected(self):
        asset=release("v0.3.0")["assets"][0]
        with tempfile.TemporaryDirectory() as tmp, patch("grade_delivery.updater.request",return_value=io.BytesIO(b"fictional release archivE")):
            with self.assertRaises(ValueError): download(asset,Path(tmp)/"test.zip")

    def make_archive(self, folder, extra=None, v="0.3.0"):
        archive=folder/"test.zip"
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("grade-delivery/install.sh","echo fictional")
            z.writestr("grade-delivery/requirements.txt","")
            z.writestr("grade-delivery/grade_delivery/__init__.py",f'__version__ = "{v}"')
            if extra:z.writestr(extra,"invalid")
        return archive

    def test_extract_valid_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertTrue((unpack(self.make_archive(root),root,"v0.3.0")/"install.sh").exists())

    def test_reject_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaises(ValueError): unpack(self.make_archive(root,"grade-delivery/../../escape"),root,"v0.3.0")
            self.assertFalse((root/"grade-delivery").exists())

    def test_reject_wrong_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaises(ValueError): unpack(self.make_archive(root,v="0.2.0"),root,"v0.3.0")

if __name__=="__main__":unittest.main()
