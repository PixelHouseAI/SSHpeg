# SSHpeg — SSH connection, remote MP3 explorer + ID3 metadata editor

A Windows desktop app (Python, `customtkinter`) that connects to a Raspberry Pi 3B
over SSH, browses `.mp3` files on an external SSD over SFTP, and edits their ID3
tags in single-file or batch mode.

This app ships:

- **SSH Connection screen** — Host/IP, Port (default `22`), Username, Password,
  Root folder, and a *"Remember Host, User & Root Folder (never save password)"*
  checkbox stored in a local JSON config. Connecting runs in a background thread
  (`threading` + `.after()` queue polling) with a loading overlay and clear,
  human-readable error messages.
- **Remote File Explorer screen** — browse the music root and nested subfolders over
  SFTP: open folders, **Up**, **Root**, **Refresh**, list `.mp3` files (folders first),
  tick single or multiple MP3s, **Select All Visible**, **Clear Selection**,
  a selected-file counter/list (with per-file remove), and **Confirm Selection**,
  which opens the metadata editor with the chosen files. Every matching item is
  reachable: folders with more than 200 items are paginated (`Showing X–Y of Z items`,
  **Prev/Next**, **Show all**), and the selection is kept across pages, folders,
  search and filters.
  - **Metadata preview** — tags for the folder's MP3s are read on the Pi with
    `python3` + `mutagen` in the background and cached in memory for the session.
    Each row shows a short title/artist/album summary and a **Preview** button that
    opens a side drawer with all 14 ID3 fields without changing the selection or
    leaving the explorer. Untagged files show empty fields; unreadable files show
    the reason.
  - **Search, sort and filters** — real-time search matches file names and tags
    (title, artist, album, album artist, genre); sort by file name, title, artist,
    album artist, album, year, genre or track number in ascending or descending
    order; filter by Artist, Album Artist, Album, Genre and Year using values found
    in the current folder's cached tags. Search, filters and sort combine with
    multi-file selection and pagination, and **Select All Visible** only ticks the
    MP3s currently visible (current page, or all matching items with **Show all**).
  After connecting, SSHpeg also runs a read-only SSH command check on the Pi for
  `python3` and `mutagen` and reports the result (with install instructions) in a
  status strip. If the SSH connection drops, the current folder stays on screen with
  a clear banner and an offer to reconnect and reopen the folder you asked for.
- **Remote command foundation** — `RemoteSession.exec_command()` runs shell commands
  on the Pi over a separate SSH exec channel from a background thread
  (`Screen.run_command()`), concurrently with SFTP listing and transfers, and returns
  a `CommandResult` (exit status, stdout, stderr). It can feed stdin data and use a
  per-call output cap. The Pi environment check and the explorer's remote tag reader
  are its consumers.
- **Metadata editor screen** — downloads only the selected `.mp3` files to a
  temporary folder on Windows, reads their standard ID3 tags with `mutagen`, and
  lets you edit them:
  - one file selected: every field is filled with that file's current tag; clearing
    a field removes that tag on save (a file with no ID3 tag yet shows empty fields
    and gets a new tag on save);
  - several files selected: shared values are filled in, differing or empty tags show
    `<mixed / leave unchanged>`, and only the fields you fill in are applied to all
    selected files;
  - a live, determinate progress bar shows the file, stage (`Downloading…`,
    `Reading tags…`, `Writing tags…`, `Uploading…`, `Backing up on the Pi…`,
    `Replacing file`) and overall percentage, and each file's row updates the moment
    it finishes;
  - saving backs up every changed file on the Pi as `<filename>.mp3.bak`, uploads the
    updated file atomically, removes the temporary copies and shows a per-file
    result (saved / unchanged / failed) with **Edit again** and
    **← Back to file browser**;
  - if the connection drops while loading or saving, SSHpeg offers to reconnect, then
    reloads the tags or retries the save with the values you entered.

Verified with Python 3.10.6, `customtkinter` 6.0.0, `paramiko` 5.1.0 and
`mutagen` 1.48.1.

---

## Project layout

