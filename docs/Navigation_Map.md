# MailRepo — Navigation Map

**Last Updated:** December 27, 2026

---

## Project Status: 1.1.0 — Public, last release with installers

Feature-complete. Encryption refactor (v1 → v2) shipped May 29. v1
cleanup + 1.0 declaration on May 30. Frontend dispatch model unified
May 30–31 (zero inline onclicks, zero cross-module window dispatch
remaining).

**August 9–11:** v3 envelope encryption landed — the master key is now
32 random bytes wrapped separately under the password and under a
printable recovery key, so password changes are a 61-byte rewrap rather
than a full re-encryption, and a forgotten password is no longer fatal.
The recovery key resets the password rather than opening the archive.
Rick's live archive is migrated and verified under both credentials.
Backup hardening followed: on-disk chain verification, restore-point
credential labelling, and the fixes from the pre-tag adversarial review
(Session 74), two of which were silent data loss in the restore path.

**December 26, 2026 — 1.1.0 released.** The last release with installers;
later versions are source only. The 1.0.0 packages were withdrawn. Mac
builds must pass `packaging/check_bundle.py`. See `Session_Log.md`
Session 105.

**August 31, 2026 — launched.** `v1.0.0` is public: signed and notarized
`.dmg`, `.deb` built and GUI-tested native on Trixie, repository public
at `github.com/rsembera/mailrepo`, site live at `mailrepo.ca`. Both
artifacts verified anonymously from the public release URLs.

**September 1, 2026 — website follow-up.** Mobile pass (cropped
screenshots served via `<picture>`, collapsible docs table of contents,
phone notice on the download page, three pre-existing overflow bugs
fixed), Liwan analytics, `robots.txt`, `sitemap.xml`, canonical URLs,
and Google Search Console verification. No app code changed. See
`Session_Log.md` Session 90.

**September 3, 2026 — security review, all twenty findings fixed
(Session 93).** `docs/Security_Review_2026-09.md`: four High, seven
Medium, nine Low; crypto core found sound. Every finding is on `main`.
Headline changes: the idle lock now locks (`web/idle.py` watchdog);
attachments never inline with the email's Content-Type
(`web/responses.py`); PDF export confined to `data:`/`http(s):`
(`core/pdf_fetcher.py`); restore validates tombstone paths and refuses
tampered zips (HMAC per backup, `<zip>.mac`); password-gated shell
command/location/restore; STARTTLS; launcher binds once and verifies by
nonce; per-process session key with login-bound cookies; **MRC4 key
file** (halves bound by a keyed tag, rollback refused at login,
automatic MRC3→MRC4 upgrade, `core/keyfile_binding.py`) and
**master-key rotation** (`core/master_rotation.py`,
`/auth/rotate-master-key`); `requirements.lock` pins packaged builds.
Suite 686 → 794. This is the 1.1 security release; packages still at
1.0.0 until built. See `Session_Log.md` Session 93.

**September 2, 2026 — screenshot crop.** The four desktop screenshots
were captured 3px wider than the app window and carried a strip of the
Apollo desktop at the right edge; cropped to 1460×953. They live in
**two** places — `docs/screenshots/` here and `img/screenshots/` in the
website repo — and are kept byte-identical, so any recapture must
update both. The mobile variants are website-only. See `Session_Log.md`
Session 91.

The website repo's deploy remote is now named **`origin`** on both the
MacBook and Apollo, pointing at the bare repo on Sentinel
(`sentinel:~/git/mailrepo-site.git`). Apollo previously called it
`sentinel`, which made copied commands fail on one machine. `git push
origin main` from `~/Websites/mailrepo-website` deploys, from either
machine.

Release artifact hashes are published in **two** places — `README.md`
and the website's `download.html`. Any rebuild must update both or they
disagree. Verified in sync on September 1, 2026.

See `docs/Session_Log.md` (Sessions 36–38 for the road to 1.0, 67–74 for
the recovery-key work and the pre-tag review) for details
and `CHANGELOG.md` for the user-facing changelog under
`[1.0.0] — Unreleased (dogfooding)`.

---

## Key Documents

