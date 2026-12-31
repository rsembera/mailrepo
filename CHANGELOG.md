# Changelog

All notable changes to MailRepo will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Fixed

- **A backup that fails is no longer silent.** Automatic backups run at logout
  and when MailRepo closes, and a failure went only to the log. The main window
  now says so, with the reason and the date it began, until a backup works. It
  also says when the command that runs after a backup failed.
- An old backup that cannot be deleted no longer counts as a failed backup.
- **A backup taken during a key rotation could miss a message.** If a
  message file was replaced while a full backup was running, the backup held
  the old version, was recorded as holding the new one, and no later
  incremental corrected it. After a rotation, restoring that backup left the
  message unreadable. The next full backup (every seven days) puts it right.
  Backups now record exactly what they copied, and wait for a key change to
  finish.
- **Only one key rotation can run at a time.** The rotation page offered its
  button again when it lost contact with a rotation that was still running.

---

## [1.1.0] — 2026-12-26

**The last release with installers.** Later versions will be source code
only. If you have 1.0.0, please update: in 1.0.0 a crafted email can run
script inside the app. The macOS app now needs macOS 27.2.

### Security

- **Updated libraries (Session 105).** WeasyPrint, Pillow, Brotli, pypdf
  and Werkzeug had known security holes. Two could be reached by a
  crafted email when it was exported to PDF or printed.
- **"Open" on an attachment goes by its real file type (Session 105).**
  An attachment could call itself a PDF and carry a file type that runs
  commands when opened. Only documents and images can be opened now;
  anything else can still be saved.
- **Finishing an interrupted key rotation locks the old password out
  (Session 105).** The unfinished rotation is completed and then the
  archive is rotated once more, so a backup made in between is no way in.
- Opening an email no longer lets Chrome contact a server the email
  names in a nested frame (Session 105).

- **The idle lock no longer depends on the page alone (Session 103).**
  The app's own three-second "is the server there?" check was being
  counted as you using it, so the server never saw the archive as
  idle while a window was open; the lock relied on a timer in the page
  itself. The check no longer counts as activity.

- **A PDF export shows what the archive holds (Session 103).** One
  email's HTML or styling could change the rest of a combined PDF:
  blank the cover page and the other emails, or stamp content on every
  page. Badly formed newsletters did some of this by accident. Each
  email is now confined to its own part of the document.
- **The app's pages only run the app's own scripts (Session 103).** A
  Content-Security-Policy stops anything injected into a page from
  running, in the desktop app and in a browser alike.
- **Converted PST files are removed (Session 103).** A PST import is
  converted to plain-text mailbox files in the temp folder. On macOS
  they were never removed until the next launch. They now go when the
  import is unmounted, when the archive locks, and at exit.
- Removed an unused route that returned any file on the machine as
  text (Session 103).

- **Email content can no longer run script in the app (Session 103).**
  Three paths let a crafted message do so: a `Date` header containing
  markup, shown in the mailbox list; "Copy as reply" on an HTML email;
  and Print in browser mode. All three are closed. Print now also
  follows the viewer's rule for remote images: none are fetched unless
  you pressed "Load remote content".

### Changed

- Removed the old in-memory folder export route and its unused front-end code; exports go through the export dialog (Session 103).
- The About box shows the running version.
- Removed the unused legacy importer (`core/importer.py`) and its `/api/import/mbox/scan` route (Session 103).

### Added
- **Folder loading behaves like a mail client (Session 97).** Opening an
  IMAP folder now shows the cached list immediately and checks the
  server in the background; the header line reports "checking for new
  mail" and then the count. The app holds one authenticated IMAP
  connection per account and reuses it across clicks instead of logging
  in afresh each time, reconnecting on its own if the server dropped it.
  New headers are fetched in batches of 100 per command rather than one
  message per round trip, so a folder of several hundred messages loads
  in seconds. The Refresh button reconciles against the server while
  keeping the cache (only new messages are downloaded); Shift-click
  Refresh discards the folder cache and rebuilds it.
- **Folder clicks always check the server (Session 98).** The window in
  which a folder was served from cache without asking the server is now
  10 seconds (was 2 minutes). The longer window predated the held
  connection and had become a blind spot: mail that arrived in it was
  not shown and nothing said so.
- **Click-to-zoom on images (Session 94).** Inline images in an email
  body and image attachments open in an in-app lightbox: fit-to-window,
  a 1:1 toggle for large images, download, and open-in-default-app in
  the desktop build. Hover shows a border and magnifier badge; Esc or a
  click outside closes. Image attachments get a Preview button in place
  of "Open in new tab". The body frame's sandbox is unchanged — WebKit
  refuses to run listeners inside a no-scripts frame, so the click
  targets are laid over the frame from the parent page instead.
- **mbox export (Session 94).** A fourth export format: one standard
  mailbox file of the selected messages in date order, for importing
  straight into Apple Mail (File › Import Mailboxes › Files in mbox
  format) or Thunderbird. Messages are untouched apart from the line
  ending and `From `-line conventions the format requires; folder
  structure is flattened since one file is one mailbox. Works with the
  export password (wrapped in the AES-256 ZIP).
- **Toast notifications (Session 94).** Successes, validation nudges and
  routine failures now appear as a small self-dismissing card at the
  bottom of the window instead of a dialog that needs a click — 67 of
  the 81 alerts. Dialogs remain for anything that has to be read and
  acted on (import and commit failures, thread lookup problems,
  "Restore prepared"), and for every confirmation.
- **Desktop app shell (Session 88).** MailRepo can now be built as a
  macOS application: a native window around the same server the
  command line runs, with the archive kept in the standard
  application-data folder, one instance at a time, and the usual
  backup-and-checkpoint on close. App icons for macOS and Linux are
  generated from the vector mark, and the installer image shows the
  usual drag-to-Applications layout. Not yet shipped — the build still
  has to be signed and notarized.
- **View source on import previews (Session 88).** Inspect an email's
  raw headers before deciding to archive it, not only after.

- **Show/hide password toggle (Session 88).** An eye button on every
  password field — setup, login, recovery, password change, account
  setup. A mistyped master password costs a full key-derivation wait,
  so being able to check before submitting matters here more than in
  most apps. The field always re-masks the moment you submit.

### Fixed

- **An interrupted master-key rotation says so (Session 105).** If the
  power went out partway, the archive opened normally, some mail did
  not, and nothing explained it; a backup made in that state could not
  recover it. The login screen now says what to do, backups carry what
  is needed to finish, and a crash at the very last step is repaired at
  the next login.
- **Rotating the master key shows the new recovery key (Session 105).**
  The page opened without it and said it was no longer available.
- **Backups made before a rotation can be restored (Session 105).** They
  were refused as "modified".
- **A damaged database no longer locks you out (Session 105).** Login
  and the recovery key both explain the problem and offer Restore.
- **Mail is not filed into the trash (Session 105).** Mail staged for a
  folder that was then trashed is refused, and stays on the server.
- **Permanently deleting a folder after a discarded commit works
  (Session 105).** It removed the mail and then failed.
