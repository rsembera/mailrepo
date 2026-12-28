#!/usr/bin/env python3
"""
Bundle the Homebrew native libraries MailRepo needs into MailRepo.app.

py2app cannot see these: WeasyPrint loads pango, harfbuzz, fontconfig and
their dependencies through cffi.dlopen by bare name at import time, and
readpst is a subprocess. So after `python setup_app.py py2app`, run:

    ./venv/bin/python packaging/bundle_dylibs.py dist/MailRepo.app [--sign IDENTITY]

What it does
  1. Walks the dependency closure of the seed libraries and readpst
     (otool -L, recursively, Homebrew paths only) so the list is computed,
     not maintained by hand.
  2. Copies each library into Contents/Frameworks under its install-name
     leaf, and readpst into Contents/Helpers.
  3. Rewrites every /opt/homebrew reference to @loader_path (libraries)
     or @executable_path/../Frameworks (readpst) with install_name_tool.
  4. Signs each modified file: ad-hoc by default (required on Apple
     Silicon just to load), or with --sign "Developer ID Application: ..."
     for a release build.

launcher.py pre-loads Contents/Frameworks/*.dylib before WeasyPrint is
imported and puts Contents/Helpers on PATH. See notes/Mac_Packaging_Guide.md.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

HOMEBREW = "/opt/homebrew"

# What WeasyPrint dlopens (text/ffi.py) plus the PST converter. Their
# dependencies are discovered below.
SEED_LIBS = [
    "libgobject-2.0.0.dylib",
    "libpango-1.0.0.dylib",
    "libpangoft2-1.0.0.dylib",
    "libharfbuzz.0.dylib",
    "libharfbuzz-subset.0.dylib",
    "libfontconfig.1.dylib",
]
SEED_BINS = ["readpst"]


def otool_deps(path):
    out = subprocess.run(["otool", "-L", str(path)], capture_output=True, text=True, check=True)
    lines = out.stdout.splitlines()[1:]
    return [line.split()[0] for line in lines if line.strip()]


def rpaths(path):
    out = subprocess.run(["otool", "-l", str(path)], capture_output=True, text=True, check=True)
    lines = [line.strip() for line in out.stdout.splitlines()]
    return [
        lines[i + 2].split()[1]
        for i, line in enumerate(lines)
        if line == "cmd LC_RPATH" and lines[i + 2].startswith("path ")
    ]


def locate(dep, owner):
    """The file on this machine that `owner` means by `dep`; None for a system library.

    A Homebrew library may name its dependency by absolute path, or
    relative to itself (@loader_path), or through its search list
    (@rpath). The last two used to be passed over, and 1.1.0 was first
    built without libbrotlicommon: every PDF export failed.
    """
    if dep.startswith(("/usr/lib/", "/System/")):
        return None
    if dep.startswith(HOMEBREW):
        return os.path.realpath(dep)
    here = str(Path(os.path.realpath(owner)).parent)
    if dep.startswith("@loader_path/"):
        candidates = [dep.replace("@loader_path", here, 1)]
    elif dep.startswith("@rpath/"):
        leaf = dep[len("@rpath/"):]
        search = [r.replace("@loader_path", here, 1) for r in rpaths(owner)]
        candidates = [f"{d}/{leaf}" for d in [*search, here, f"{HOMEBREW}/lib"]]
    else:
        candidates = []
    for candidate in candidates:
        if Path(candidate).exists():
            return os.path.realpath(candidate)
    sys.exit(f"cannot find {dep}, needed by {owner}")


def install_name(path):
    out = subprocess.run(["otool", "-D", str(path)], capture_output=True, text=True, check=True)
    lines = [line for line in out.stdout.splitlines()[1:] if line.strip()]
    return lines[0].strip() if lines else str(path)


def closure(seeds):
    """realpath -> canonical leaf name, for every Homebrew library reachable."""
    found = {}
    stack = [os.path.realpath(s) for s in seeds]
    while stack:
        real = stack.pop()
        if real in found:
            continue
        found[real] = Path(install_name(real)).name
        for dep in otool_deps(real):
            dep_real = locate(dep, real)
            if dep_real and dep_real != real and dep_real not in found:
                stack.append(dep_real)
    return found


def rewrite(target, source, mapping, prefix):
    """Point every non-system reference in `target` at the bundled copy.

    `source` is the original file, which relative references are relative to.
    """
    args = []
    for dep in otool_deps(source):
        real = locate(dep, source)
        if real and real != os.path.realpath(source):
            args += ["-change", dep, f"{prefix}/{mapping[real]}"]
    if args:
        subprocess.run(["install_name_tool", *args, str(target)], check=True)


def sign(path, identity):
    # Hardened runtime only with a real identity: it turns on library
    # validation, which requires matching Team IDs, and ad-hoc signatures
    # have none — readpst would then refuse its own bundled libgsf.
    if identity == "-":
        opts = ["--timestamp=none"]
    else:
        opts = ["--timestamp", "--options", "runtime"]
    subprocess.run(
        ["codesign", "--force", *opts, "--sign", identity, str(path)],
        check=True, capture_output=True,
    )


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    app = Path(sys.argv[1]).resolve()
    identity = "-"
    if "--sign" in sys.argv:
        identity = sys.argv[sys.argv.index("--sign") + 1]

    frameworks = app / "Contents" / "Frameworks"
    helpers = app / "Contents" / "Helpers"
    frameworks.mkdir(exist_ok=True)
    helpers.mkdir(exist_ok=True)

    seed_paths = [f"{HOMEBREW}/lib/{n}" for n in SEED_LIBS]
    bin_paths = [shutil.which(b) or f"{HOMEBREW}/bin/{b}" for b in SEED_BINS]
    for p in seed_paths + bin_paths:
        if not Path(p).exists():
            sys.exit(f"missing on this machine: {p}")

    libs = closure(seed_paths + bin_paths)
    # readpst itself is in the closure walk only as a root; drop it from the lib map.
    lib_map = {r: n for r, n in libs.items() if r.endswith(".dylib")}

    print(f"{len(lib_map)} libraries:")
    for real, leaf in sorted(lib_map.items(), key=lambda kv: kv[1]):
        dst = frameworks / leaf
        shutil.copy2(real, dst)
        dst.chmod(0o755)
        subprocess.run(["install_name_tool", "-id", f"@loader_path/{leaf}", str(dst)], check=True)
        rewrite(dst, real, lib_map, "@loader_path")
        sign(dst, identity)
        print(f"  {leaf}")

    for b in bin_paths:
        dst = helpers / Path(b).name
        shutil.copy2(os.path.realpath(b), dst)
        dst.chmod(0o755)
        rewrite(dst, os.path.realpath(b), lib_map, "@executable_path/../Frameworks")
        sign(dst, identity)
        print(f"helper: {dst.name}")

    shutil.copy2(Path(__file__).parent / "fonts.conf", app / "Contents" / "Resources" / "fonts.conf")
    print("fonts.conf")

    # Every reference must be the system's or resolve to a file in the bundle.
    broken = []
    for f in list(frameworks.glob("*.dylib")) + list(helpers.iterdir()):
        own_id = install_name(f) if f.suffix == ".dylib" else None
        for dep in otool_deps(f):
            if dep == own_id or dep.startswith(("/usr/lib/", "/System/")):
                continue
            target = dep.replace("@loader_path", str(f.parent), 1).replace(
                "@executable_path", str(app / "Contents" / "MacOS"), 1
            )
            if target.startswith(("@", HOMEBREW)) or not Path(target).exists():
                broken.append((f.name, dep))
    if broken:
        for name, dep in broken:
            print(f"UNRESOLVED {name} -> {dep}")
        sys.exit(1)
    print("every library reference resolves inside the bundle")


if __name__ == "__main__":
    main()