| Document | Purpose |
|----------|---------|
| `docs/Navigation_Map.md` | This file — codebase overview and context recovery |
| `docs/Session_Log.md` | Chronological record of sessions and decisions |
| `docs/Known_Issues.md` | Tracked open issues (e.g. intermittent slow Sentinel backup sync) + their instrumentation |
| `docs/Post_1_0_Backlog.md` | Post-1.0 items: packaging, tag, website, deferred work |
| `docs/Test_Coverage_Plan.md` | Tiered plan for the post-1.0 test-coverage expansion |
| `CHANGELOG.md` | User-facing changelog (Keep a Changelog format) |
| `docs/TESTING_CHECKLIST.md` | Manual testing checklist for release |
| `docs/Security_Audit.md` | Feb 4, 2026 pre-release security review (three rows corrected Sept 3; addendum points at the September review) |
| `docs/Security_Review_2026-09.md` | Sept 3, 2026 full security review — twenty findings, all fixed in Session 93 |
| `requirements.lock` | Pinned runtime set for packaged builds (review #19); regenerate after upgrading and re-running the suite |
| `docs/Backup_State_Management.md` | Backup state file design (Libram-style external state) |
| `../edgecase/docs/Backup_Rules.md` | Rules every backup system in the five sibling apps must obey (EdgeCase, MailRepo, Hermanubis, Libram, Daybook). Kept in the EdgeCase repo (https://github.com/rsembera/edgecase/blob/main/docs/Backup_Rules.md). Check before closing any backup, restore or pruning change, and check the same spot in the other four apps |
| `docs/Code_Quality_Review.md` | Jan 26 / Feb 17 code quality findings (most items closed) |
| `docs/Flagging_Plan.md` | Star/flag feature design |
| `docs/Stage_Thread_Plan.md` | Thread staging design |
| `docs/MailRepo_Project_Plan.md` | Original planning document (Jan 2026, historical) |
| `docs/archive/` | Completed plan docs: crypto refactor, bulk export, retention vault, V1 refactoring plans |

---

## Codebase Overview (~39,000 lines)

| Language | Files | Lines |
|----------|-------|-------|
| Python | 35 | 13,823 |
| JavaScript | 29 | 16,386 |
| CSS | 23 | 7,497 |
| HTML | 5 | 1,331 |
| **Total** | **92** | **39,037** |

Roughly doubled since the Feb 4, 2026 snapshot (was ~20,100 lines).
Largest growth: encryption refactor (Sessions 36–37), retention vault
(Session 35), PDF export pipeline (`core/pdf_export.py`), bulk export
(`api/exports.py`), and the frontend dispatch unification
(Sessions 37–38).

---

## Backend (Python — 13,929 lines)

### Root & packaging (`/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `main.py` | 329 | Command-line entry: `prepare_app()` runs the pre-flight checks (SQLCipher, pending restore, interrupted-state warnings) and builds the app; `main()` serves it with waitress and wires the checkpoint-and-backup shutdown |
| `launcher.py` | 370 | Packaged-app entry (Session 88): pywebview window around the server; archive under Application Support / XDG data; free-port pick; second instance refused; shutdown on window close; DesktopApi bridge (open_bytes, print_html) for what a webview cannot do |
| `setup_app.py` | 139 | py2app manifest — first-party code declared as packages; `install_requires` cleared so py2app builds from the venv |
| `packaging/bundle_dylibs.py` | 157 | Post-py2app pass: otool closure of WeasyPrint's and readpst's Homebrew libraries into Contents/Frameworks + Helpers, install-name rewrite, re-sign, leak check |
| `assets/icon.icns`, `packaging/icons/` | — | App icons rendered from `web/static/assets/icon.svg` (macOS .icns, Linux hicolor set) |

### Core (`/core/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `imap.py` | 1,511 | IMAP client: connect, auth, folders, batched header fetch (`fetch_headers_batch`, 100 UIDs per FETCH, keyed by UID in the response), MOVE/COPY + UID-scoped expunge, Gmail-aware delete (incl. batched set delete), CONDSTORE |
| `imap_pool.py` | 185 | One held, authenticated IMAP connection per account (`ImapPool.acquire` -> lease, `release`); per-account lock, NOOP probe + lazy reconnect, `close_all` on lock/exit, `evict` on account change (Session 97) |
| `pdf_export.py` | 804 | PDF export: per-email PDFs, attachment merging, WeasyPrint; email HTML is cleaned by `pdf_email_html.py` |
| `encryption.py` | 1,083 | Argon2id KDF + HKDF + AES-256-GCM (v2) plus the v3 envelope: random master wrapped under password and recovery key, each wrapper verified to open before the key file is written; MRC4 (Session 93): the envelope plus archive_id and an HMAC binding the halves, verified at every unwrap; backup-MAC and key-file-bind subkeys; lock hooks; work factor via argon2_parameters() — production everywhere, cheap only when the test suite's double guard (MAILREPO_FAST_KDF + MAILREPO_DATA_DIR) is met |
| `password_change.py` | 849 | Password change — v2 full re-encryption, v3 rewrap; recovery-key password reset (needs no unlocked session), recovery-key rotation, on-disk backup gate, interruption marker |
| `database.py` | 506 | SQLCipher connection, schema v5, FTS5, migrations, threading lock, hard refusal to open unencrypted |
| `keyfile_binding.py` | 131 | MRC4 rollback detection: records the current key file's tag in the encrypted settings table, refuses a rolled-back file at login, upgrades MRC3 → MRC4 in place (review #8a) |
| `master_rotation.py` | 359 | Master-key rotation: fresh master, re-encrypt files + credentials, rekey SQLCipher, new MRC4 key file with new recovery key; backup-gated, resumable, interruption marker (review #8b) |
| `pdf_email_html.py` | 322 | One email's HTML made safe to sit in a combined PDF: parsed with WeasyPrint's own parsers (tinyhtml5, tinycss2), written back balanced, every style rule confined to that email (Session 103) |
| `pst_temp.py` | 92 | PST conversion directories in the temp folder: create, recognise, remove; removed on unmount, lock, exit and launch (Session 103) |
| `pdf_fetcher.py` | 72 | The one WeasyPrint URL fetcher: `data:` always, `http(s):` on request, nothing from disk (review #3) |
| `crypto_migration_v3.py` | 306 | v2 → v3 migration: re-encrypt under a random master, resumable via wrapped-master state file |
| `pending_commit.py` | 212 | Commit resume: save/restore interrupted commits |
| `config.py` | 150 | Paths, constants, Flask config; state dir outside the app folder for the backup-location record |
| `sync_cache.py` | 124 | Two-layer IMAP folder cache (TTL + CONDSTORE/HIGHESTMODSEQ) |
| `__init__.py` | 30 | Module exports |
| `account_utils.py` | 18 | Shared account helpers (`is_gmail_host` — Gmail provider detection) |
| `purge.py` | 110 | Permanent folder deletion: `folder_tree_ids` + `purge_folders` (delete rows, then unlink message files). The one path behind trash delete, Empty Trash, vault delete and the automatic trash cleanup (Session 103) |
| `message_view.py` | 302 | The one message-view parser: bodies, inline images, ordered attachment list (`parse_message`, `view_fields`, `attachment_at`) and the linear-time `linkify_html`. Behind the live IMAP view, the archive viewer, the import preview and all three attachment-download routes (Session 103) |

### Web App (`/web/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `idle.py` | 226 | Process-level activity clock, idle-lock watchdog thread (skips while a backup or logout is running), logout claim, per-login id (review #1, #11) |
| `responses.py` | 88 | Attachment/EML response builder: inline allowlist, sandbox CSP, werkzeug-encoded filenames (review #2, #17) |
| `app.py` | 358 | Flask factory, blueprint registration, auth/CSRF middleware; `content_security_policy()` and `csp_mode()` for the page policy (Session 103) |

### Blueprints (`/web/blueprints/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `auth.py` | 1,708 | Setup, login, logout, rate limiting, session management; recovery-key verification + server-side handoff to a mandatory password reset (no session granted), v3 upgrade flow, rotation API, master-key rotation (page + one-time job + SSE progress + one-time done page); pre-login disaster-recovery routes (`/auth/restore`, scan, prepare, search, browse) gated on `_recovery_door_open()` — no archive, OR an unverified restore; both login paths vouch for restored data (clear the marker) and the login screens carry the restored-from-backup banner |
| `backups.py` | 305 | Backup/restore endpoints, folder picker |
| `main.py` | 127 | Page routes: index, create_archive, settings, `/launch-check` nonce echo for the desktop launcher, `/health` for the page heartbeat (public, does nothing) |

### API (`/web/blueprints/api/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `exports.py` | 1,203 | Bulk PDF/encrypted-ZIP export pipeline + SSE progress |
| `emails.py` | 694 | Archived email operations: view, move, delete, batch, download; folder listing carries per-subfolder tree counts |
| `filesystem.py` | 757 | File browser for imports, path validation, PST conversion |
| `imports.py` | 273 | Imported email: view, source, attachment (the old in-memory folder export was removed in Session 103) |
| `progress_commit.py` | 778 | SSE streaming for commit operations; batched Gmail deletes; unified post-action failure accounting + logging (Sessions 47/54/57); post-actions evict only acted-on UIDs from the folder cache (Session 97) |
| `folders.py` | 581 | Archive folder CRUD, trash, restore, vault, retention; `tree_email_counts()` is the single roll-up behind every folder size the app shows |
| `accounts.py` | 503 | IMAP account CRUD, Gmail auto-detection, folder listing |
| `commit.py` | 684 | Email/folder commit workflow |
| `email_parser.py` | 444 | Email parsing: headers, body, attachments, body text extraction |
| `progress_emails.py` | 316 | Folder listing stream: `cached` event first, TTL + CONDSTORE short-circuits, incremental sync in FETCH chunks; `refresh=true` reconciles keeping the cache, `rebuild=true` discards it (Session 97) |
| `settings.py` | 288 | App settings: timeout, retention, keepalive |
| `streaming.py` | 190 | Email-cache helpers: read/write rows, stale removal, `evict_cached_uids` after post-commit actions (Session 97) |
| `threads.py` | 138 | Thread search and staging endpoints |
| `progress.py` | 63 | Progress entry point (split into streams/state/handlers in Session 37) |

### Utilities (`/utils/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `backup.py` | 2,835 | Full/incremental backup (serialized on `backup_lock`; names claimed atomically; full chain_id derived from its filename), restore, retention, external state file (Libram-style), on-disk restore-chain verification, manifest sidecars stamped with the app identity and written to every backup destination, a durable record of backup locations kept outside the app folder, record-first location lookup (no disk search -- the folder picker covers unknown locations), filename-based chain reconstruction; unverified-restore marker (`data/.restore_unverified`, set by complete_restore, never inside a zip) |
| `log.py` | 51 | Logging setup, polling filter |
| `__init__.py` | 34 | Shell command runner, path utilities |

---

## Frontend (JavaScript — 16,386 lines)

### Entry Point & Shared

| File | Lines | What It Does |
|------|-------|--------------|
| `password-toggle.js` | 128 | Show/hide password toggle (Session 88): auto-wires password inputs; reserve computed inline from the button's measured band (Daybook PLAN.md 9ab — CSS reserves lose specificity fights silently); re-mask defers submit one painted frame |
| `desktop.js` | 102 | Desktop-shell bridge (Session 88): no-ops in a browser; in the packaged app routes open-in-new-tab, print, and same-origin _blank links through DesktopApi |
| `app.js` | 733 | Init, event listeners, rail nav, nav guards, template-bindings wiring |
| `template-bindings.js` | 145 | Single delegated handler for index.html data-tpl-action attrs (Session 38) |
| `delegate.js` | 116 | `bindActions(container, handlers)` helper for per-view delegation |
| `state.js` | 245 | Central state object; staged-item persistence (`persistStaged` / `restoreStaged`, the only writer); `isStagedInView` / `unstageInView` |
| `staged-key.js` | 63 | Keys for staged emails: source type + account/import + folder + id, since ids repeat across folders (Session 103). No DOM; tested in Node |
| `list-load.js` | 27 | `beginListLoad(state)`: guard that tells a mailbox load it has been superseded (Session 103). No DOM; tested in Node |
| `attachment-types.js` | 45 | Which attachments may be opened rather than saved; the extension decides. Must match OPENABLE_EXTENSIONS in launcher.py (Session 105) |
| `email-html.js` | 50 | `placeEmailHtml`: moves an email's parsed nodes into the viewer or print frame, without nested frames or connection hints; never re-serialises (Session 105) |
| `archive-paths.js` | 125 | Archive paths for staged folders: the IMAP server's own separator (`imapDelimiter`), converted-PST folders by mailbox path (`pstLogicalPath`), `computeArchivePaths`, `getFolderName` (Session 103). No DOM; tested in Node |
| `imap-tree.js` | 72 | `buildImapFolderTree`: the server's flat mailbox list as a tree; a level the server never listed is not selectable (Session 103). No DOM; tested in Node |
| `utils.js` | 86 | escapeHtml, formatDate, debounce, extractName |
| `modals.js` | 166 | Alert/confirm/prompt + canonical closeModal + registerModalCloseHandler |
| `toast.js` | 106 | showToast(message, type) — non-blocking status card, bottom centre, auto-dismiss (Session 94); modals stay for anything needing a decision |
| `recovery-key.js` | 131 | One-time recovery-key screen: copy / print / download, beforeunload guard |

### Views (`/js/views/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `mail.js` | 2,554 | Email viewing (IMAP/archive/import), search, viewer, keyboard nav; guarded list loads; sandboxed print frame |
| `settings.js` | 1,494 | Settings: appearance, accounts, security, recovery-key status + check + rotation, backup, reset |
| `review.js` | 1,081 | Review staged items, destination editing, commit |
| `backups.js` | 1,034 | Backup/restore UI, restore points, settings |
| `folder-selection.js` | 897 | Bulk folder staging from IMAP/imports |
| `vault.js` | 881 | Retention vault: move to vault, restore, permanent delete; subfolder links carry tree counts |
| `trash.js` | 785 | Trash view: deleted folders, emails, restore, purge |
| `folder-mgmt.js` | 648 | Manage folders: rename, color, create, delete |
| `starred.js` | 369 | Starred email view |
| `recover.js` | 342 | Pre-login disaster recovery: scan a backup folder, list restore points, stage a restore. Deliberately talks to nothing else — there is no session, database or settings when it runs |

### Components (`/js/components/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `export-modal.js` | 888 | Bulk export UI: scope picker, format (pdf/eml/mbox/both), scope-aware password, progress |
| `image-lightbox.js` | 315 | Click-to-zoom overlay for inline images and image attachments (Session 94); click targets are laid over the sandboxed body iframe from the parent, because WebKit runs no listeners inside a no-scripts frame |
| `email-list.js` | 800 | Email list rendering, selection, toolbar, filter input |
| `sidebar.js` | 696 | Sidebar: archive folders, IMAP folders, imports, resize |
| `imports.js` | 763 | Import mount/unmount, browse, folder/email display |
| `staging.js` | 470 | Staging workflow, destination picker, stage/unstage |
| `file-picker.js` | 438 | Filesystem browser modal for import file selection |
| `date-picker.js` | 405 | Date picker (ported from EdgeCase) for vault retention dates |
| `progress.js` | 375 | SSE progress modal for commit/import operations |
| `context-menu.js` | 288 | Right-click context menu for sidebar/folders |
| `folder-tree.js` | 265 | Reusable folder tree renderer |
| `custom-select.js` | 242 | Custom dropdown select component |
| `thread-stage.js` | 218 | Stage-entire-thread modal from email viewer |
| `move-email-modal.js` | 122 | Move archived emails between folders |

---

## CSS (7,497 lines)

| File | Lines | What It Does |
|------|-------|--------------|
| `shared.css` | 990 | Design tokens, buttons, forms, utilities, credential badges, restored-from-backup notice |
| `themes.css` | 318 | Five themes: Atlantic, Ember, Graphite, Obsidian, **Pine** (default) |
| `main.css` | 23 | Import hub for all module CSS |

Per-module stylesheets in `/css/modules/`: settings-view (606), backups-view (603),
email-list (599), modals (569), export (513), sidebar (441), vault (413),
review-view (325), email-viewer (332), folder-mgmt (320), content (293),
folder-selection (255), date-picker (242), trash (230), folder-tree (215),
layout (169), custom-select (121), progress (120), responsive (84),
context-menu (69).

---

## Templates (`/web/templates/`)

| File | Lines | What It Does |
|------|-------|--------------|
| `main/index.html` | 697 | Main dashboard (three-pane layout); all interactivity via data-tpl-action |
| `base.html` | 473 | Base layout, left rail, sidebar, content area, modals |
| `auth/login.html` | 95 | Login form; hidden username for password managers; includes the restored-from-backup banner |
| `auth/setup.html` | 76 | Master password setup; links to disaster recovery so a lost archive is not mistaken for a first run |
| `auth/recover.html` | 62 | Pre-login restore: backup-folder input, restore points, credential note |
| `main/create_archive.html` | 63 | First-run archive creation |
| `auth/_restored_banner.html` | 15 | Shared partial (first in the codebase): restore date + credential note on both login screens, "Restore a different backup" while unverified |

As of Session 38, `index.html` has zero inline onclick handlers. All
template interactivity dispatches through `template-bindings.js` via
`data-tpl-action` attributes.

---

## Data & Storage

```
/Users/rick/Applications/mailrepo/
├── data/
│   ├── mailrepo.db          # SQLCipher-encrypted database (key via Argon2id+HKDF)
│   ├── .salt                # "MRC2"[32B salt][AES-256-GCM verifier]
│   ├── .secret_key          # Flask session key (0o600 permissions)
│   └── .sync_cache.db       # Plaintext SQLite for IMAP folder cache
├── archive/
│   └── {folder_id}/
│       └── {account}_{uid}.eml.enc   # AES-256-GCM encrypted (per-file nonce, version 0x02)
├── backups/
│   ├── .backup_state.json   # Backup state (mtime/size hashes, cycle position)
│   ├── full_*.zip
│   └── incr_*.zip
└── config/                  # Reserved
```

Per-file encryption format:
- Byte 0: version (0x02)
- Bytes 1–12: 12-byte random GCM nonce
- Bytes 13+: AES-256-GCM ciphertext + auth tag

Forward infrastructure for v3: bump to `MRC3` / `0x03` / HKDF info `.v3`
so a future KDF/cipher change derives cryptographically distinct keys
even if the master password collides across versions.

---

## Database Schema (v5)

```sql
accounts        (id, name, email, provider, credentials_encrypted,
                 cached_folders, cached_folders_at, created_at, last_sync,
                 UNIQUE(email, provider))
                 -- IMAP server/port live inside credentials_encrypted (JSON),
                 -- not as columns; is_gmail is derived at runtime from the
                 -- decrypted creds host (see api/accounts.py).
folders         (id, name, parent_id, retention_days, retention_date, color,
                 deleted_at, created_at)
messages        (id, folder_id, original_folder_id, source_account_id,
                 message_id, subject, sender, recipients, date, filepath,
                 body_text, deleted_at, flagged_at, filed_at)
messages_fts    -- FTS5 virtual table over (subject, sender, recipients, body_text)
settings        (key, value)
pending_commit  (id, commit_id, item_type, item_data, destination_folder_id,
                 source_action, status, created_at, updated_at)
email_cache     (id, account_id, folder_name, uid, uidvalidity, subject, sender,
                 recipients, date, message_id, cached_at,
                 UNIQUE(account_id, folder_name, uid, uidvalidity))
```

Notable indexes: `idx_folders_retention` (vault queries),
`idx_messages_message_id` (thread lookups), `idx_pending_commit_id`
(commit resume).

---

## How to Run

```bash
cd /Users/rick/Applications/mailrepo
source venv/bin/activate
python main.py
# Opens at http://127.0.0.1:5050
```

### Linting

Python is covered by `ruff check .`. The frontend has no automated tests
at all — no Python test executes any JavaScript — so ESLint's `no-undef`
is its only safety net. Run it before committing UI changes:

```bash
npx --yes eslint@9 --no-config-lookup -c eslint.config.mjs \
  "web/static/js/**/*.js" --ignore-pattern "**/lucide.min.js"
```

Baseline is 0 errors, 64 warnings. Any new **error** is a real bug; the
first run of this found a `ReferenceError` that had been shipping.

### First Run

1. Create master password (12+ characters; Argon2id-derived master key)
2. Create first archive folder
3. Settings → Add IMAP account (Gmail auto-detected from server hostname)
4. Browse emails, stage to folders, review, commit

### Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `MAILREPO_DATA_DIR` | `./data` | Database and salt location |
| `MAILREPO_DEBUG` | `False` | Enable Flask debug mode |

---

## Test Suite (1,201 tests)

| File | Coverage |
|------|----------|
| `tests/test_packaging_manifest.py` | Drift alarm for `setup_app.py`: imports the app for real and fails on any undeclared third-party package; user-data dirs never bundled; load-bearing native packages named; launcher is the entry point (13 tests, Session 88) |
| `tests/test_kdf_cost.py` | The KDF work factor: production Argon2id numbers pinned as literals, the cheap path requiring both env vars (flag alone useless, sandbox alone useless), and a full-cost v3 round trip + a timing floor proving production derivation still works and is still expensive — the two things the fast suite can no longer speak to (8 tests, Session 81) |
| `tests/test_unverified_restore.py` | The unverified-restore marker: set by complete_restore (with the credential note carried through), never inside any zip, survives a relaunch, recovery door open while it stands and closed on either side of it, both login paths clearing it (password, verified recovery key) and both failure paths not, the login banner surviving failed attempts, second restore from the unverified state taking its safety copy; isolation tripwire on the marker path; all guards proved mutation-capable (22 tests, Session 80) |
| `tests/test_recovery_key_web.py` | Recovery-key web flow end to end: setup shows the key (and never puts it in the session), recovery login, post-recovery password reset (incl. gating to recovery-login sessions and CSRF), v3 upgrade flow (incl. stale-backup-with-no-changes and CSRF), post-upgrade redirect destination, rotation API + CSRF (31 tests, Sessions 68–70) |
| `tests/test_crypto_migration_v3.py` | v2 → v3 envelope migration: content survives, readable under both credentials, interrupted migration re-runs to completion, resume state halts rather than minting a new master; v3 password change as rewrap; recovery-key rotation; wrappers verified to open before the key file is written (49 tests, Session 76) |
| `tests/test_recovery_key.py` | v3 envelope: recovery-key format and parse tolerance, wrapping structure, unlock by either credential yielding identical keys, tamper detection, independent rewrap of each wrapper (40 tests, Session 68) |
| `tests/test_restore.py` | Restore path: staged files decrypt to original plaintext, backup carries its own key material, incremental chains and deletion propagation, staging-is-not-production, complete/cancel, chain verification, restore-point credential labelling; plus Session 74 regressions — delete-then-recreate, missing mid-chain incremental, filename collisions, safety-backup visibility and location, retention refusing to prune when the kept chain is broken (41 tests, Sessions 68–74) |
| `tests/test_disaster_recovery.py` | Recovery with no archive to log in to: manifest sidecars written to every backup destination and surviving an unwritable one, folder discovery via sidecar or filename reconstruction, chain-reconstruction rules (incrementals join the preceding full, a new full starts a chain, orphans dropped, chronological not lexical ordering), credential note when no key file remains, route gates (public with no archive, closed once one is vouched for, open again for an unverified restore, CSRF), the full loop from total loss to decryptable mail, and a vanished backup destination not being recreated by the sidecar write (64 tests, Sessions 77-80, 85) |
| `tests/test_auth.py` | Auth boundary: setup, login + rate-limit lockout, logout (incl. sessionless logout never reaching the handler, Session 96), CSRF enforcement, password-change job-id handoff end-to-end (22 tests, Session 40) |
| `tests/test_encryption.py` | v2 `Encryption` lifecycle: init / unlock / lock / wrong-password (no v1 code remains) |
| `tests/test_encryption_v2.py` | v2 encryption: Argon2id, HKDF, AES-256-GCM, file/DB round-trip |
| `tests/test_password_change.py` | v2-native password change; on-disk backup gate (missing/truncated/zero-byte) + interruption marker lifecycle (23 tests, Session 67) |
| `tests/test_reencryption_verify.py` | Rotation / upgrade / v2 password change check their work: late files converted, encrypt gate, self-check before replace, stub files, database rekey proven, key file read back, crash after the key file lands (16 tests, Session 103) |
| `tests/test_backup_concurrency.py` | Two fulls in one second get distinct chains and reconstruct to the same ids; atomic name claim never touches a colliding zip and leaves no partial on failure; concurrent backups serialize with nothing orphaned; duplicate or post-lock logout skips the backup check; watchdog never locks mid-backup or mid-logout (13 tests, Session 96) |
| `tests/test_backup_snapshot.py` | The database in a backup opens: backups taken under concurrent writes pass `integrity_check`, commits still in the WAL are included, a damaged copy is refused (6 tests, Session 103) |
| `tests/test_backup.py` | Backup: state-file round-trip + corruption degrade, change detection, WAL-checkpoint no-op, interrupted-backup baseline safety (17 tests, Session 39) |
| `tests/test_pending_commit.py` | Commit-resume state machine: session creation, status transitions, resume detection, post-action filtering, clear/discard (19 tests, Session 39) |
| `tests/test_database.py` | Schema, migrations, FTS5 |
| `tests/test_database_threading.py` | Concurrent access, RLock behavior |
| `tests/test_email_parser.py` | Header/body/attachment parsing |
| `tests/test_api_folders.py` | Folder CRUD via API; Retention Vault accepts arbitrary retention periods, not just the UI presets; per-subfolder tree counts so a folder holding only subfolders does not read as empty, in the archive and the vault alike (20 tests) |
| `tests/test_api_emails.py` | Emails API: FTS search (folder scoping, subfolder toggle, trash exclusion), folder listing, decrypt-and-parse viewer + raw source via real encrypted fixtures, soft-delete/restore (incl. needs-destination 409), permanent delete, flagging, move (28 tests, Session 41) |
| `tests/test_api_imports.py` | Import + export API: mbox/eml scan + import validation, single-.eml import round-trip, import-email content + attachment from disk, unencrypted-ZIP folder export decrypt round-trip (19 tests, Session 41) |
| `tests/test_api_accounts.py` | Accounts API: listing + runtime `is_gmail` detection, create/update validation, no-password update, cached-folder fast path, delete, server detection (23 tests, Session 41) |
| `tests/test_commit.py` | Commit helpers (archive-folder-from-path, duplicate detection, summary, post-action key parsing, atomic save + orphan cleanup) + SSE `/api/commit/stream` empty-guard and import round-trip (29 tests, Sessions 41/97) |
| `tests/test_commit_safety.py` | A duplicate is the same message, not the same Message-ID; archive writes are complete, flushed for IMAP sources, cleaned up on failure and read back (11 tests, Session 103) |
| `tests/test_message_view.py` | Listing and download agree on every route; attachment rules (inline disposition, referenced/unreferenced CID images, attached messages, bare PDF); linkify incl. hostile markup in linear time; fetch without `\\Seen` (Session 103) |
| `tests/test_search_text.py` | Search text: entities decoded, 200,000-character limit, reindex commits, one-time background reindex (Session 103) |
| `tests/test_idle_busy.py` | Idle lock waits for running work and restarts its clock after; session does not expire under a job; lock drops the database key (Session 103) |
| `tests/test_backup_cycle.py` | `run_due_backup` / `finish_backup`: retention, post-backup command, check recorded; app exit uses the shared cycle and does nothing after a lock (Session 103) |
| `tests/test_export_counts.py` | Zip and mbox exports report what was written and what was left out (Session 103) |
| `tests/test_import_bytes.py` | mbox read as the original bytes, lazily, from one open mailbox; `.emlx` delimited by its byte count (Session 103) |
| `tests/test_second_pass.py` | Restore completion (moved not copied, stale state cleared, re-runnable), launch notices on the login screen, restored-database check, reset, PDF export attachments / ordering / skipped count, mbox folder names (20 tests, Session 103) |
| `tests/test_prerelease_review.py` | The December 2026 pre-release reviews (F1-F9, N1-N5, R1): crashes at each step of a rotation, backups across rotations, damaged database, attachments, trashed destinations, Gmail mixed actions, the recovery key shown after a rotation (Session 105) |
| `tests/test_frontend_js.py` | Front end: runs `tests/js/*.test.mjs` in Node when Node 22.7+ is installed, plus checks on the JavaScript source that run everywhere (30 tests, Session 103) |
| `tests/js/*.test.mjs` | Node test-runner files (`node --test tests/js/*.test.mjs`): staged keys and persistence, list-load guard, archive paths, IMAP tree, commit progress stream, confirm dialog labels (47 tests, Session 103) |
| `tests/test_pdf_email_html.py` | PDF export: what follows an email stays outside it, every style rule confined, positions, removed elements, escaping; rendered exports still show the cover and the next email (117 tests, Session 103) |
| `tests/test_pst_temp.py` | PST conversion directories: symlinked temp folder, cleanup route accepts only its own, lock / exit / launch removal, read-file route gone (15 tests, Session 103) |
| `tests/test_csp.py` | Page Content-Security-Policy: no inline script without this request's nonce, templates and scripts free of inline handlers, attachments keep their own policy, desktop report-only, MAILREPO_CSP switch (18 tests, Session 103) |
| `tests/test_commit_durability.py` | Folder commit: archive rows are committed before the server post-action starts (Session 103) |
| `tests/test_purge.py` | Permanent deletion removes the files: automatic trash cleanup, folder tree, Empty Trash, vault batch delete (7 tests, Session 103) |
| `tests/test_folder_cache_sync.py` | IMAP folder cache vs server: an emptied folder shows empty; chunked stale removal (Session 103) |
| `tests/test_api_threads.py` | Thread-discovery request validation before IMAP connect (6 tests, Session 41) |
| `tests/test_api_settings.py` | Settings API: validated retention/timeout/thread-size endpoints, session-status, keepalive, reset-database guards (14 tests, Session 41) |
| `tests/test_api_exports.py` | Export pipeline: scope resolution (folder/messages/search + subfolders + FTS), job state machine (save-to-disk, disambiguation, TTL GC), plain + AES-256 ZIP decrypt round-trips, endpoint contracts (39 tests, Session 42) |
| `tests/test_sync_cache.py` | Sync-cache state + TTL freshness logic, and the pure `IMAP.detect_server` domain lookup (14 tests, Session 42) |
| `tests/test_imap.py` | `core/imap.py` dispatch logic via a mocked connection (no real IMAP): MOVE-vs-COPY, UID-scoped vs bare expunge, COPYUID parsing, Gmail delete-via-trash, spam-folder resolution, call-site contract, batched header fetch parsing/chunking (39 tests, Sessions 45/97) |
| `tests/test_imap_pool.py` | `core/imap_pool.py`: reuse, folder-cache reset, dead-connection reconnect, lock release on connect failure, same-account queueing, acquire timeout, close on `Encryption.lock()`, evict (10 tests, Session 97) |
| `tests/test_progress_emails.py` | `/api/accounts/<id>/emails/stream`: TTL serve, `refresh=true` keeps cache and fetches only new UIDs, `rebuild=true` refetches all, CONDSTORE short-circuit, `cached` event ordering (7 tests, Session 97) |
| `tests/test_account_utils.py` | `is_gmail_host` host detection (4 tests, Session 45) |
| `tests/test_commit_dispatch.py` | Post-commit dispatch: Gmail vs standard delete routing, per-iteration source re-select over multiple UIDs (2 tests, Session 45) |

Run with `pytest -q` from project root.

---

## Frontend Dispatch Model

As of Session 38 the codebase uses a uniform two-layer dispatch model:

1. **Per-view delegation** via `bindActions(container, handlers, eventTypes)`
   in `web/static/js/delegate.js`. Each view binds its handlers on a
   view-specific child wrapper (e.g. `.starred-view-root`, `.trash-view-root`)
   so the listener dies with the view when another render replaces
   `emailList`'s `innerHTML`. Resolves nested clickables via
   `closest('[data-action]')`.

2. **Template-level delegation** via `template-bindings.js`. A single
   click listener on `document.body` resolves `data-tpl-action` attributes
   in `index.html` to ES-imported functions. Args via data attributes:
   `data-modal-id` (closeModal), `data-direction` (viewerNavigate),
   `data-confirm` (resolveConfirm), `data-prompt-cancel` (resolvePrompt
   cancel branch), `data-rail-view` (jump to a rail tab).

No remaining inline `onclick` attributes anywhere in the codebase.
Two intentional `window.X` assignments remain: `getMountedImports`
(cross-module lazy reference) and `skipBeforeUnloadWarning` (internal
self-reference in app.js). Plus `mailrepoLogout` in base.html, which is
a template-scoped helper rather than a module export — logout is
POST-only, so the template needs a way to submit it.

`pendingMoveEmailIds` was a third cross-module global until Session 74;
it is now a module-local in `move-email-modal.js` with an exported
setter, the `staging.js` pattern.

---

## If Chat Context Disappears

1. Read this file first.
2. Read `docs/Session_Log.md` — most recent sessions are 67–68 (Aug 9,
   restore drill + v3 envelope encryption with recovery keys), 69–71
   (Aug 9–10, restore-point credential labelling, retention fix,
   recovery-key design), 72–73 (Aug 11, recovery key becomes a password
   reset rather than a credential; verify-without-using), and 74
   (Aug 11, pre-tag adversarial review and fixes).
3. Read `docs/Post_1_0_Backlog.md` for what's still open.
4. `git log --oneline -20` to see recent commits.
5. Run `python main.py` to see current state.