```
SSHpeg/
├── main.py                          # entry point (DPI awareness, logging, start app)
├── requirements.txt
├── README.md
└── sshpeg/
    ├── config.py                    # AppConfig: load/save JSON, atomic, never stores passwords
    ├── remote.py                    # RemoteSession (SSH+SFTP+exec_command), RemoteEntry,
    │                                # DirectoryListing, CommandResult, error humanisation,
    │                                # known-hosts handling, download/upload
    ├── pi_env.py                    # read-only probe for python3 + mutagen on the Pi
    ├── remote_tags.py               # remote Python tag reader, session metadata cache,
    │                                # search/filter/sort helpers (pure logic, no Tk)
    ├── tags.py                      # ID3 field schema, read/edit with mutagen, batch/shared logic,
    │                                # value validation (pure local code, no Tk/network)
    ├── metadata_jobs.py             # worker jobs: prepare_selected() + save_selected()
    └── ui/
        ├── app.py                   # main window, screen switching, session ownership
        ├── async_runner.py          # worker threads -> queue -> main-thread callbacks
        ├── base.py                  # Screen base: busy overlay, run(), run_command(), progress, reconnect
        ├── theme.py                 # colours and cached fonts
        ├── widgets.py               # BusyOverlay (indeterminate + determinate bar), formatters
        ├── connection_screen.py     # Screen 1: SSH connection form
        ├── explorer_screen.py       # Screen 2: explorer, metadata preview, search/sort/filter,
        │                            # pagination, Pi environment strip
        └── metadata_screen.py       # Screen 3: ID3 metadata editor + batch save
```

`config.py`, `remote.py`, `pi_env.py`, `remote_tags.py`, `tags.py` and
`metadata_jobs.py` contain no Tk code.
The UI screens never touch the network or `mutagen` directly: they hand the live
`RemoteSession` plus the selected paths / edit values to the background jobs and
render the results on the Tk main thread.

---

## 1. Prepare the Raspberry Pi 3B

### 1.1 Enable SSH and password login

On Raspberry Pi OS SSH is usually preinstalled:

```bash
sudo apt update
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
systemctl status ssh          # should say "active (running)"
```

The app signs in with a **password**, so password authentication must be allowed
(it is by default):

```bash
sudo sshd -T | grep -i passwordauthentication   # expect: passwordauthentication yes
```

If it says `no`, edit `/etc/ssh/sshd_config`, set `PasswordAuthentication yes`
(also check files in `/etc/ssh/sshd_config.d/`), then `sudo systemctl restart ssh`.

> On current Raspberry Pi OS images there is no default `pi` user — use the
> username you created in Raspberry Pi Imager. You can also skip the password
> and add an SSH key later; the app does not need one for Step 1.

### 1.2 Attach and mount the external SSD

Plug the SSD into a USB port of the Pi 3B (USB 2.0 is fine for MP3 files), then
identify it:

```bash
lsblk -f        # find the SSD partition: NAME, FSTYPE, UUID, PARTUUID
```

`ext4` is recommended. If the disk is exFAT, install support first:
`sudo apt install -y exfatprogs`.

Mount it permanently so the path exists after every reboot:

```bash
sudo mkdir -p /mnt/ssd
sudo blkid /dev/sda1            # copy the PARTUUID shown (example below)
sudo nano /etc/fstab
```

Add **one** line (replace the PARTUUID):

```fstab
# ext4
PARTUUID=xxxxxxxx-xx /mnt/ssd ext4 defaults,noatime,nofail 0 2
# or exFAT (uid/gid should match your user, see `id -u` / `id -g`)
# PARTUUID=xxxxxxxx-xx /mnt/ssd exfat defaults,noatime,nofail,uid=1000,gid=1000,umask=022 0 0
```

`nofail` keeps the Pi booting even if the SSD is unplugged. Apply and verify:

```bash
sudo mount -a
df -h /mnt/ssd
```

### 1.3 Create the music root folder

```bash
sudo mkdir -p /mnt/ssd/music
sudo chown -R pi:pi /mnt/ssd/music     # replace "pi" with your username
```

Put your MP3s in `/mnt/ssd/music` or in any nested subfolders. With exFAT the
`uid`/`gid` mount options from step 1.2 already give your user write access.

### 1.4 Find the Pi's address and test from Windows

```bash
hostname -I          # e.g. 192.168.1.50
```

From Windows PowerShell, confirm SSH works before starting the app:

```powershell
ssh pi@192.168.1.50
```

A DHCP reservation on your router (or `ssh pi@raspberrypi.local`) avoids the IP
changing later. The file browser itself only needs `openssh-server`; SSHpeg also
checks for `python3` and `mutagen` on the Pi after connecting (see 1.5).

### 1.5 Install Python 3 and mutagen on the Pi (checked by the app)

After connecting, SSHpeg checks whether the Pi can run `python3` and import
`mutagen`, because the remote-command layer uses SSH exec channels for Pi-side
checks and the explorer reads tag metadata on the Pi for its preview, search, sort
and filters. The check is read-only and never installs anything automatically. Verify
from an SSH session on the Pi:

```bash
python3 --version                                             # e.g. Python 3.11.2
python3 -c "import mutagen; print(mutagen.version_string)"    # e.g. 1.47.0
```

If `python3` is missing, install Python 3 and mutagen together:

```bash
sudo apt update && sudo apt install -y python3 python3-mutagen
```

