# Smart Planner 1.0

**A compact portable calendar, planner, payments, habits and notes app for
Windows.**

by **z.h.0.r.a**

**English** · [Русский](README.ru.md) · [Download](https://github.com/zh0ra11/smart-planner/releases/latest) · [Source](https://github.com/zh0ra11/smart-planner)

<img src="screenshots/en/calendar.png" width="330" alt="Smart Planner calendar">

Smart Planner is a portable desktop app that lives in a narrow panel at the
right edge of the screen. It keeps everything in one place: calendar and
holidays, plans and reminders, recurring payments and their archive, delivery
plans, habits, important dates, notes, world clocks, timer, stopwatch,
Pomodoro and a date calculator. No installation, no account, no cloud.

The interface is English by default; Russian and the system language can be
chosen in Menu (☰) → Language, or started with `--language ru|en|system`.

## Download

Grab the latest release from
[GitHub Releases](https://github.com/zh0ra11/smart-planner/releases/latest):

- **Windows 10/11 x64** — `SmartPlanner.exe` (single portable file).
- **Linux x64** — `SmartPlanner-linux-x86_64` (make it executable:
  `chmod +x SmartPlanner-linux-x86_64`), plus optional
  `smart-planner.desktop` and `smart-planner.png`. For a menu entry, put the
  binary at `~/.local/bin/SmartPlanner`, copy `smart-planner.desktop` to
  `~/.local/share/applications/` and `smart-planner.png` to
  `~/.local/share/icons/` (the shortcut runs `SmartPlanner` from `PATH`; if
  `~/.local/bin` is not in the graphical session's `PATH`, put the full path
  in `Exec=`).
- **Android 8.0+** — `SmartPlanner-0.3.3.apk` (phones and tablets, no Google
  services, no cloud). Install it manually allowing unknown sources; see the
  [Android](#android) section below.

Put the executable in its own folder and run it. On first launch the app
creates a `data/` folder next to the executable; on Windows you can also move
the whole folder anywhere or copy it to another PC to carry your data.

The executable is not code-signed, so Windows SmartScreen may ask for
confirmation. Some antivirus products flag unsigned PyInstaller builds as a
false positive. The full source code is in this repository — inspect it,
build it yourself, or change anything you need.

## Highlights

- **Calendar** — 1 month / 3 months / full year, holiday and event dots, a
  draggable divider between the calendar and the day list, and a pin that
  locks the chosen height.
- **Holidays** — enable any number of countries at once (Belarus and Russia
  work offline; 200+ other countries are loaded from the open Nager.Date
  service), edit or delete individual holidays, add custom dates and connect
  your own ICS or JSON web calendar. Updates refresh the previous, current
  and next year.
- **Planner** — pinned two-row section bar: Upcoming / Past / Search and
  Important / Payments / Delivery / Habits. Smart input understands phrases
  like `meeting tomorrow at 14:00 for an hour #work @office` (Russian phrases
  work too). Double-click a card to preview the full event. For recurring
  events, “Done” applies to a single occurrence; a missed due date stays in
  Upcoming for up to 30 days.
- **Payments and archive** — an event can be a payment with amount and
  currency (USD, EUR, BYN, RUB). Mark it paid for today; one-time payments
  move to the archive when History is enabled, recurring payments stay on
  schedule and add a record per paid date. Tag comma-separated folders filter
  payments. Paying a recurring payment early closes the current period and
  advances the next due date.
- **Delivery plans** — a plan with a month calendar and three mark types:
  delivery, payment and usage day. It creates linked events in Upcoming and
  Payments; with History, completed records go to the archive.
- **Habits** — streak and total marks, total days since the start, and seven
  sliding circles with today on the right.
- **Important dates** — birthdays, anniversaries and other yearly dates
  grouped by month, ignoring the year.
- **Notes** — tags act as folders, notes can be reordered, and the editor
  collapses with a click.
- **Time** — world clocks, timer, stopwatch, Pomodoro, date calculator and
  optional exact-time check via NTP.
- **Detached windows** — middle-click any section, Planner pill or Time tab
  to open it in a separate non-modal window. Windows can stay free, snap to
  the main window, auto-stretch across the free screen edge, remember open
  windows across restarts and survive Windows shutdown.
- **Android app and Wi‑Fi sync** — an Android app (calendar 1/3 months/year,
  planner, payments, delivery, habits, important dates, notes, time,
  reminders) and two-way LAN sync with the desktop app, including auto-sync
  while the mobile app is open. No cloud and no Google services; the first
  pairing uses a 6-digit code.
- **Extras** — 11 notification sounds with repeat count, six themes, UI scale
  75–150%, tray icon, taskbar icon toggle, Windows autostart option, custom
  recurrence (`1h3d2m1y`, `2m` = two calendar months), JSON import/export,
  `.ics` import, local HTTP API on `127.0.0.1` (disabled by default) and local
  `.py` plugins (disabled by default).

## Screenshots

| Calendar | Planner |
|---|---|
| <img src="screenshots/en/calendar.png" width="300"> | <img src="screenshots/en/planner.png" width="300"> |

| Payments | Delivery |
|---|---|
| <img src="screenshots/en/payments.png" width="300"> | <img src="screenshots/en/delivery.png" width="300"> |

| Notes | Important dates |
|---|---|
| <img src="screenshots/en/notes.png" width="300"> | <img src="screenshots/en/important.png" width="300"> |

| Search | Time — Pomodoro |
|---|---|
| <img src="screenshots/en/search.png" width="300"> | <img src="screenshots/en/time.png" width="300"> |

## Android

The Android app brings the same core to a compact mobile interface:
**Calendar** (1 month / 3 months / year; holidays come from the PC data),
**Planner** with quick input, **Payments** and archive, **Delivery**,
**Time** (world clocks, timer, stopwatch, Pomodoro, date calculator),
**Habits**, **Important dates**, **Notes** and **Settings** (language, theme,
bottom/side/right navigation, Back behaviour, default tab, `.sp` backup).
Local reminders work offline; on Android 13+ the app asks once for the
notification permission when you first save an event with a reminder. On
Xiaomi, Samsung, Vivo, OPPO/realme, OnePlus and Huawei the settings include a
“Reminder reliability” card with auto-launch and battery shortcuts.

**Install:** download the APK and open it on the phone (allow installs from
unknown sources). The APK is signed with a release key; sources live in
[`mobile/`](mobile/README.md).

**Sync with the PC (local Wi‑Fi):**
1. On the PC click the circular-arrows button in the top bar (left of
   “Always on top”) — the sync server starts; click again to open the window
   with the address and a 6-digit code. The window has “Start automatically”
   and “Run in background” checkboxes.
2. On the phone: “Settings → Sync with PC” → “Find PC” (or enter the address)
   → code → “Connect”. The first sync on a non-empty phone asks “Merge” or
   “Replace”.
3. The “Sync now” button in Planner runs a full sync. The “Auto-sync” toggle
   in phone settings syncs on app open, on local changes and via long-poll
   while the app is open; a closed app catches up on the next open.
4. Keep the PC and phone on the same Wi‑Fi network; data stays on the LAN
   and the PC keeps backups in `data/sync/backup-*` before overwriting.

> **Upgrading from the 0.3.2/0.3.3 debug build:** the release APK is signed
> with a different key and will not install over a debug build. Export `.sp`
> (or sync with the PC), uninstall the old app, install the release APK,
> import `.sp` and pair sync again. Normal release → release updates keep
> data and pairing.

## Data and privacy

All data is stored locally. There is no account, no cloud sync, no telemetry
and no advertising. Nothing is sent anywhere unless you use an optional
network feature or open a link yourself.

In the portable folder the app uses `data/` next to the executable:

| File | Contents |
|---|---|
| `data/events.json` | events, plans, recurrences, habits, payments |
| `data/settings.json` | language, window, theme, sound, API and plugin settings |
| `data/holidays.json` | enabled countries, holidays, custom dates, web calendars |
| `data/templates.json` | user event templates |
| `data/notes.json` | notes and tag folders |
| `data/payment_archive.json` | completed payments and deliveries with History |
| `data/deliveries.json` | delivery plans and marked days |
| `data/plugins/` | local `.py` plugins, disabled by default |

Backup or move the app: close it and copy the whole folder, including
`data/`.

Optional network features are explicit: updating holidays from Nager.Date or
a custom ICS/JSON URL, checking time via NTP, and the local API on
`127.0.0.1` (disabled by default, protected by a token). The app works
offline; the built-in FAQ (Menu → FAQ, API and plugins…) describes the API,
plugins and data files in detail.

`data/` is never committed to Git.

## Run from source and build

Requirements: Python 3.12+ (3.15 x64 is the primary target) and PySide6.
On Windows, use a 64-bit Python. Linux also needs the usual Qt/X11 or Wayland
runtimes.

```bash
python -m venv .venv
# Windows: .venv\Scripts\python
# Linux:   .venv/bin/python
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

Useful command-line options:

| Option | Description |
|---|---|
| `--language en\|ru\|system` | Interface language (saved to settings.json) |
| `--country BY\|RU` | Default offline holiday country |
| `--smoke-test` | Start, process events for ~1.5 s and exit with code 0 |
| `--add "text"` / `--today` / `--search "query"` | CLI without opening a window |
| `--json` | JSON output for `--add` / `--today` / `--search` |

`SMARTPLANNER_DATA_DIR` points the app to a separate data folder (handy for
tests or a second profile).

### Build the Windows executable / Linux binary

Install PyInstaller (and Pillow if you want to regenerate icons) and run the
spec file:

```bash
.venv/bin/python -m pip install pyinstaller pillow
.venv/bin/python -m PyInstaller smart_planner.spec --noconfirm
```

On Windows the result is `dist/SmartPlanner.exe`; on Linux it is
`dist/SmartPlanner`. The spec bundles PySide6, the Qt plugins and the
`resources/` folder from this repository. Icons are in
`resources/icons/app_icon.{svg,png,ico}`.

## Source layout

```text
main.py                 entry point
src/                    application code (PySide6)
resources/              icons, version info
screenshots/            English and Russian screenshots for README
requirements.txt        runtime dependency (PySide6)
smart_planner.spec      PyInstaller spec (onefile)
LICENSE                 MIT license
README.md               this file
README.ru.md            Russian README
mobile/                 Android app sources and README (Kotlin/Compose)
```

## Support

Optional support: [Boosty](https://boosty.to/zh0ra) ·
[Donate.stream](https://donate.stream/zh0ra) · TON/GRAM:
`UQAswo2jh7Tzq8vZtL-QycrE5US-XOOh6409rkj_nFaXfIBH`. Every feature works
without it.

## License and author

MIT License — see [LICENSE](LICENSE).

Copyright (c) 2026 **z.h.0.r.a** (Smart Planner). You may use, modify and
redistribute the app and source; keep the copyright and license notice and
credit the author.