- **Gmail: mixed actions in one commit (Session 105).** After a single
  "delete", a following "archive" or "trash" could act on a different
  message.
- **PDFs from the Mac app use ordinary fonts on every Mac (Session 105).**
  Without Homebrew, an email that names no font was exported in a rounded
  Japanese typeface.
- Settings that fail to save say so. The restore screen asks for
  confirmation in the app's own dialog. The box above an email list says
  that it filters by sender and subject; Search Archive searches the full
  text (Session 105).
- **The login page is recognisable to password managers (Session 104).**
  After macOS 27.2.1, Safari stopped offering the saved master
  password on the login page. The form now carries a hidden username,
  as EdgeCase's does. A password saved before this change needs its
  username set to `mailrepo` in Passwords once, or saving again.
- **PST imports archive their mail (Session 103).** Staging the folders
  of a PST import created the folders in the archive, filed nothing in
  them, and reported success. The mail is filed now, under each
  folder's own name and arrangement. A PST's folders are also listed
  in the sidebar, so they can be browsed and staged email by email.
- A parent mail folder that exists only as part of other folders'
  names is no longer offered as a folder to open or stage; dropdowns
  no longer need a second click after another one was open; a preset
  retention period ends at the start of its day, like a date picked
  from the calendar (Session 103).

- **Editing an account keeps your changes (Session 103).** Changing an
  account's server, port or email address without retyping the
  password said "updated" and changed nothing that mattered: the
  server change was dropped, and a new address was shown while the old
  one was still used to sign in. The form now opens on the stored
  settings, any change is tested against the server before it is
  kept, and a change that does not connect is refused.

- **Folder trees from "."-separated mail servers (Session 103).**
  Staging whole folders from a server that separates levels with "."
  (many Dovecot and Courier hosts) kept each folder but lost the
  arrangement, naming them by their full path. The tree is kept now.
- **Search leaves out the trash (Session 103).** Search results, and
  an export of them, included mail in trashed folders. The results
  list also says when it is showing only the newest 100 of more.
- **Imports say what they could not read (Session 103).** `.eml` files
  and PST folders that failed to parse were left out without a word.
  PST conversion is allowed thirty minutes instead of five.
- **Lists show what the server did (Session 103).** Moving selected
  emails to trash, or emptying trashed emails, cleared them from the
  list even when a deletion failed.
- Unmounting a PST import unstages what was staged from it, since its
  files go with it (Session 103).

- **Staging keeps folders apart (Session 103).** A message could show
  as already staged, and be skipped by "Stage thread", because a
  different message with the same number in another folder or account
  was staged. And if you opened one mailbox folder and then another
  while the first was still checking the server, the first folder's
  messages could appear under the second folder's name and be staged
  from the wrong place. Both are fixed.
- **Unstaged emails stay unstaged (Session 103).** Emails removed from
  the staged list could reappear after the page reloaded.
- **Folders with an apostrophe in the name (Session 103)** can be
  selected for staging, unstaged from Review, and reached from the
  breadcrumb trail.
- **Confirmation buttons say what they do (Session 103).** Several
  dialogs showed OK / Cancel in place of their own labels; the prompt
  to resume an interrupted commit now reads Resume / Discard, and
  destructive confirmations are red again.
- **The "on server" choice in Review (Session 103)** (leave, archive,
  trash, delete) starts at "Leave in place" for every commit instead
  of remembering the last one.
- An HTML email consisting only of a picture is shown instead of
  "(No content)"; "Copy as reply" confirms the copy again; a commit
  error reported by the server is no longer replaced by "connection
  lost" (Session 103).

- **Backups always hold a database that opens (Session 103).** A backup
  taken while mail was being archived could contain a damaged database:
  the live file was zipped while another thread was still writing to
  it, and neither the zip check nor the integrity tag could see the
  damage. Every backup now copies the database while it is held still,
  checks the copy, and zips the copy. Backups also no longer depend on
  the caller having flushed recent changes first; the backups taken
  before a master-key rotation and before the recovery-key upgrade had
  not.
- **Key rotation, the recovery-key upgrade and the v2 password change
  check that the re-encryption worked (Session 103).** Each file is
  proven to open under the new key before it replaces the original;
  the whole archive is checked again before the point of no return,
  which also picks up any message that arrived while the work was
  running; the database must open with its new key before a key file
  is written; and the key file is read back from disk. Nothing can be
  archived while keys are changing. The progress bar shows a
  "Checking" phase.
- **A crash at the very end of a master-key rotation no longer locks
  you out (Session 103).** In one narrow window the next login was
  refused with a "key file replaced" message although nothing was
  wrong, and a later rotation could not start. Both are fixed.
- **An empty leftover file no longer blocks key rotation (Session
  103).** A failed write could leave an empty archive file that every
  later rotation stopped on.
- **A message is only treated as a duplicate if it is the same message
  (Session 103).** Duplicate detection compared the Message-ID alone,
  which the sender chooses. A different message carrying an id already
  in the folder was skipped, and then removed from the server if the
  commit was set to delete, trash or archive. The content is now
  compared.
- **Archived mail is confirmed on disk before the server copy is
  touched (Session 103).** Archive files are written in full, flushed
  to disk when they come from a mail server, read back and decrypted
  before they count as archived, and removed if anything fails. A
  folder commit also saves its last few rows before it starts removing
  mail from the server.
- **Automatic trash cleanup removes the files (Session 103).** Folders
  removed by the "empty trash after N days" setting had their entries
  deleted and their encrypted message files left on disk, where they
  kept going into backups. Manual deletion was not affected.
- **A folder emptied on the server shows as empty (Session 103).** It
  used to keep listing its cached messages.
- **The attachment you click is the attachment you get (Session 103).**
  In the live view of a mail account, clicking one attachment could
  download a different one. Every view of a message (mail account,
  archive, import preview) now builds its attachment list the same way
  and downloads from that same list. Attachments that Apple Mail sends
  "inline", forwarded messages attached as files, and messages that are
  nothing but a PDF or an image now all show their attachments. An
  attached message opens as its own .eml instead of having its text
  merged into the message it came with.
- **A crafted email can no longer freeze the app (Session 103).** Turning
  plain web addresses into links took half a minute on a 200 KB message
  built to provoke it, and nothing else could run meanwhile. It is now
  instant, and it no longer rewrites addresses inside a message's own
  style rules.
- **A folder whose first load was interrupted now loads completely
  (Session 103).** Clicking away from a large mail-account folder while
  it was loading left it showing only its newest messages, for good.
- **MailRepo no longer marks mail as read on the server (Session 103).**
  Viewing or archiving a message used to set it as read in your mail
  account.
- **Search finds accented words in HTML mail, and text deep in long
  messages (Session 103).** Words written with HTML codes for accents
  ("caf&eacute;") were indexed without them, and only the first 10,000
  characters of a message were searchable. The limit is now 200,000.
  Mail already in the archive is re-read once, in the background, after
  your next login.
- **The idle lock waits for work in progress (Session 103).** A long
  commit, export or key rotation left running unattended was cut off
  when the idle timeout arrived. The lock now waits until the work is
  done, then counts a full timeout from there.