If `python3` is there but `mutagen` is missing, install either the Debian package
or the pip package:

```bash
sudo apt update && sudo apt install -y python3-mutagen
# or, without apt / into your user site-packages:
python3 -m pip install --user mutagen
```

Then press **Recheck** in the explorer (or reconnect). When both are available the
strip reads `Pi ready · python3 X.Y.Z · mutagen A.B.C`; otherwise it shows the exact
install command for what is missing.

---

## 2. Set up the Windows PC

Python 3.10 or newer is required.

```powershell
cd <project-folder>

py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Or activate the environment first:

```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

`requirements.txt`:

```
customtkinter>=5.2.2
paramiko>=3.4
mutagen>=1.47
```

`mutagen` is used on Windows to read and write ID3 tags on the downloaded
temporary copies. After connecting, SSHpeg also checks over SSH whether the Pi has
`python3` and `mutagen` available for remote Python commands (see 1.5) and shows a
status strip with install instructions if something is missing. The explorer uses
them to read tags on the Pi for its metadata preview, search, sort and filters;
neither tool is required just to browse folders over SFTP (metadata features
explain the problem inline and keep browsing usable).

The same virtual environment (`.venv`) already exists in this folder from
development; you can recreate it any time with the commands above. If you already
installed the Step 1 dependencies, just run
`.\.venv\Scripts\python.exe -m pip install -r requirements.txt` again to add
`mutagen`.

---

## 3. Using the app

### Connection screen

| Field | Notes |
| --- | --- |
| Host / IP address | e.g. `192.168.1.50` or `raspberrypi.local` |
| Port | defaults to `22` |
| Username | your Raspberry Pi account |
| Password | hidden by default, **Show/Hide** toggle; never written to disk |
| Music root folder on the Pi | absolute POSIX path, e.g. `/mnt/ssd/music` or `~/Music` |
| Remember Host, User & Root Folder (never save password) | when ticked, stores the four fields above in the local JSON config |

- Press **Connect** (or Enter in any field). A busy overlay with a progress bar is
  shown while the background thread connects, authenticates, resolves the root
  folder and opens SFTP.
- Problems (wrong password, unreachable host, SSH not running, missing root folder,
  changed host key, etc.) appear inline in plain language above the button.
- If **Remember** is unticked, any previously remembered values are erased from the
  config file. The password is **never** written, whether ticked or not.

### Remote file explorer

- The header shows `user@host:port` and the root folder; **Disconnect** closes the
  SSH/SFTP session and returns to the connection screen (prefilled when remembered).
- **Pi environment strip** — right under the header, SSHpeg runs `python3 --version`
  and a `mutagen` import probe on the Pi over SSH exec channels in the background
  (the window stays responsive and SFTP listing continues on the same session). It
  shows `Checking…`, then `Pi ready · python3 … · mutagen …` or
  `Pi setup needed …` with the exact `apt`/`pip` install commands (see 1.5).
  **Recheck** repeats the probe after installing. If exec is refused or the check
  cannot run, the strip explains why and browsing still works. The probe is also
  re-run automatically after a reconnect.
- Folder contents list **subfolders first**, then `.mp3` files (case-insensitive
  extension match, e.g. `.mp3` and `.MP3`), each with size and modified time. Other
  files (artwork, playlists, notes) are hidden and counted in the footer line.
- **Metadata preview** — when a folder opens, SSHpeg reads the ID3 tags of its MP3s
  on the Pi with a small read-only Python/`mutagen` helper (over SSH exec, off the
  UI thread) and caches them in memory for the session. The status at the right of
  the controls shows `Reading tags on the Pi… X of Y`, then `Tags ready · N cached`
  (or `Tags: N loaded · M unreadable` / `Tags unavailable · see Preview`). Each MP3
  row shows a compact `Title · Artist · Album` summary, and a **Preview** button
  opens a side drawer with all 14 fields (`ID3 tags · N of 14 fields set`, or
  `No ID3 tags in this file`, or `Could not read tags` with the reason). Opening
  Preview never changes your selection or leaves the explorer; close it with `✕` or
  **Escape**. A file that is not cached yet is fetched on demand, and tags are
  re-read for a folder on **Refresh** or after you save changes in the metadata
  editor. If `python3`/`mutagen` is missing on the Pi, the explorer explains the
  install commands inline and never shows a pop-up dialog; SFTP browsing still
  works.
