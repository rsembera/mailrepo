# MailRepo — macOS .dmg Packaging Guide

> Status (Session 88): py2app build launches, and the native-library pass
> is done and verified. Remaining: desktop-shell frontend fixes, DMG
> background, sign/notarize/DMG. See "Where things stand" at the bottom.

Adapted from EdgeCase's proven guide (`edgecase/docs/Mac_Packaging_Guide.md`).
The signing/notarization/DMG pipeline transfers verbatim — Rick's Developer ID
certificate, Team ID, and notarytool workflow already exist and work.

## Signing credentials (existing, from EdgeCase)

- **Certificate:** `Developer ID Application: RICHARD L SEMBERA (2GKBD5N2AH)`
- **Team ID:** `2GKBD5N2AH`
- **Apple ID:** `rsembera@ncf.ca`
- **Keychain profile to create (one-time):** `MailRepo Notarization`

```bash
xcrun notarytool store-credentials "MailRepo Notarization" \
    --apple-id "rsembera@ncf.ca" --team-id "2GKBD5N2AH"
```

## Key differences from EdgeCase

1. **WeasyPrint dylibs — the hard part, now fully mapped.** WeasyPrint
   loads pango & co. via `cffi.dlopen` *by bare name* at import time, so
   py2app's link-dependency scan never sees them and the first build
   shipped none. Running the bundled interpreter with
   `DYLD_PRINT_LIBRARIES=1` produced the complete list — **17 Homebrew
   dylibs**, all in `/opt/homebrew/Cellar/...`:

   `libpango-1.0.0`, `libpangoft2-1.0.0`, `libgobject-2.0.0`,
   `libglib-2.0.0`, `libgio-2.0.0`, `libgmodule-2.0.0`,
   `libharfbuzz.0`, `libharfbuzz-subset.0`, `libfontconfig.1`,
   `libfreetype.6`, `libfribidi.0`, `libthai.0`, `libdatrie.1`,
   `libgraphite2.3`, `libpng16.16`, `libpcre2-8.0`, `libintl.8`

   **Solved** by `packaging/bundle_dylibs.py` (run after py2app): it
   computes the closure itself, copies into `Contents/Frameworks`,
   rewrites references to `@loader_path`, re-signs, and fails on any
   surviving Homebrew reference. Finding them at runtime turned out to
   be the subtle part: dyld does **not** consult already-loaded images
   for leaf-name `dlopen`, so pre-loading the copies did nothing (verified
   — WeasyPrint opened Homebrew's pango and glib loaded twice). Instead
   `launcher.py`, when frozen, wraps `cffi.FFI.dlopen`: a bare name
   resolves to the bundled file or raises, so Homebrew is never consulted
   even when present — which is what makes the result testable here.
2. **PST import.** `readpst` is bundled into `Contents/Helpers` by the
   same script (adds only libgsf to the closure); the launcher puts that
   folder on `PATH`, so `shutil.which("readpst")` finds it. Verified
   `readpst -V` from the bundle on zero Homebrew libraries.
3. **sqlcipher3 — solved for free.** The venv's `sqlcipher3` wheel is
   statically linked (`otool -L` shows only libSystem). It bundled on the
   first build and reports cipher 4.12.0 from inside the .app.
4. **pywebview, not browser + menu bar.** Decided Session 88: Joe User
   expects a native-looking window. `launcher.py` is the entry point;
   `main.py` stays the CLI. pywebview 6.2.1 on Cocoa handles `<a download>`
   and attachment responses natively (`ALLOW_DOWNLOADS`). It does **not**
   handle `window.print()` or `window.open('', '_blank')` — the two
   print-email paths and inline attachment viewing need a desktop-mode
   route in JS (detect `window.pywebview`; likely "export to PDF and open
   in Preview" plus an `open_file` bridge like EdgeCase's). Frontend work,
   next session, tested against the built .app.
5. **Data directory — decided.** `~/Library/Application Support/MailRepo/`,
   one level *below* `backup_locations.json`, which `Config.get_state_path()`
   already keeps at the top of that folder. Deleting the app touches
   neither. `launcher.py` sets `MAILREPO_DATA_DIR` before any import;
   an explicit value in the environment wins.

## Assets

- `assets/icon.icns` — **done** (Session 88), rendered from
  `web/static/assets/icon.svg` with Inkscape at 16–1024px, `iconutil`.
- `packaging/icons/hicolor/` — the Linux set, cut at the same time.
- `packaging/dmg_background.svg/.png/.tiff` — **done** (Session 88); the
  TIFF (1x+2x) is what Finder uses. Geometry contract with
  `packaging/dmg_settings.py`: window 540x320, icons at (140,125) and
  (400,125); captions must sit above y=260 (Finder chrome).
- `setup_app.py` — **done**; see its maintenance note.

## setup_app.py notes

- First-party code is declared as **packages** (`core`, `web`, `utils`),
  never as an enumerated module list — EdgeCase's list rotted silently.
  `archive/`, `data/`, `config/`, `backups/` are user data, not packages.
- `tests/test_packaging_manifest.py` imports the app for real and fails on
  any undeclared third-party package. It caught `_argon2_cffi_bindings`
  and `Cryptodome` (pyzipper's AES backend) on its first two runs. When a
  new dependency is added, this test is what says so.
- No pyproject.toml rename: `setup_app.py` clears `install_requires`
  before py2app's check (EdgeCase's later trick).
- Build: `./venv/bin/python setup_app.py py2app` — about one minute,
  147 MB .app before the dylib pass.

## Build → sign → notarize → DMG

Follow EdgeCase's guide steps verbatim with names swapped:

0. Sync the venv to the lock first: `./venv/bin/pip install -r requirements.lock`. py2app bundles whatever the venv holds, and the lock is what the release was tested against (review 2026-09, #19).
1. `./venv/bin/python setup_app.py py2app`
2. `./venv/bin/python packaging/bundle_dylibs.py dist/MailRepo.app --sign "Developer ID Application: RICHARD L SEMBERA (2GKBD5N2AH)"`
   (without `--sign` it ad-hoc signs, enough for local testing but not
   for notarization; ad-hoc deliberately omits the hardened runtime)
3. Sign every `.so`/`.dylib` individually first (CRITICAL — notarization
   fails otherwise), then the bundle with `--deep --options runtime`:

```bash
find "dist/MailRepo.app" -type f \( -name "*.so" -o -name "*.dylib" \) | while read -r f; do
    codesign --force --options runtime --timestamp \
        --sign "Developer ID Application: RICHARD L SEMBERA (2GKBD5N2AH)" "$f"
done
codesign --force --options runtime --timestamp \
    --sign "Developer ID Application: RICHARD L SEMBERA (2GKBD5N2AH)" \
    --deep "dist/MailRepo.app"
codesign --verify --deep --strict "dist/MailRepo.app"
spctl --assess --type exec "dist/MailRepo.app"
```

4. Notarize (5–15 min) and staple:

```bash
cd dist
ditto -c -k --keepParent "MailRepo.app" "MailRepo.zip"
xcrun notarytool submit "MailRepo.zip" --keychain-profile "MailRepo Notarization" --wait
xcrun stapler staple "MailRepo.app"
rm MailRepo.zip
```

5. DMG (dmgbuild, run from the repo root — the settings file checks):
   `./venv/bin/dmgbuild -s packaging/dmg_settings.py "MailRepo" dist/MailRepo-<version>.dmg`
   Old hdiutil route for reference:

```bash
mkdir dmg_temp && cp -R "MailRepo.app" dmg_temp/
ln -s /Applications dmg_temp/Applications
cp ../packaging/dmg_background.png dmg_temp/.background.png
hdiutil create -volname "MailRepo" -srcfolder dmg_temp -ov -format UDZO "MailRepo-1.0.0.dmg"
rm -rf dmg_temp
```

## Acceptance test (clean macOS user account)

mount DMG → drag to Applications → first launch passes Gatekeeper with no
warning (notarization stapled) → set passphrase → import small mbox →
search → PDF export (the WeasyPrint dylib test) → backup → quit; confirm
data lands in `~/Library/Application Support/MailRepo`.

## Troubleshooting

Carry over EdgeCase's section as-is: "invalid signature" ⇒ a binary was
missed in the individual-signing pass; "developer cannot be verified" ⇒
ticket not stapled; py2app build failure ⇒ pyproject.toml not renamed or a
module missing from `includes`.


## Testing the bundled interpreter directly

The .app's `Contents/MacOS/python` does not set `sys.path`; give it the
bundle's own path to exercise packages exactly as the app will:

```bash
cd dist/MailRepo.app/Contents
L=$PWD/Resources/lib
DYLD_PRINT_LIBRARIES=1 PYTHONPATH="$L/python314.zip:$L/python3.14:$L/python3.14/lib-dynload" \
  ./MacOS/python -S -c "import weasyprint; weasyprint.HTML(string='<p>x</p>').write_pdf('/tmp/t.pdf')" \
  2>&1 | grep /opt/homebrew
```

Any `/opt/homebrew` line is a library that would be missing on a clean Mac.
The goal state is zero lines.

To smoke-test the launcher without touching the real archive:

```bash
MAILREPO_DATA_DIR=/tmp/mr_smoke MAILREPO_STATE_DIR=/tmp/mr_smoke_state \
  ./dist/MailRepo.app/Contents/MacOS/MailRepo
```

## Where things stand (end of Session 88)

Done: icon.icns, setup_app.py + manifest test, launcher.py, build
launches and serves, sqlcipher3 and argon2 verified inside the bundle,
WeasyPrint and readpst running on bundled libraries with zero
`/opt/homebrew` lines (157 MB .app, ad-hoc signed).

Desktop bridge (launcher.py DesktopApi + web/static/js/desktop.js)
done and verified on import previews.

Archived-email paths verified in the built app (all five actions).
DMG background + dmgbuild settings done; test DMG mounts with correct
layout. Show/hide password toggle shipped (see Daybook PLAN.md 9ab for
the traps it ports around).

Signed, notarized, and stapled (Session 88): app submission accepted,
app stapled, Gatekeeper assessment passed; the DMG built from the
stapled app was then signed, notarized (also accepted), and stapled
itself. Artifact: dist/MailRepo-1.0.0.dmg (~62 MB). Full sequence used,
now the canonical release recipe:

1. `./venv/bin/python setup_app.py py2app`
2. `./venv/bin/python packaging/bundle_dylibs.py dist/MailRepo.app --sign "$IDENT"`
3. sign every remaining .so/.dylib individually, then readpst, then the
   .app with `--deep --options runtime --timestamp`
4. `codesign --verify --deep --strict` + `spctl --assess`
   then `python3 packaging/check_bundle.py dist/MailRepo.app`, with and
   without Homebrew blocked (see its docstring). 1.1.0 passed every
   signature and reference check once and could not export a PDF.
5. ditto zip → `notarytool submit --keychain-profile "EdgeCase Notarization" --wait`
6. `stapler staple dist/MailRepo.app`
7. `dmgbuild -s packaging/dmg_settings.py "MailRepo" dist/MailRepo-<v>.dmg`
8. sign the DMG, notarize it, staple it

TLS / IMAP from the bundle: verified (Session 88). py2app's __boot__.py
sets SSL_CERT_FILE/SSL_CERT_DIR to Resources/openssl.ca (a bundled
Mozilla CA set, 192 roots), so certificate verification does not depend
on Homebrew's /opt/homebrew/etc/openssl@3/cert.pem. Verified handshakes
to Gmail, Office 365, and iCloud IMAP using only the bundled roots —
note that testing this with the bare Contents/MacOS/python bypasses the
bootstrap and silently falls back to the Homebrew path, which is
exactly the false-pass to avoid.

**Acceptance test: PASSED (Session 88).** Quarantined DMG, Finder
install, Gatekeeper verified-developer prompt, then the full workflow:
setup with recovery key, import, stage/commit, FTS search, print,
attachment download, PDF export, recovery-key check, backup, live IMAP
fetch with real credentials, clean shutdown. The test caught and fixed:
the elastic-picker bug in its two remaining copies (export destination
— which needed the modal pinned, not the list, because flex:1 ignores
a height on the list — and backup destination), and the backup picker's
odd-one-out click model, now unified on Finder convention across all
three pickers. Three sign→notarize→staple rounds total; each caught
something real.

**Release artifact: dist/MailRepo-1.0.0.dmg (61.7 MB)**
SHA-256: 9c1e5529b921d2c7ba5d7e8093c16dfdf1d42f395ee8bca4fc7c0ec13d22de13
(publish this hash next to the download link)

One transient: a detached-shell notarytool run once failed to find the
keychain profile mid-chain; the same profile worked immediately in a
fresh call. If it recurs, resume from the submit step — the build and
signing before it were fine.

Next: the .deb on Apollo (wake it first), then tag/release/website per
the launch sequence.