- **Locking the archive drops the database key as well (Session 103).**
- **Closing the app runs the same backup routine as logging out
  (Session 103).** It had been skipping the clean-up of old backups, and
  a post-backup command that timed out could be left running.
- **Exports say how many emails they contain (Session 103).** If any of
  the selected emails could not be read, the export says how many were
  left out instead of silently omitting them.
- **Imported mail is stored exactly as it is in the source file
  (Session 103).** Importing from an mbox file used to rewrite line
  endings. Large mbox files are now read one message at a time, and an
  mbox that cannot be opened is reported as an error instead of
  appearing as an empty folder.
- **Warnings at launch now appear on the login screen (Session 103).**
  If a password change or key rotation was interrupted, if the key file
  is present but the database is missing, or if a restore could not be
  completed, MailRepo used to say so only in a terminal window, which
  the desktop app does not have. The login screen now shows the
  explanation.
- **Restoring a backup is safer and needs less disk space (Session
  103).** Restored files are moved into place instead of copied, so a
  restore no longer needs room for a second copy of the archive and
  cannot stop halfway for lack of space. Restoring to a point when the
  archive was empty now empties it. Warnings and sync information that
  belonged to the replaced archive are cleared. On the first login
  after a restore the database is checked, and you are told if it is
  damaged.
- **A commit that could not archive everything says so and stays on
  screen (Session 103).** Failures used to appear in a brief green
  notice. They now open a dialog listing what was not archived and why.
- **PDF exports list every attachment, in the right order (Session
  103).** Some image attachments were left out of the PDF's attachment
  list; emails sent from different time zones could appear out of
  order; and an export now says if any selected emails are missing
  from it.
- **Importing a folder with an accented name from an mbox file (Session
  103).** It showed its emails in the list and then archived none.
- **Reset Database (Session 103).** After a reset and a fresh setup in
  the same session, a new mail account could be shown the previous
  account's mailbox. Connections and leftover warnings are now cleared.
- **Folder lists from unusual mail servers (Session 103).** A folder
  name sent in one less common form made the whole folder list fail;
  servers with no folder separator lost folders; names containing a
  quote or backslash could not be opened.
- **Archiving no longer forces a full re-download of the folder
  (Session 97).** Every post-commit action (archive, trash, delete)
  wiped the whole source folder's cached listing, so the next view
  re-fetched every remaining message one at a time; because sessions
  usually end with a commit this also showed up as "it reloads
  everything when I log in." Only the acted-on messages are now removed
  from the cache. Also: a stale cached UID no longer blocks fetching
  newer messages (the high-water mark is recomputed after stale rows are
  dropped).
- **Declared macOS floor corrected to 26 for 1.0.0** (1.1.0 needs 27.2). The bundled Python and
  the WeasyPrint/readpst native libraries come from Homebrew and are
  built for macOS 26, so the app cannot launch on anything older.
  `LSMinimumSystemVersion` said 11.0 and the README said 11+, which let
  the 1.0.0 DMG install on Big Sur through Sequoia and then fail at
  launch. Both now say 26. Lowering the real floor is a build-pipeline
  job (python.org Python plus a low-target native stack) and is not
  done here.
- **Backups: two fulls in one second, concurrent backups, double logout
  (Session 96).** Ported from the EdgeCase/Hermanubis backup audit.
  A full backup's chain id was stamped to the second separately from its
  (already disambiguated) filename, so two fulls in one second shared a
  chain: the first vanished from restore points and its incrementals were
  attributed to the second. The chain id now comes from the filename;
  existing backups keep their ids. Backup names are now claimed atomically,
  so a failed backup can only clean up its own file — never another zip
  that raced it for the same name — and no partial zip is left behind on
  any failure. Backup creation and every manifest update now run one at a
  time, so a manual backup overlapping a logout or shutdown backup no
  longer drops one of them from the manifest. A duplicate logout (timeout
  countdown plus Log Out, or a double submit) no longer runs a second
  backup check and post-backup command, and the idle lock no longer fires
  in the middle of a backup or a logout — it waits for the next tick.
  New backup zips are 0600.
- **Rotate-master-key page no longer loses the new recovery key on
  refresh (Session 94).** The key was shown once and forgotten on first
  read, so refreshing mid-copy destroyed the only copy. It now stays
  until the acknowledgement checkbox is confirmed, with a 30-minute
  backstop — the same pattern EdgeCase uses.
- **HTML emails no longer grow a huge blank area below the content
  (Session 92).** The viewer sized its frame in a way that could only
  ever grow, and re-measured every time it grew. Emails whose own styles
  stretch the body to full height — most marketing and Outlook templates
  — fed that back on itself, and the frame ran away to tens of thousands
  of pixels of empty space. The content is now measured on its own
  terms, and the one case that can still push back (viewport units) is
  given a short leash.
- **Screenshots no longer show a sliver of desktop (Session 91).** The
  four README and website screenshots were captured three pixels wider
  than the app window, catching a strip of the desktop behind its right
  edge. Cropped to the window. The app UI itself was never clipped.
- **Large commits no longer falsely report "connection lost" (Session
  89).** The progress stream's parser could drop the final completion
  event depending on how the platform delivered network reads; the
  commit succeeded but the app reported failure. Found on Linux,
  fixable everywhere.
- **Retrying a commit can no longer duplicate emails that lack a
  Message-ID (Session 89).** Such emails are now identified by a
  fingerprint of their content, so a retry files nothing twice.
- **Unmount button size (Session 88).** The × next to a mounted import
  now matches the sidebar's compact icons instead of towering over them.
- **Folder picker no longer jumps (Session 88).** Selecting a folder
  used to grow the dialog and shift the list, so a double-click could
  open the folder below the one you aimed at. The dialog now holds
  still; only the list scrolls.
- **Attachment buttons on import previews work (Session 88).** Open
  and download had been wired to the wrong container and did nothing.
- **Vector logo and icon (Session 87).** The MailRepo logo and mark
  now exist as SVG (`logo.svg`, `icon.svg`), recreated from the
  raster originals. App icons for the macOS and Linux packages will
  render from these at full sharpness in every size.

- **A backup folder you deleted stays deleted (Session 85).** Every
  backup writes a copy of its index into each folder backups have ever
  gone to, and until now it created that folder first if it was
  missing. So a destination from an old install, or a cloud folder you
  had removed, came back on every backup as an empty folder holding
  nothing but an index — and was then offered on the recovery screen
  as a place to restore from, with zero restore points in it. A folder
  that is gone is now left alone: its backups went with it, and an
  index there would describe nothing. Ported from the same fix in
  EdgeCase.
- **A folder whose emails are filed in subfolders no longer looks empty
  (Sessions 82-83).** The Retention Vault counted a folder plus
  everything beneath it, because that is what permanent deletion
  destroys, while opening the folder counted only the emails sitting in
  it directly — so a client folder filed by year showed 100 in the list
  and "0 emails" when opened. No emails were ever missing. Every
  subfolder now shows its own count beside its name in both the archive
  and the vault, the header says how many are in the folder itself and
  how many are further down, and an empty folder with mail below it says
  so instead of claiming to be empty.