- **Search, sort and filters** — the controls card above the list combines with
  selection and pagination:
  - **Search** filters as you type (short debounce) over file names and tag values
    (title, artist, album, album artist, genre). Multiple words must all match;
    **Clear** resets it.
  - **Sort** by File Name, Title, Artist, Album Artist, Album, Year, Genre or Track
    Number, in **↑ Ascending** or **↓ Descending** order. Subfolders stay first
    (sorted by name); MP3s missing the chosen tag sort last in both directions, with
    ties broken by file name. The sort choice persists across folders.
  - **Filters** — Artist, Album Artist, Album, Genre and Year drop-downs list `All`
    plus the values present in the current folder's cached tags (Year uses the first
    four digits, so `1999-05` matches `1999`). Filters match exactly
    (case-insensitively) and hide subfolders while active; **Reset filters** clears
    them. Search and filters reset when you open another folder.
  - The pager shows `Showing all N of N matching items` while filtering, and the
    footer line adds `N MP3s shown (search/filters active)`. When nothing matches,
    the list says so and **Select All Visible** leaves your selection unchanged.
- **Large folders / pagination** — there is no 500-item cap. Folders with more than
  **200** matching items (subfolders + `.mp3` files) are shown one page at a time:
  the bar under the list reads `Showing X–Y of Z items` and offers **‹ Prev**,
  `Page P of N`, **Next ›** and **Show all**. **Show all** renders every matching
  item in the folder (in batches, showing `Rendering X of Z items…` then
  `Showing all Z of Z items`) and changes to **Show pages** to return to pages.
  Single-page folders still show `Showing all Z of Z items`. Every subfolder and
  MP3 in the folder is reachable, and the line below keeps the total folder / MP3 /
  hidden non-MP3 counts. Pagination applies to the filtered/sorted list too.
- Toolbar: **↑ Up** (one level; disabled at the root and never goes above the root),
  **⌂ Root** (jump back to the configured root folder), **⟳ Refresh**, and the
  current path relative to the root (`/` or `/Album A/Sub`).
- Click a folder name to open it. Folder loads run in the background with the busy
  overlay; failures show in a banner without losing the current view.
- If the Pi or network drops the SSH connection, the banner says
  `The connection to the Pi was lost. Reconnect to continue.` and a prompt asks
  whether to reconnect now. **Retry** signs in again behind the busy overlay and
  reopens the folder you asked for; **Cancel** leaves the current view and selection
  intact, and **⟳ Refresh** offers to reconnect again later. If the reconnect itself
  fails, the reason is shown and you can retry or cancel without losing your place.
- Tick the checkbox — or click the file name — to select an MP3. Selection is kept
  when you move between folders, **between pages**, and while searching/filtering:
  ticked items on other pages or filtered out stay selected (shown in the right-hand
  panel) and their checkboxes are restored when they become visible again.
- **Select All Visible** ticks every MP3 currently visible — the current page, or
  every matching MP3 in the folder with **Show all** active — respecting the active
  search and filters. If the folder has no MP3s it says so; if only the current page
  has no MP3s, it points to the next page or **Show all**; if a search/filter hides
  everything, it explains that instead of changing your selection.
- **Clear Selection** unticks everything everywhere, on every page.
- The **Selected files** panel on the right shows the live counter, every selected
  file (with its folder) and a `✕` button to remove it.
- **Confirm Selection (N)** is enabled only with at least one selection. It opens
  the metadata editor and passes:
  - `session` — the live `RemoteSession` (still connected over SFTP)
  - `paths` — sorted absolute remote paths, e.g.
    `["/mnt/ssd/music/Album A/01 - Track One.mp3", ...]`
- On the metadata editor, **← Back to file browser** returns to the explorer with
  the same files still selected.

### Metadata editor

The editor opens with a `LOADING` state: only the selected MP3s are downloaded one
at a time to a private `%TEMP%\sshpeg-*` folder on Windows and read with
`mutagen`. The temporary folder is removed again as soon as the preview finishes
(and after every save).

- **Layout** — the 14 fields sit in a compact two-column grid that fits completely
  at the default window size. On smaller windows the form scrolls (mouse wheel or
  scrollbar), and tabbing into a field scrolls it into view. **Enter** in a field
  saves when saving is allowed.
- **Filenames** — names with spaces, apostrophes, `&`, `#`, `%` or non-ASCII/emoji
  characters are handled as-is; every path is quoted only for display.
- **Progress** — while loading or saving, the busy overlay shows the current file,
  stage, per-stage percentage and overall percentage on a determinate progress bar.
  Each row in the right-hand panel switches from its live stage
  (`Downloading… 42%`, `Uploading… 100%`, `Backing up on the Pi… 65%`, …) to its
  final result the moment that file finishes.

Supported ID3 fields (`sshpeg/tags.py`):

| Field | Frame | Field | Frame |
| --- | --- | --- | --- |
| Title | `TIT2` | Composer | `TCOM` |
| Artist | `TPE1` | Publisher | `TPUB` |
| Album | `TALB` | BPM | `TBPM` |
| Album Artist | `TPE2` | ISRC | `TSRC` |
| Year / Recording Time | `TDRC` | Comment | `COMM` |
| Genre | `TCON` | Copyright | `TCOP` |
| Track Number | `TRCK` | Disc Number | `TPOS` |

