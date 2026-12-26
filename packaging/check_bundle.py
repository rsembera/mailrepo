#!/usr/bin/env python3
"""
Prove that a built MailRepo.app works, before it is sent to Apple.

    python3 packaging/check_bundle.py dist/MailRepo.app

Runs the app's own Python, on the app's own code and libraries, through
what fails when a library is missing: creating an archive (SQLCipher,
Argon2), filing an email, exporting it to PDF with an embedded font and
image (WeasyPrint, pango, brotli, Pillow), Print, and the PST converter.
Exits non-zero on any failure, and if any code was loaded from Homebrew.

To see what a Mac without Homebrew sees, run it with Homebrew blocked:

    printf '(version 1)(allow default)(deny file-read* (subpath "/opt/homebrew"))' > /tmp/nobrew.sb
    sandbox-exec -f /tmp/nobrew.sb /usr/bin/python3 packaging/check_bundle.py dist/MailRepo.app

Checking references with otool is not enough: 1.1.0 passed that check
once and could not export a PDF.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

INSIDE = r'''
import base64, io, os, re, subprocess, sys, time
sys.frozen = "macosx_app"
import launcher  # routes the native libraries, as at launch
from web import create_app
app = create_app(); app.config["TESTING"] = True
c = app.test_client()
assert c.post("/auth/setup", data={"password": "bundle-check-1", "confirm": "bundle-check-1"}).status_code == 200
with c.session_transaction() as s:
    H = {"X-CSRF-Token": s["csrf_token"]}
print("ok  archive created (SQLCipher, Argon2)")

from email.message import EmailMessage
from PIL import Image
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
image = io.BytesIO(); Image.new("RGB", (40, 40), "red").save(image, "JPEG")
fb = FontBuilder(1000, isTTF=True); fb.setupGlyphOrder([".notdef", "A"]); fb.setupCharacterMap({65: "A"})
pen = TTGlyphPen(None); pen.moveTo((0, 0)); pen.lineTo((0, 500)); pen.lineTo((500, 0)); pen.closePath(); g = pen.glyph()
fb.setupGlyf({".notdef": g, "A": g}); fb.setupHorizontalMetrics({".notdef": (600, 0), "A": (600, 0)})
fb.setupHorizontalHeader(ascent=800, descent=-200); fb.setupNameTable({"familyName": "P", "styleName": "Regular"})
fb.setupOS2(); fb.setupPost(); fb.font.flavor = "woff2"; font = io.BytesIO(); fb.save(font)
b64 = lambda b: base64.b64encode(b.getvalue()).decode()
html = ("<style>@font-face{font-family:P;src:url(data:font/woff2;base64,%s)}h1{font-family:P}</style>"
        "<h1>A</h1><p>H\u00e9llo</p><img src='data:image/jpeg;base64,%s'>" % (b64(font), b64(image)))
m = EmailMessage(); m["From"] = "a@example.com"; m["To"] = "b@example.com"; m["Subject"] = "Bundle check"
m["Message-ID"] = "<1@example.com>"; m["Date"] = "Tue, 1 Dec 2026 10:00:00 -0500"
m.set_content("x"); m.add_alternative(html, subtype="html")
from core import Database
from web.blueprints.api.commit import _save_email_to_archive
fid = c.post("/api/folders", json={"name": "T"}, headers=H).get_json()["folder"]["id"]
_save_email_to_archive(m.as_bytes(), fid, None, "one"); Database.commit()
job = c.post("/api/export/start", json={"format": "pdf", "selection": {"source": "folder", "folder_id": fid}}, headers=H).get_json()["job_id"]
events = c.get(f"/api/export/progress/{job}").get_data(as_text=True)
assert "event: complete" in events, events[-600:]
pdf = c.get(f"/api/export/download/{job}").get_data()
import pypdf
assert pdf[:5] == b"%PDF-" and "llo" in "".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages)
print("ok  PDF export (%d bytes)" % len(pdf))

opened = []
api = launcher.DesktopApi(); api._open = opened.append
assert api.print_html("Check", html) and opened[0].read_bytes()[:5] == b"%PDF-"
api.wipe_viewer_files(); print("ok  Print")

out = subprocess.run(["readpst", "-V"], capture_output=True, text=True)
assert out.returncode == 0 and "LibPST" in out.stdout + out.stderr, out
import shutil; assert "/MailRepo.app/" in shutil.which("readpst"); print("ok  PST converter")
loaded = subprocess.run(["lsof", "-p", str(os.getpid())], capture_output=True, text=True).stdout
# Code only: fontconfig also reads Homebrew's list of fonts where there is one.
leaks = sorted(set(re.findall(r"/opt/homebrew\S+\.(?:dylib|so)\b", loaded)))
assert not leaks, leaks
fonts = set()
for page in pypdf.PdfReader(io.BytesIO(pdf)).pages:
    for f in (page["/Resources"].get("/Font") or {}).values():
        fonts.add(str(f.get_object()["/BaseFont"]).split("+")[-1])
assert any("Times" in f for f in fonts) and not any("Hiragino" in f for f in fonts), fonts
print("ok  no code loaded from Homebrew; fonts:", ", ".join(sorted(fonts)))
from core.config import Config; print("version", Config.VERSION)
'''


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    contents = Path(sys.argv[1]).resolve() / "Contents"
    resources = contents / "Resources"
    lib = resources / "lib"
    zips = [str(p) for p in lib.glob("python3*.zip")]
    dirs = [str(p) for p in lib.glob("python3.*") if p.is_dir()]
    dyn = [f"{d}/lib-dynload" for d in dirs]
    with tempfile.TemporaryDirectory() as scratch:
        env = {
            "HOME": os.environ["HOME"],
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "TMPDIR": scratch,
            "RESOURCEPATH": str(resources),
            "PYTHONPATH": os.pathsep.join([str(resources), *zips, *dirs, *dyn]),
            "MAILREPO_DATA_DIR": f"{scratch}/data",
            "MAILREPO_STATE_DIR": f"{scratch}/state",
            "PYTHONDONTWRITEBYTECODE": "1",  # writing into the bundle would break its signature
        }
        result = subprocess.run(
            [str(contents / "MacOS" / "python"), "-S", "-c", INSIDE], env=env, cwd=scratch
        )
    if result.returncode:
        sys.exit("BUNDLE CHECK FAILED: do not ship this build")
    print("bundle check passed")


if __name__ == "__main__":
    main()