- **A toolbar search with no matches says so (Session 84).** It used
  to fall into the folder's own empty state, which after the change
  above could claim the emails were in the subfolders when they were
  right there and simply did not match.

### Changed
- **UI copy sweep, part two (Session 86).** Five more spots of verbose
  or unclear helper text tightened: the thread-size and session-timeout
  hints in Settings, the export-encryption note (which repeated
  "AES-256 password-protected ZIP" right under a checkbox that already
  says so), an ambiguously-worded Apple Mail import hint, and the
  resume-interrupted-commit dialog. No behavior changes.
- **Nothing about the app itself — a development change worth recording
  (Session 81).** The automated test suite now runs its cryptography at
  a reduced work factor (a technique ported from a sibling project), so
  a full run takes seconds instead of ten minutes. Your archive is not
  affected: the production password-hashing strength is unchanged,
  pinned by dedicated tests, and unreachable from the fast path by
  design — an installed copy of MailRepo cannot be switched to the
  cheap parameters even by misconfiguration.

### Security
- **Security review, September 2026 (Session 93).** A full review of
  the shipped 1.0.0 code found twenty issues; all are fixed in this
  release. The encryption design itself was found sound and is
  unchanged. The ones you might notice:
  - **The idle timeout now really locks the archive.** Previously the
    "Session Timed Out" screen appeared but the archive stayed open
    underneath it, and the server-side timeout could never fire while a
    tab was open. Now a background watchdog locks the archive when you
    have been away, even if the window was closed or the laptop lid shut.
  - **HTML, SVG and script attachments open as downloads, never as
    pages.** Only PDFs, images and plain text open inline. An attachment
    is content someone else chose, and opening it as a page from
    MailRepo's own address could have run it with your session.
  - **PDF export with "Load remote images" can no longer be tricked
    into embedding files from your computer.** An email could name a
    local file — your key file, an SSH key — and it would ride along
    inside the exported PDF. Every export is now confined to images
    from the internet (when you ask) and nothing from disk.
  - **Restore checks that a backup is exactly what MailRepo wrote.**
    Every backup now carries a tamper-evident tag keyed to your archive;
    a backup edited by anyone else is refused. Older backups without a
    tag still restore, with a note in the log.
  - **Changing the post-backup command, the backup location, or
    staging a restore now asks for your master password**, like Reset
    Database already did.
  - **Deleting from the server after archiving touches only what was
    archived.** Previously, if a message failed to archive (or arrived
    during the run) the folder-level delete could remove it from the
    server anyway. Now any failure leaves the whole folder untouched
    and the summary tells you.
  - **"Use SSL/TLS" unticked now means STARTTLS, not cleartext.** The
    connection is upgraded before your password is sent; a server that
    cannot upgrade is refused. Plain connections are allowed only to
    localhost (ProtonMail Bridge).
  - **A stronger key file, upgraded automatically.** The two halves of
    the key file (password and recovery key) are now bound to each other
    and to the archive, so an older half cannot be spliced in and an
    older key file copied over the live one is refused at login with a
    clear message. Existing archives upgrade on the next login; nothing
    is re-encrypted and no recovery key is needed.
  - **New: Rotate Master Key (Settings → Security).** Changing your
    password or recovery key protects the live archive, but if someone
    may hold an old backup *and* the credential that opened it, only
    rotating the master key helps: everything is re-encrypted and no
    earlier password, recovery key or backup opens anything current.
    Backup-gated and resumable, like the recovery-key upgrade.
  - Smaller: archive files and the data folders are now owner-only on
    disk; the session key is no longer stored or backed up; login
    cookies cannot be replayed after a logout; the desktop launcher
    verifies it is talking to its own server; decrypted temp files are
    wiped on lock; a message with a reused IMAP UID can no longer
    overwrite an earlier one; dependency versions are pinned for
    packaged builds; and the unused legacy import endpoints are gone.
  - The full list, with the reasoning, is `docs/Security_Review_2026-09.md`.
- **A restored archive now has a way back if its password turns out to
  be lost (Session 80).** A backup opens with the credentials that were
  in use when it was made, and after a restore the login screen now
  says so: it shows the restore date and which password the archive
  wants, and the message stays up even after a failed attempt — which
  is exactly when you need it. Until you log in once, the restore is
  treated as unverified: the pre-login restore screen stays available,
  with a "Restore a different backup" link right on the login page, so
  you can go back and try another backup — including the safety copy
  MailRepo made of what was there before. The first successful login
  (with the password, or with a verified recovery key) confirms the
  restore and closes that door again, so an archive in normal use is
  never affected. Previously, restoring a backup you could not open
  left no way back at all.
- **Finding backups after a disaster is now remember-or-ask, never
  guess (Session 79).** MailRepo already keeps its own note of every
  folder it sends backups to, stored safely outside the archive; after
  a loss it offers those backups straight away. If that note is gone
  too (a brand-new computer), it checks only its own default backups
  folder and otherwise asks you to choose the folder with a picker.
  The automatic disk search from earlier this week has been removed:
  it guessed at cloud folder locations that vary between systems and
  could surface another application's backups. Nothing you could do
  before has been lost -- choosing a folder yourself covers every case
  the search did, without the guessing.
- **MailRepo now keeps its own record of where your backups are
  (Session 78).** That record used to live inside the encrypted
  database — the one file certain to be missing when you need it. It is
  now kept separately from the archive, so after a total loss MailRepo
  can offer your backups straight away instead of hunting for them.
- **Backups are marked as MailRepo's own.** Other applications can write
  backup files that look identical from the outside, and restoring one
  of those by mistake would leave an archive that opens with nothing.
  MailRepo now labels its own backups and will not offer anyone else's.
  Backups made before this change are still recognised.
- **The restore screen no longer asks you to type a folder path.** It
  opens by showing the backups it already knows about. If you are on a
  new machine it looks for them, and there is a folder picker if you
  want to point at somewhere specific.
- **A machine with no archive now offers to restore first.** Previously
  it opened the "create a master password" screen, where the obvious
  next step starts an empty archive over the top of a recoverable
  situation. There is still a link for genuinely starting fresh.
- **You can now restore from a backup when there is no archive to log in
  to (Session 77).** If this machine lost its data, MailRepo used to send
  you to a "create a master password" screen with no mention of your
  backups — so the obvious next step started an empty archive over the
  top of a recoverable situation. There is now a restore screen reachable
  before login, linked from that setup page. It is available only when
  there is no archive on the machine, and restoring does not open
  anything: the recovered mail is still encrypted with the password and
  recovery key that were in use when the backup was made.
- **Backup folders now describe themselves.** The record of which backup
  belongs to which chain used to live only inside the application folder.
  If you kept backups in iCloud Drive or another synced folder and lost
  the machine, the backup files survived but nothing left could
  interpret them. A copy of that record is now kept alongside the backups
  themselves. If it is ever missing, MailRepo works out what it can from
  the filenames and tells you plainly that it has done so.