- **Single file selected** — every field shows the file's current tag value
  (empty tags show `Leave empty to remove`). Saving applies every field: changed
  values are written, and a field you clear removes that tag from the file. The
  file is rewritten as ID3v2.4.
- **Two or more files selected** — the banner shows how many files are selected.
  A field is prefilled only when **all** selected files hold the same non-empty
  value; otherwise it shows `<mixed / leave unchanged>`. On **Save changes**, only
  the fields you actually filled in are applied to every selected file; fields
  left at the placeholder keep each file's own value. If nothing is filled in,
  Save is refused with a hint in the footer.
- **Comments** — the editor reads and writes the user comment frame
  (`desc=""`); technical comment frames such as `iTunNORM` are preserved.
- **Validation** — values are checked before saving (e.g. BPM must be a whole
  number, Track/Disc Number must be `N` or `N/total` with positive numbers, Year
  must be a 4-digit year optionally followed by `-MM` or `-MM-DD`). A problem is
  shown in the footer and nothing is uploaded.
- **No-op saves** — if the edits would not change a file's tags, the file is not
  rewritten or uploaded and no backup is made; it is reported as `Unchanged`.
- **Saving** — for each file in turn the worker downloads a fresh copy, applies the
  edits with `mutagen` and, only if something changed:
  1. uploads the new version to a hidden temporary file (`.sshpeg-<random>.upload.tmp`)
     in the same folder on the Pi and verifies its size;
  2. copies the current remote file to `<filename>.mp3.bak` and verifies its size
     (an older `.bak` for that file is replaced);
  3. atomically swaps the uploaded file into place (`posix_rename`), with a
     rename/restore fallback if the server does not support it;
  4. removes the staged temporary file.
  The local temporary copies are always deleted afterwards. If anything fails before
  step 3, the original MP3 is left untouched; a partial backup is removed, but an
  older `.bak` is kept when this attempt could not even open the backup file. A
  staged upload that could not be removed because the link dropped is cleaned up on
  the next save after reconnecting; other old staged uploads (over an hour old) in
  the folder are swept on later saves.
- **Pi-side failures** — permission denied, a full SSD or a read-only mount are
  reported on the failed row with the folder and the likely cause (e.g.
  `Permission denied writing to '/mnt/ssd/music/Album A' on the Pi…`,
  `Could not create backup 'song.mp3.bak' on the Pi: permission denied…`). Nothing is
  changed on the Pi for that file and the rest of the batch continues.
- **PC-side failures** — if `%TEMP%` has too little free space, Windows denies access
  to it, or the temp folder cannot be created, the row explains that the temporary
  copy could not be stored on this PC; the remote file is not touched.
- **Damaged MP3s** — a file with a broken ID3 header is reported as
  `Could not read ID3 tags (the file may be damaged or not an MP3): …`; a file with
  no ID3 tag at all is editable and gets a new ID3v2.4 tag on save.
- **Result summary** — the right-hand panel lists each file as `Saved` (with the
  updated fields and backup name), `Unchanged`, or `Failed` (with the reason), and
  the banner pill shows `SAVED`, `NO CHANGES`, `PARTIAL` or `FAILED`. One file
  failing never stops the others; ordinary partial failures are shown inline (rows,
  banner and footer) without blocking pop-up dialogs. When any file failed the footer
  reads `Done with problems · N file(s) failed — read the reason on the right, then
  press Edit again to retry.` Buttons: **Edit again** (re-downloads and shows the
  current tags from the Pi) and **← Back to file browser**.
- **Connection lost while loading or saving** — every file that hit the dropped link
  is marked with the connection-lost message, and once the job finishes SSHpeg asks
  `Reconnect now?`:
  - after a dropped load it reconnects and reloads the tags;
  - after a dropped save it reconnects and retries the save with the same form values
    (files that were already updated come back as `Unchanged`, so nothing is written
    twice);
  - if the reconnect fails, the reason is shown with another **Retry/Cancel** prompt;
    cancelling keeps the current screen usable — **Reload tags**, **Save changes**,
    **Edit again** or **Back** will offer to reconnect again when needed.
  While reconnecting, the busy overlay is shown and the window stays responsive.
- **Unreadable files** — if a selected file cannot be downloaded or its tags
  cannot be read, the single-file editor disables the fields and Save, explains
  why in the file list, and offers **Reload tags** to retry. In batch mode the
  form starts with all fields at `<mixed / leave unchanged>` (shared values cannot
  be shown when some files were unreadable) and still lets you apply filled-in
  fields to all selected files; unreadable files are reported as `Failed` in the
  summary.
