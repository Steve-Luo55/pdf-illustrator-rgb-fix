"""Build the macOS droplet from audited sources, without bundling user data."""
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED


def build():
    here = Path(__file__).resolve().parent
    archive = here / "PDF-Illustrator-RGB-Fix.zip"
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "PDF 图文修复.app"
        subprocess.run(["osacompile", "-o", app, here/"launcher.applescript"], check=True)
        for file in ("repair.py", "text_repair.py", "illustrator.jsx"):
            shutil.copyfile(here.parent/file, app/"Contents/Resources"/file)
        plist = app/"Contents/Info.plist"
        info = plistlib.loads(plist.read_bytes())
        for key in list(info):
            if key.startswith("NS") and key.endswith("UsageDescription"):
                del info[key]
        info.update({
            "CFBundleIdentifier": "local.researchfigure.pdfpalettefix",
            "CFBundleVersion": "2", "CFBundleShortVersionString": "2.0",
            "CFBundleDocumentTypes": [{
                "CFBundleTypeExtensions": ["pdf", "ai"],
                "CFBundleTypeRole": "Viewer", "LSHandlerRank": "None",
            }],
            "NSAppleEventsUsageDescription": "调用 Illustrator 读取临时副本的文字轮廓，重建文字并校验。",
        })
        for area in ("Desktop", "Documents", "Downloads"):
            info["NS"+area+"FolderUsageDescription"] = "读取选定文件并在原目录另存修复副本。"
        plist.write_bytes(plistlib.dumps(info))
        subprocess.run(["codesign", "--force", "-s", "-", app], check=True)
        subprocess.run(["codesign", "--verify", "--strict", app], check=True)
        bundle = Path(tmp) / archive.name
        with ZipFile(bundle, "w", compression=ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(app.rglob("*")):
                if f.is_file() and f.name != ".DS_Store":
                    z.write(f, f.relative_to(app.parent))
        shutil.copyfile(bundle, archive)


if __name__ == "__main__":
    build()