- **MailRepo now says which password opens a backup after total loss.**
  Previously the restore screen went quiet in exactly that case, having
  nothing on the machine to compare against.
- **A missing database is no longer silent.** If your encryption key file
  survives but the database does not, logging in used to create a new
  empty archive with no warning. MailRepo now says so at startup, and
  leaves the decision to you — that is also what a genuine first run
  looks like.
- **MailRepo now proves a new password or recovery key actually works
  before it writes it (Session 76).** Setting up an archive, changing a
  password and rotating a recovery key all end by rewriting the small
  key file that holds your keys. That file was checked for the right
  shape and size, which cannot tell a working key from a dead one. It is
  now opened and verified before it is allowed to replace the old one,
  and the write is refused outright if anything is wrong. In practice
  nothing looks different — this exists so that a printed recovery key
  can never be one that quietly does not work, discovered on the day you
  need it.

### Added
- **The Retention Vault now accepts any retention period, not just the
  presets (Session 75).** The quick-select buttons (1/3/5/7/10 years)
  are shortcuts, but statutory retention varies by jurisdiction and
  profession — 15 years is common for medical records, and some
  obligations run longer than any preset. There is now a field beside
  them for typing any number of years up to 100. The date picker always
  accepted an arbitrary date; this is a faster way to reach one.
- **You can now check your recovery key without using it (Session 73).**
  Settings → Security → Check Recovery Key confirms whether the copy you
  have on file opens this archive. It changes nothing — not your
  password, not your recovery key. Previously the only way to find out
  was to run the recovery flow, which now sets a new password by design,
  so testing the key cost you the password you were testing it against.

### Changed
- **The recovery key now resets your password instead of opening the
  archive (Session 72).** Previously it logged you straight in and
  offered a password reset you could skip. That made it a second
  password — and since anyone using it has by definition forgotten
  theirs, skipping meant reaching for the printed key at every login,
  which is how a key meant for a drawer ends up photographed or pasted
  into a notes app. Now the key verifies, you choose a new password, and
  you sign in with it. Your recovery key still works afterwards and is
  unchanged. Supersedes the Session 70 gating below, which protected a
  session that no longer exists on this path.

### Security
- **The post-recovery password reset is now gated to the recovery login
  (Session 70).** The screen that sets a new password after a recovery-key
  login deliberately asks for no old password — the recovery key entered
  at login is the proof. But the route never checked *how* the session was
  established, so any logged-in session could reach it and replace the
  master password without proving any credential, and the form carried no
  CSRF token. The route now requires a session created by the recovery
  login itself and verifies a CSRF token; the upgrade form's POST now
  verifies one as well. Found in a code review of Sessions 68–69; no
  release ever shipped without the fix.

### Added
- **Restore points now say which credentials they need (Session 69).**
  Restoring replaces your key file, so a backup taken before a password
  change opens with the password you used then, not your current one —
  and one taken before recovery keys existed leaves the archive without
  one. Both were silent. Each restore point is now labelled, and the
  warning is repeated on the confirmation dialog before you commit.
  Backups from before the May 2026 encryption upgrade are marked as
  unopenable, because this version cannot read them at all.
- **Recovery keys (envelope encryption) — Session 68.** MailRepo can now
  protect an archive with a printable recovery key alongside the master
  password, so a forgotten password no longer means a lost archive. The
  master key becomes 32 random bytes wrapped twice — once under the
  password, once under the recovery key — and either one opens the
  archive. The recovery key is 32 characters in eight groups, drawn from
  an alphabet with no 0, 1 or 8 so the common transcription mistakes
  cannot happen; typing it back in tolerates lowercase, missing hyphens
  and spaces. It is shown once and never stored.

  New archives get a recovery key during setup. Existing archives are
  offered a one-time upgrade on the way in, which re-encrypts under a new
  random master — measured at roughly 850 messages per second, so seconds
  for a typical archive. A fresh backup is taken automatically first. The
  upgrade is resumable: if it is interrupted, log in and run it again.

  Because the master key no longer depends on the password, **changing
  your password on an upgraded archive is instant** — MailRepo rewrites
  61 bytes instead of re-encrypting every message, and the interruption
  risk that made password changes require a fresh backup disappears.

  If you forget your password, "Use your recovery key" on the login
  screen opens the archive and offers to set a new password immediately.
  Recovery keys can be regenerated from Settings, which revokes the old
  one at once — worth doing if a printed copy may have been seen.

  A recovery key opens your archive without the password, so treat it
  like a spare key to your office: somewhere physical, somewhere private,
  not filed next to the password. `docs/Security_Audit.md` covers what
  this does and does not protect against.

### Security
- **The password-change backup gate now verifies the backup on disk
  instead of trusting the manifest (Session 67).** The non-overridable
  "backup must be <=24h old" check read `manifest.json` and believed
  it. A manifest entry says nothing about whether the file still
  exists, was fully written, or — for backups kept in iCloud Drive —
  has been evicted to a cloud placeholder that still looks present.
  The gate could therefore open the non-resumable database rekey
  window with no real recovery path behind it. The gate now walks the
  entire newest restore chain and opens every file in it: existence,
  non-zero size, valid zip, `testzip()`. Opening forces cloud
  materialisation, so an evicted backup fails the check rather than
  failing at restore time. If verification fails, the password change
  is refused and names what broke; MailRepo does not silently
  substitute an older backup.
- **Interrupted password changes are now detected and explained
  (Session 67).** The database rekey and salt-file rewrite form a
  window that cannot be resumed. If MailRepo was killed inside it, the
  archive could be left half-re-encrypted, and the symptom was an
  "invalid master password" error — misleading, because the password
  was correct and the data was recoverable. A marker is now written
  before the window and cleared after it. On the next launch MailRepo
  reports what happened, tells you to try both your old and new
  password before assuming anything is lost, and names the backup that
  was verified immediately beforehand.

- **MailRepo now refuses to open or create the archive if SQLCipher is
  missing, instead of silently writing it unencrypted (Session 64).**
  `core/database.py` fell back to plain `sqlite3` when `sqlcipher3`
  failed to import, and the only consequence was that the `PRAGMA key`
  line was skipped. Everything else — passphrase prompt, UI, success
  path — behaved identically, so the archive was written in plaintext
  with no error and nothing in the logs. A new `require_sqlcipher()`
  guard runs before the database file is created, so no unencrypted
  file can come into existence, and `main.py` now reports the problem
  and exits at launch. This was most likely to bite in a packaged
  build shipped without the native extension correctly bundled.

### Fixed
- **Restoring a backup could silently lose a message you had deleted and
  later re-archived (Session 74).** If a message was permanently deleted
  in one backup and the same message archived again in a later one,
  restoring dropped it — and reported success. Deletions are now applied
  in the correct order as each backup is replayed.
- **A backup missing from the middle of a chain was ignored instead of
  reported (Session 74).** If one incremental backup went missing — a
  cloud file evicted, a sync interrupted — MailRepo quietly built a
  restore from the ones either side of it and showed no problem. That
  restore would have been missing everything the absent backup contained.
  Missing backups are now reported, and MailRepo refuses to change your
  password or upgrade your archive until the chain is whole.