- **Leaving the screen** — **Back** and **Disconnect** are disabled while files
  are loading or saving. Closing the window during a save asks for confirmation.

---

## Files created on Windows

| Path | Purpose |
| --- | --- |
| `%APPDATA%\SSHpeg\config.json` | remembered Host, Port, Username, Root folder (only when *Remember* is ticked) |
| `%APPDATA%\SSHpeg\known_hosts` | SSH host keys of Pis you have connected to |
| `%APPDATA%\SSHpeg\sshpeg.log` | plain-text log for troubleshooting (no passwords are logged) |
| `%TEMP%\sshpeg-*` | short-lived working folder for the selected MP3s while tags are read or saved; deleted automatically after the job (even on errors) |

Example `config.json` with *Remember* ticked:

```json
{
  "remember": true,
  "host": "192.168.1.50",
  "port": 22,
  "username": "pi",
  "root_folder": "/mnt/ssd/music"
}
```

### Security notes

- **Passwords are never persisted.** `AppConfig.save()` writes an explicit
  whitelist of fields, so no password field can end up in the JSON even by mistake.
  The password lives only in the `RemoteSession` object for the current connection.
- **Host keys:** the first time you connect to a Pi, its SSH key is accepted and
  saved to the app's `known_hosts`. On later connections the key must match; if it
  changed (reinstalled Pi, or a man-in-the-middle attempt) the app refuses to connect
  and tells you which file to delete if the change was expected.
- Passwords are sent over SSH only (encrypted). SFTP is used to list folders,
  download the selected MP3s and upload changed files back to the same paths; the
  `.bak` backups stay on the Pi next to the originals. The Pi environment check uses
  separate SSH exec channels for read-only `python3 --version` / `import mutagen`
  commands, and the explorer's metadata preview runs a fixed read-only Python script
  (sent over an exec channel with the file paths on stdin) that only reads ID3 tags
  with `mutagen`; nothing is installed or modified automatically, and no passwords
  are logged.

---

## Troubleshooting