- **Old backups could be deleted while the newest one was unusable
  (Session 74).** Cleanup kept the most recent backup without checking it
  could actually be opened. It now verifies first, and does nothing if
  the backup it would keep is damaged.
- **Two backups made in the same second overwrote each other
  (Session 74).** Backup filenames now include enough precision that this
  cannot happen.
- **Only the most recent safety backup was offered for restore
  (Session 74).** MailRepo takes a safety backup before every restore,
  but only the newest appeared in the list — and the moment you want an
  older one is right after a restore that went wrong. All of them are now
  listed.
- **Safety backups were written where your other backups aren't
  (Session 74).** They went to a folder inside the application rather
  than your configured backup location, so they never reached iCloud, a
  sync target, or any other machine.
- **An interrupted password change now explains itself (Session 74).**
  Stopping partway through re-encrypting left an archive that opened
  normally and then failed on scattered messages, with nothing on screen
  to say why. MailRepo now tells you what happened and that re-running
  the password change with the same passwords will finish the job.
- **Logging out is no longer possible by accident from another site
  (Session 74)**, and creating an archive folder now carries the same
  cross-site request protection as the rest of the application.
- **A damaged key file no longer reports "invalid master password"
  (Session 74).** It says the file appears truncated and to restore from
  backup, which is the actual problem.
- **Creating a folder from the stage-email destination picker reported a
  failure even though it worked (Session 73).** The folder was created,
  but the screen said "Failed to create folder" and didn't select it, so
  the obvious response was to try again and end up with duplicates. A
  JavaScript error stopped the code just after the folder was saved.
  Found by linting the frontend for the first time.
- **Backup retention was never applied to automatic backups
  (Session 69).** Old backups were only cleaned up when you pressed
  "Backup Now" by hand. Scheduled backups — which is nearly all of them
  — skipped the cleanup entirely, so a retention setting other than
  "Keep forever" quietly did almost nothing.
- **The recovery-key upgrade refused to run after promising to take a
  backup (Session 68).** The upgrade page says a fresh backup will be
  taken first, but asked for an automatic backup — which does nothing
  when no mail has changed since the last one. The upgrade then refused
  because the existing backup was too old, and the error appeared under
  the password field, so it looked like the password was being rejected.
  It now takes a full backup, which always produces one.
- **Buttons using the `hidden` attribute were displayed anyway
  (Session 68).** A styling rule overrode the browser's built-in
  hiding, so the Settings screen showed both "Add a Recovery Key" and
  "Generate New Recovery Key" at once even though only one applies.
- **Finishing the recovery-key upgrade landed on "Create New Archive"
  (Session 68)**, which looked alarmingly like the upgrade had erased
  the archive. It had not. That screen is only correct after first-run
  setup; after an upgrade you now return to your archive.
- **Malformed backup manifest entries no longer crash the restore
  screen (Session 67).** An entry missing `chain_id` raised a
  `KeyError` out of `get_restore_points()`, turning a backup-health
  check into a crash. Such entries are now skipped with a warning.
- **Post-backup commands are stopped honestly on timeout (Session 63).**
  The 300s timeout previously killed only the spawned shell; children
  (e.g. an rsync) survived as orphans and kept running after the UI
  reported failure. The command now runs in its own process group and
  the whole group is killed on timeout, with stdout captured and logged
  from both the logout and Backup Now paths.
- **Staging a conversation now deselects its individually-selected
  messages (Session 63)**, ending the spurious "selected but not staged"
  warning on navigation after Stage conversation.
- **Post-commit failure counts can no longer double-count (Session 57).**
  If a connection died between a batched Gmail delete completing and
  the re-select of the source folder — or any unexpected error escaped
  mid-folder — the folder/account failure handlers added the full item
  count over items already counted, producing summaries like
  "3 succeeded, 3 failed" for 3 items. Accounting is now tracked with
  an account-scoped set and the handlers count only unaccounted items.
- **`list_folders()` returns copies of its cached result (Session 57)**,
  so a caller mutating the returned list can't poison the
  per-connection cache.

### Changed
- **Bulk Gmail deletes are batched (Session 54).** Deleting several Gmail
  messages from a folder now issues one UID-set MOVE to Trash plus a
  single scoped EXPUNGE, instead of the full ~7-command per-message
  sequence — collapsing ~7×N commands to ~5 and cutting the round-trip
  latency that made multi-deletes slow (a two-email delete had been
  taking 60–90s). Single deletes and non-Gmail servers keep their
  existing path; partial failures are reported per-message.
- **Faster folder resolution during Gmail deletes (Session 53).** The
  IMAP client now caches its folder list for the connection's lifetime,
  so resolving the Trash/Spam folders no longer issues a fresh full LIST
  on every message. Removes redundant round-trips from Gmail's
  (inherently chatty) permanent-delete path; no behavioural change.
- **All destination-folder pickers now use one shared tree component
  (Session 51).** The move-emails and vault-restore pickers rendered
  their own flat, fully-expanded folder lists; both now use the same
  collapsible `renderFolderTree` (chevrons, collapse, color dots) as the
  commit/stage modal. Added a reusable `isSelectable` option to the
  component for per-picker target restrictions (e.g. can't move emails
  into the folder they're already in). Also removed a dead legacy
  folder-select handler.

### Fixed
- **Staging a thread no longer shows a hybrid Inbox/Staged screen (Session 55).**
  If you navigated to the Staged Items screen while a thread was still
  staging, the completion step repainted the inbox list into the shared
  content area, leaving the Staged Items chrome wrapped around inbox rows.
  The app now tracks which screen is active and repaints that one on
  completion, so the staged emails appear on the Staged Items screen
  immediately.
- **Moving emails no longer hides failures (Session 52).** If some moves
  in a batch failed, every selected email still vanished from the
  current view — the failures silently reappeared in their old folder
  on the next reload, and the user was never told. Now only
  successfully moved emails leave the view, failed moves are logged
  with full detail (email ID, target folder, HTTP status, server error
  text), and a "Move Incomplete" alert reports the failed/total count.
- **Bulk export was silently failing (Session 50).** Clicking Export in
  the export modal threw a runtime `TypeError` and never reached the
  server: `_exportPrefs` was declared `const` but `_startExport`
  reassigns it wholesale. Changed the binding to `let`. A frontend
  ESLint sweep (`no-const-assign` and related read-only-binding rules)
  confirmed there were no other instances of this class of bug.
- **Viewer action buttons are now gated on email load (Session 49).**
  The email viewer's always-on action buttons (copy-as-reply,
  view-source, download, print) had no visibility gating, so during the
  multi-second IMAP fetch they were clickable against a
  `currentViewerContext` that was either `null` (the click silently
  no-op'd) or still the previously-viewed email (the action applied to
  the *wrong* message). The whole action group is now hidden via a
  `loading` class on the viewer overlay until the email has rendered;
  the close button stays available throughout. The viewer context is
  also cleared at load-start, so keyboard shortcuts (j/k/s)
  short-circuit during the load as well. Side benefit: the "Stage
  thread" button no longer appears in sync with the body, which had
  looked like a background evaluation was gating it.

### Removed
- **Dead `refresh_hash_baseline()` and its callers (Session 48).** With
  the backup system now frequency-first (calendar-based), the hash
  baseline never gates whether a backup runs. The two surviving
  `refresh_hash_baseline()` calls — both in the no-backup branch of the
  auto-backup flow, in `web/blueprints/auth.py` and root `main.py` —
  and the deprecated function itself (`utils/backup.py`) are removed.
  No behavioural change; full suite green (345 tests).

### Added
- **Post-commit server action failures are now logged (Session 47).**
  All six failure paths in the post-commit action phase
  (`progress_commit.py`) previously swallowed errors silently — a
  failed commit reported "N server updates failed" with no
  diagnostics. Each path now logs a warning with the action, UID,
  folder/account, and the server's actual error text. `main.py` adds
  a console logging config (WARNING+, timestamps); deliberately no
  log file, since error strings can contain folder names.

### Fixed
- **"Server not responding" notice can now actually fire on connect
  failures (Session 47).** The SSE notice checked
  `isinstance(e, (socket.timeout, OSError))`, but `connect()` wraps
  all exceptions into `IMAPError`, so a connect timeout — the exact
  scenario the message was written for — never matched. `connect()`
  and `login()` now chain the cause (`raise ... from e`) and the
  check inspects `e.__cause__`.
- **Gmail-aware delete now runs in the live commit path (Session 46).**
  The Session 45 provider-aware delete had been wired into a dispatch
  function (`apply_post_commit_actions`) that no route called; the live
  `/api/commit/stream` workflow still ran a plain `delete_email()` on
  Gmail, which only strips the folder label and leaves the message in
  All Mail. Post-commit server actions now go through a single shared
  dispatcher, `apply_email_action()`, used by both live call sites in
  `progress_commit.py`; the dead duplicate dispatch code was removed.
- **`delete_email()` no longer issues a bare EXPUNGE (Session 46).**
  It now uses the UID-scoped expunge (`UID EXPUNGE` under UIDPLUS), so
  messages that *other* clients have flagged `\Deleted` but not yet
  expunged are left untouched.
- **Stale COPYUID can no longer be misattributed (Session 46).**
  `_parse_copyuid()` reads the COPYUID response code via
  `connection.response()`, which consumes the entry; previously a
  leftover COPYUID from an earlier command could be returned for a
  later move (worst case: expunging the wrong message in Trash).

### Added
- **Permanent delete for Gmail accounts (Session 45).** The Delete
  post-commit action is now available for Gmail/Google Workspace
  accounts. Gmail's IMAP delete only removes a folder label rather than
  the message, so it had been hidden for Gmail; it is now routed through
  a provider-aware path (`delete_email_via_trash`) that deletes in place
  when the source is already Trash/Spam, and otherwise moves the message
  to Trash and expunges it there. If the message reaches Trash but cannot
  be expunged, it is left for Gmail's ~30-day auto-purge. Added a `spam`
  folder type to `get_special_folder` and a shared `is_gmail_host` helper
  (`core/account_utils.py`).