| Message / symptom | Fix |
| --- | --- |
| `Login failed: the username or password was rejected` | Check username (newer Pi OS has no default `pi` user) and password. Test with `ssh user@ip` in PowerShell. Ensure `PasswordAuthentication yes` on the Pi. |
| `Could not reach the Pi…` | Wrong IP, Pi off, PC and Pi on different networks/VPN, or SSH not running (`sudo systemctl status ssh`). |
| `Connection refused…` | Pi reachable but SSH is not listening on that port. Enable and start `ssh` on the Pi. |
| `Connection timed out…` | Wrong IP or port, firewall blocking port 22, or Pi not on the network. |
| `Host not found…` | Typo in hostname/IP (with `.local`, both devices must support mDNS). |
| `Host key verification failed…` | If you reinstalled the Pi's OS or SD card, delete `%APPDATA%\SSHpeg\known_hosts` and connect again. |
| `Root folder '…' does not exist on the Pi` | Path is case-sensitive; check with `ls /mnt/ssd/music` on the Pi and that the SSD is mounted (`df -h`). |
| `Permission denied…` | The SSH user cannot read the folder. Fix ownership on the Pi: `sudo chown -R pi:pi /mnt/ssd/music` (for exFAT use the `uid`/`gid` mount options). |
| Explorer shows `0 MP3s` but files exist | Only files ending in `.mp3` (any case) are listed; other files are counted as hidden. Check the folder path. |
| A large folder only shows part of its contents | Use **Next ›** / **‹ Prev** or **Show all**; the bar always reads `Showing X–Y of Z items` (or `Showing all Z of Z items`), so no matching item is hidden. |
| Explorer strip says `Pi setup needed · python3 was not found…` | Install Python 3 and mutagen on the Pi: `sudo apt update && sudo apt install -y python3 python3-mutagen`, then press **Recheck**. |
| Explorer strip says `…mutagen is not installed` | Install it on the Pi with `sudo apt update && sudo apt install -y python3-mutagen` or `python3 -m pip install --user mutagen`, then press **Recheck**. |
| Explorer strip says `Could not check python3 and mutagen…` | The SSH server refused/closed the exec channel (check `sshd_config`), the command timed out, or the connection dropped. Check the Pi is reachable and exec is allowed, then press **Recheck**. Browsing over SFTP still works. |
| Explorer says `Tags unavailable · see Preview` / preview says `mutagen is not installed there` | Install it on the Pi: `sudo apt update && sudo apt install -y python3-mutagen` (or `python3 -m pip install --user mutagen`), then press **⟳ Refresh**. If it says `python3 was not found there`, install `python3 python3-mutagen`. Browsing and the metadata editor on Windows still work. |
| A row says `No ID3 tags` / preview says `No ID3 tags in this file` | The file has no ID3 tag yet. Select it and use the metadata editor to add tags; the explorer reads them again after saving or on **⟳ Refresh**. |
| A row says `Tags unavailable` / preview says `Could not read tags for this file` | That file's ID3 header is damaged or it is not a real MP3. Other files in the folder are still previewed and editable; the metadata editor reports the detailed reason when you try to open it. |
| `Remote file '…' no longer exists.` / `is not a regular file` in the editor | The file was moved, renamed or deleted on the Pi after the explorer listed it. Press **Back to file browser**, refresh, and pick it again. |
| `Permission denied` while reading or saving tags | The SSH user needs read **and write** access to the music folder (and the folder itself, for the temporary upload and `.bak` backup). Fix ownership on the Pi. |
| Editor says a file has `no ID3 tags yet` | The file has no ID3 tag (or no tag that was readable). In single-file mode fill in the fields you want; a fresh ID3v2.4 tag is created on save. |
| Field shows `<mixed / leave unchanged>` in batch mode | The selected files differ in that tag, or at least one of them has it empty. Leave it to keep each file's own value, or type a value to apply it to every selected file. |
| Footer says `Nothing to save yet` | Batch mode only sends the fields you fill in; enter at least one value (or press **Edit again**) before saving. |
| Footer shows a validation message (e.g. `BPM must be a whole number`) | Correct the field named in the message. Nothing was uploaded. |
| A save partly failed (`PARTIAL`) | Files already listed as `Saved` were replaced and have a `.bak` on the Pi. Fix the cause shown on the `Failed` row, then press **Edit again** to retry the rest. |
| Want the previous version of a file back | On the Pi, rename `<filename>.mp3.bak` over the file, e.g. `mv "song.mp3.bak" "song.mp3"`. The `.bak` is the exact file as it was before the most recent save that changed it. |
| `Disconnect` / closing the app feels slow | In-flight network calls can take up to the 15 s timeout on an unreachable Pi; the window closes regardless. Closing during an active save asks for confirmation first. |
| `The connection to the Pi was lost. Reconnect to continue.` | The Pi rebooted, went to sleep or the Wi-Fi dropped. Choose **Retry** in the reconnect prompt (or press **Refresh** / **Reload tags** / **Save changes**) to sign in again and repeat the step. |
| `Reconnect failed — Could not reconnect to the Pi…` | The Pi is still unreachable or the credentials/root folder changed. Fix the network, check that the Pi is on and SSH is running, then choose **Retry**. Your selection or edits remain on screen. |
| `Not enough free space on this PC to download…` / `Windows denied access to your TEMP folder…` | Free space on the drive holding `%TEMP%` (usually `C:`), or check antivirus/Windows permissions for `%TEMP%`, then retry. The Pi was not changed. |
| `Could not upload '…': the SSD on the Pi is full.` / `mounted read-only` / `Permission denied writing to '…'` | Free space on the Pi (`df -h /mnt/ssd`), remount the SSD read-write after an unclean unplug (`sudo mount -o remount,rw /mnt/ssd`), or fix folder ownership (`sudo chown -R pi:pi /mnt/ssd/music`). The original MP3 is untouched. |
| `Could not create backup '…' on the Pi: permission denied…` | The SSH user can write files but could not create/replace the `.bak` in that folder. Check ownership/permissions and that the SSD is not full. The original was left untouched. |
| `Could not read ID3 tags (the file may be damaged or not an MP3)…` | The file has a corrupt ID3 header or is not really an MP3. It is skipped; other selected files are still processed. Check the file on the Pi with a player, or remove/repair it. |
| A staged `.sshpeg-….upload.tmp` file is on the Pi | It is a leftover from a save whose SSH connection dropped mid-upload. SSHpeg removes it automatically on the next save after reconnecting (or when it is over an hour old and another file in that folder is saved). It is hidden, ignored by the explorer, and safe to delete manually. |
| Something else | Read `%APPDATA%\SSHpeg\sshpeg.log`; it records connection attempts (without the password), save results and errors. |

---

## How the pieces fit together

- **`sshpeg/tags.py`** — pure local logic: field definitions, `read_tags()` /
  `edit_file_tags()` / `apply_edits()` around `mutagen.id3`, `compute_shared()`
  for batch shared values, `collect_edits()` and `validate_value()`.
- **`sshpeg/remote.py`** — every failure is raised as a `RemoteError` with text meant
  for the user: `ConnectionLostError` (the SSH/SFTP link dropped), `LocalDiskError`
  (the temporary copy could not be stored read or written on the PC) and plain
  `RemoteError` (missing file, Pi permissions, full/read-only SSD, …).
  `RemoteSession` keeps all SSH/SFTP access behind one lock, keeps the connection
  alive with a 30 s keepalive, and offers `reconnect()` (fresh `SSHClient`, same
  credentials, re-validates the root folder). `download()` streams the file into the
  temp folder with a progress fraction and checks free space up front;
  `upload_with_backup()` uploads to a hidden temporary name in the same folder,
  verifies the size, copies the current file to `<remote>.bak`, swaps the new file
  into place with `posix_rename` (falling back to remove + rename with restore from
  `.bak` if the server lacks POSIX rename), removes the staged file, and reports
  `upload` / `backup` / `replace` progress. Leftover staged uploads are removed on the
  next save after a reconnect and old ones are swept per folder.
  `exec_command(command, timeout=15, stdin_data=None, max_output=None)` opens a fresh
  SSH exec channel on the same transport, optionally sends `stdin_data` and closes
  stdin, polls stdout/stderr without blocking, enforces its own deadline, caps each
  stream (64 KiB by default, or the per-call `max_output`), and returns a
  `CommandResult(command, exit_status, stdout, stderr)` with `.ok` and `.output`
  helpers (non-zero exits are returned, not raised). It releases the SFTP lock
  before running the command, so listings and transfers continue concurrently; a
  refused exec channel raises `RemoteError`, and a dropped transport raises
  `ConnectionLostError`.
- **`sshpeg/remote_tags.py`** — pure logic for the explorer's metadata features:
  `REMOTE_TAG_SCRIPT` is the embedded read-only Python script run on the Pi (mirrors
  `tags.read_tags`, returns UTF-8 JSON with per-file tags or an error, and never
  writes); `fetch_metadata(session, paths, report)` reads uncached paths in batches
  of 100 over SSH exec and reports progress; `MetadataCache` stores loaded tags
  (including empty tags for untagged files) and errors per remote path for the
  session; `describe_tag_failure()` turns missing `python3`/`mutagen` or other
  failures into actionable messages; `filter_and_sort_entries()`,
  `entry_matches()`, `search_matches()` and `available_filter_values()` implement
  the search, exact filters and sort order described above.
- **`sshpeg/pi_env.py`** — `check_pi_environment(session)` runs
  `python3 --version`, then `python3 -c "import mutagen; print(mutagen.version_string)"`
  (skipped if `python3` is missing), and returns a `PiEnvironment` with the detected
  versions, notes for missing/failed tools, or `check_error` if the SSH command
  itself could not run. `PiEnvironment.message()` produces the ready text or the
  setup-needed text with the `apt` / `pip` install commands.
- **`sshpeg/metadata_jobs.py`** — `prepare_selected(session, paths, report)` and
  `save_selected(session, paths, edits, batch, report)` run in worker threads,
  never touch Tk, report `JobProgress` (file index, stage, stage fraction and overall
  fraction) plus a `TrackPreview` / `SaveResult` the moment each file finishes, and
  isolate failures per file. A lost connection is flagged on the affected results.
- **`sshpeg/ui/base.py`** — `Screen` provides the busy overlay helpers (including
  determinate progress), background `run` / `run_with_progress`, `run_command`
  (runs `RemoteSession.exec_command` on a worker thread via `AsyncRunner` and
  delivers the `CommandResult` on the Tk main thread), `disconnect_session`
  and `prompt_reconnect(retry)`: asks **Retry/Cancel**, reconnects off the main thread
  behind the busy overlay, calls `retry` on success, and shows the reason with another
  **Retry/Cancel** prompt if reconnecting fails.
- **`sshpeg/ui/explorer_screen.py`** — pagination state (`PAGE_SIZE = 200`, `_page`,
  `_show_all`, `_view_slice()`), batched row rendering (`RENDER_BATCH`) so **Show all**
  stays responsive on very large folders, cross-page selection, the search/sort/filter
  controls (debounced search, sort direction toggle, cached-value filter menus), the
  metadata loading pipeline (background `fetch_metadata` with progress batches and a
  session cache), the **Preview** drawer, and the Pi environment strip
  (`_check_pi_environment()` via `run(check_pi_environment)` with a **Recheck**
  button). **`app.py`** owns the session-wide `MetadataCache`, clears it on a new
  connection and invalidates saved paths after a metadata edit.
- **`sshpeg/ui/metadata_screen.py`** — the screen state machine (`loading`,
  `editing`, `saving`, `done`), busy overlay, form population, validation
  messages, result rows and the `Edit again` / `Reload tags` / `Back` /
  `Disconnect` actions. **`app.py`** routes
  `ExplorerScreen` → `show_metadata(session, paths)` →
  `MetadataScreen._back()` → `show_explorer(session, selected_paths=paths)` so the
  explorer's selection is restored, and calls `confirm_close()` before closing
  the window.