### Tests
- **IMAP move/delete + dispatch coverage (Session 45).** Test suite
  320 → 346. First direct unit coverage of `core/imap.py`
  (`test_imap.py`, 20) — MOVE-vs-COPY selection, UID-scoped vs bare
  expunge, COPYUID parsing in both response forms, delete-via-trash
  (in-place Trash/Spam, move failure, expunge-fail-after-move,
  Message-ID fallback), and the call-site contract. Mocks the
  connection object only (no real IMAP, no Argon2id). Plus
  `test_account_utils.py` (4) and `test_commit_dispatch.py` (2 —
  provider routing and the per-iteration source re-select that
  single-call tests can't catch). Stays within the "no real IMAP
  protocol tests" principle: these exercise MailRepo's dispatch/parsing
  logic, not the protocol against a server.
- **Tier 3 + IMAP-helper coverage (Session 42).** Test suite 238 → 320.
  Added the export pipeline (`test_api_exports.py`, 39 — scope
  resolution, job state machine, plain + AES-256 ZIP decrypt
  round-trips), the importer (`test_importer.py`, 29 — driven by the
  `test_files/` edge cases, pinning that mail is archived byte-for-byte
  and a corrupt mbox is handled per-message), and the connection-free
  IMAP helpers (`test_sync_cache.py`, 14 — sync-cache TTL +
  `detect_server`). PDF/WeasyPrint and live IMAP connect/fetch remain
  intentionally uncovered (dogfooding territory).
- **Tier 2 API-surface coverage (Session 41).** Test suite 126 → 238.
  Added blueprint tests for emails (`test_api_emails.py`, 28), imports +
  export (`test_api_imports.py`, 19), accounts incl. runtime `is_gmail`
  detection (`test_api_accounts.py`, 23), the commit workflow —
  `commit.py` helpers + the SSE `/api/commit/stream` endpoint —
  (`test_commit.py`, 22), and threads + settings (`test_api_threads.py`,
  6; `test_api_settings.py`, 14). Data-integrity and security paths are
  exercised against real AES-256-GCM fixtures (decrypt-and-parse viewer,
  unencrypted-ZIP export round-trip, atomic save-to-archive with
  orphan-file cleanup, SSE import round-trip); live-IMAP paths are
  covered only at their pre-connection validation boundary.

### Changed
- **`move_email` hardened (Session 45).** Now prefers IMAP MOVE
  (RFC 6851, atomic) when the server supports it, falling back to
  COPY + STORE + EXPUNGE; the expunge is UID-scoped (RFC 4315/UIDPLUS)
  when available instead of a bare EXPUNGE that sweeps every
  `\Deleted`-flagged message in the folder (bare expunge preserved as
  the no-UIDPLUS fallback — no behaviour change on older servers). It
  now returns the moved message's new UID (from the COPYUID response)
  rather than a bool. Benefits the existing Archive and Trash
  post-commit actions, not just the new Gmail delete.
- **Search view (Archive Search).** Reworked the search interface to
  match the rest of the app's filter-input pattern. Live search with a
  300ms debounce replaces the explicit "Search" button; an X clear
  button inside the input field replaces the separate "Clear" button.
  The Export button is now always visible (disabled when there are no
  results) instead of appearing on first result, so the toolbar no
  longer reflows when a search returns. Helper text and the no-results
  state both surface the `*` prefix-matching syntax explicitly, since
  FTS5's default is whole-word matching.

### Refactored (no behavior change)
- **Repo-wide formatter pass (Session 44, `ruff format`).** First
  application of the formatter on the codebase: 51 of 59 files
  reformatted, 8 already conformant. Changes are stylistic only —
  quote normalization, dict/call literal layout, argument formatting.
  One manual fix in `core/pdf_export.py` to preserve py3.11
  compatibility where the formatter would have created same-quote
  f-string nesting (only valid on py3.12+ per PEP 701).
  `.git-blame-ignore-revs` added so the reformat doesn't obscure
  `git blame`. Suite green at 320 throughout.
- **Final whitespace cleanup (Session 44, ruff W291/W293).** The 171
  trailing-whitespace findings inside docstrings and multi-line SQL
  strings that Session 43 left as "would edit string contents":
  applied. Dry-run `--diff` confirmed the changes are pure
  whitespace-only and SQL is whitespace-insensitive at token
  boundaries. `ruff check` now reports zero errors.
- **Repo-wide lint pass (Session 43, ruff E/F/W/I).** Converted all 32
  bare `except:` to `except Exception:` (also stops the SSE generators
  swallowing `GeneratorExit`), removed unused imports/locals and empty
  f-strings, split a semicolon idiom, and applied whitespace + import
  ordering. Intentional patterns (route-registration imports, the
  `sys.path` entry point and dev scripts) are documented via
  `per-file-ignores` rather than altered. Suite green at 320; codebase
  is ruff-clean apart from intentional whitespace inside string literals.
- **Frontend dispatch model unified.** Replaced every inline
  `onclick="..."` attribute (in render-generated HTML and the
  `index.html` template) and every cross-module `window.X = X`
  assignment with a uniform delegation model: per-view
  `bindActions(container, handlers)` for view-scoped clicks, plus a
  single `template-bindings.js` delegated handler on `document.body`
  for template-level actions. 11 files converted across sessions on
  May 30–31, 2026. Closes the three "global `window` pollution",
  "inline onclick", and "mixed event handling patterns" items from
  `docs/Code_Quality_Review.md`.
- **`closeModal` consolidated.** Three modules each defined their own
  `closeModal` and assigned to `window.closeModal`; load order
  determined which won. Replaced with a single canonical
  implementation in `modals.js` plus a
  `registerModalCloseHandler(modalId, callback)` extension point for
  per-modal cleanup (used by `settings.js` for the Add Account form
  reset).

### Security
- **Master passwords no longer transit the session cookie.** The
  change-password flow previously stashed the current and new master
  password in the Flask session — a signed-but-unencrypted client
  cookie. They are now held only in server-side memory keyed by an
  opaque one-time job id (the same model the export pipeline uses) and
  consumed exactly once by the progress stream.
- **Folder color is validated server-side.** The folder-update endpoint
  accepts only a null/empty value or a `#rgb` / `#rrggbb` hex string,
  since the color is interpolated into a `style` attribute on render.

### Fixed
- **Atomic backup-state and manifest writes.** `data/.backup_state.json`
  and `backups/manifest.json` are now written via the same crash-safe
  `temp + fsync + os.replace + fsync(dir)` pattern as the salt file, so
  an interrupted write can't truncate the change-detection baseline.
- **JSON error responses on API failures.** Uncaught exceptions on
  `/api/` paths now return a JSON 500 instead of Flask's HTML error
  page, so the frontend always receives a parseable response. Non-API
  routes are unaffected.
- **Modal pickers no longer stack click listeners.** The Move-Email and
  Restore-destination pickers re-bound a delegated listener on every
  modal open; they now bind exactly once.

---

## [1.0.0] — 2026-08-31

The first stable release. Local-first encrypted email archiving for solo
practitioners (lawyers, therapists, journalists, etc.) who need local
control over sensitive client correspondence without cloud dependency.

### Added

#### Encryption
- **AES-256-GCM file encryption** for every archived email and every
  stored IMAP credential. Per-file random 96-bit nonce. Wire format:
  `[0x02 version byte][12-byte nonce][ciphertext][16-byte GCM tag]`,
  with the version byte bound into GCM AAD so tampering breaks the
  auth check.
- **Argon2id key derivation** at memory-hard parameters
  (m=256 MiB, t=6, p=1), measured ~750 ms per derivation on Apple M4.
  A single Argon2id master feeds HKDF-Expand with domain-separated
  `info` strings (`mailrepo.file.v2`, `mailrepo.db.v2`) into the file
  key and the SQLCipher DB key, keeping the slow derivation single per
  unlock.
- **SQLCipher AES-256 database** with class-level `threading.RLock`
  serializing all access and a `_migration_active` flag that grants
  exclusive ownership during rekey windows.
- **Forward-compatible salt file** with `MRC2` magic and a per-file 0x02
  version byte so any future crypto migration can detect "this archive
  is on v2" and act accordingly.
- **Atomic salt file writes** via `temp + fsync(file) + os.replace +
  fsync(directory)` — crash-safe against power loss during rekey.

#### Workflow
- **Stage → Review → Commit pipeline** with SSE progress streaming.
  Resumable commits via the `pending_commit` table: if an SSE stream is
  interrupted, the next call with `resumeCommitId` picks up from where
  it left off.
- **IMAP integration** with auto-detection for Gmail (incl. Google
  Workspace), iCloud, Outlook / Hotmail / Live, and Fastmail.
- **Gmail-aware post-commit options.** "Delete" is hidden for Gmail
  accounts because Gmail's IMAP delete just archives — misleading
  semantics. "Archive" maps to `[Gmail]/All Mail` at the IMAP layer.
- **Master password change** with file-walk re-encryption + SQLCipher
  rekey + new salt file write. Non-overridable backup-≤24h check
  before the irreversible DB rekey window.
- **Encrypted bulk export** to per-export-password ZIP archives via
  pyzipper (AES-256). Non-PDF attachments included as sibling files in
  the wrapper ZIP. First-use friction modal explaining the encryption
  boundary.
- **Archived email file operations:** move, soft delete, restore,
  permanent delete; batch select with "X of Y selected" counter;
  dedicated Trash view with Folders + Emails tabs.

#### Backup
- **Scheduled backups** (every session / daily / weekly / manual;
  default daily) with 7-day incremental + full cycle.
  External `data/.backup_state.json` keeps the hash baseline outside
  the encrypted DB to avoid spurious change detection from WAL
  checkpoints.
- **Configurable retention** (1 month / 6 months / 1 year / forever;
  default forever).
- **Post-backup rsync hook** for replication to a remote server.
- **Persistent "Last Checked" indicator** in the Backup & Restore
  status card that updates on every Backup Now click, even on no-op.

#### UI
- **Three-pane layout:** rail / sidebar / main, with resizable sidebar.
- **Five themes:** Pine (default), Graphite, Atlantic, Ember, Obsidian.
- **Right-click context menu** for folder operations.
- **Collapsible search tips** and subfolder breadcrumbs.
- **Full-text search** via FTS5 with native column operators
  (`sender:`, `recipients:`, `subject:`, `body_text:`).
- **IMAP folder list caching** with a two-layer approach (TTL
  short-circuit + CONDSTORE/HIGHESTMODSEQ) and a manual refresh button.

#### Tooling
- **126 unit tests** across the auth boundary (login, rate-limit lockout,
  CSRF, password-change job-id handoff), encryption (v2 wire format + AAD
  binding), database (thread safety), email parser, API folders, password
  change, the backup system (change detection, WAL-checkpoint no-op,
  interrupted-backup safety), and the commit-resume state machine.

[Unreleased]: https://github.com/rsembera/mailrepo/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/rsembera/mailrepo/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/rsembera/mailrepo/releases/tag/v1.0.0
