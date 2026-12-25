"""English FAQ and agent prompt for Smart Planner 1.0."""

from __future__ import annotations

from .config import APP_AUTHOR, APP_NAME, APP_VERSION


def build_agent_prompt_en(version: str = APP_VERSION) -> str:
    return f"""You are helping with the portable {APP_NAME} {version} application.
No installation is required: the executable and the data folder sit side by side.
Local data lives in data/events.json (events), data/settings.json (settings),
data/holidays.json (holiday countries and calendars), data/templates.json
(templates), data/payment_archive.json (archive), data/deliveries.json
(delivery plans), data/notes.json (notes), and data/plugins/ (plugins).
Back up the whole data folder before making changes.

The built-in FAQ is available in the app: Menu (☰) → “FAQ, API and plugins…”.
It contains the complete contracts. In short:
- Local API: 127.0.0.1 only, default port 8765. Enable it in Menu (☰) →
  “Local API”. Auth: Authorization: Bearer <api_token> or ?token=<api_token>.
  The token is stored in data/settings.json (api_token) and shown in
  “Address and token…”.
- GET /health needs no token; GET /events?date=YYYY-MM-DD; GET /search?q=...;
  GET /habits; POST /events (event JSON); POST /habits/<id>/toggle.
- Plugins: .py files in data/plugins with a register(ctx) function.
  ctx.storage, ctx.settings, ctx.window, ctx.add_action(label, callback).
  Plugins are disabled by default and enabled in Menu (☰) → “Plugins”.
- Holidays are managed in Menu (☰) → “Holidays…” (countries, individual
  dates, custom ICS/JSON web calendars). The UI language is chosen in
  Menu (☰) → “Language” (English / Russian / System language). Any main
  section, Planner pill or Time tab can be middle-clicked to open it in a
  detached window (Menu → Window → Detached windows).
Do not edit data/settings.json while the app is running: it may overwrite the
file. Do not enable the API or plugins without a reason. If something is
missing, ask the user for the full built-in FAQ (the “Copy all” button) or a
specific section.
"""


def build_faq_text_en(
    version: str = APP_VERSION,
    agent_prompt: str | None = None,
) -> str:
    prompt = agent_prompt if agent_prompt is not None else build_agent_prompt_en(version)
    return f"""{APP_NAME.upper()} {version} — FAQ, API AND PLUGINS
======================================

0. OVERVIEW
-----------
{APP_NAME} is a local planner, calendar, payments, delivery, habits, notes and
time app for Windows. Keep the folder together: the app executable and the data
folder next to it. It includes a 1M / 3M / year calendar and holidays for any
country, planner with recurring events and reminders, payments with archive,
delivery plans, habits, important dates, notes with tag folders, world clocks,
timer, stopwatch, Pomodoro, date calculator, NTP and detached section windows.
Data is stored locally in data/. The only network features are optional and
explicit: updating holidays from public calendars, checking exact time via NTP,
and the local API on 127.0.0.1 (disabled by default).

Author: {APP_AUTHOR}. Version: {version}.

1. HOW TO USE
-------------
1.1. Calendar and holidays
- Switch 1M / 3M / Year: one month, three months, or all 12 months. Click a
  day to see its events below. Click the month title to pick a month and year.
  “Today” returns to the current date.
- The paperclip locks the calendar/events divider height; it is stored
  separately for 1M and 3M. The “A” button fits the calendar exactly to month
  boundaries.
- Event dots sit under dates; a dot in the corner marks a holiday. Colors and
  visibility are configured in Menu (☰) → “Colors and dots…”.
- Holidays: Menu (☰) → “Holidays” → “Manage holidays…”. Add any number of
  countries (Belarus and Russia work offline; other countries use the public
  Nager.Date service), enable/disable each country, edit or delete individual
  holidays, add custom dates, or connect a web calendar by ICS/JSON URL. Deleted
  source holidays stay deleted after updates. “Update holidays” refreshes all
  enabled sources for the previous, current and next year.
- Language: Menu (☰) → “Language” → English, Russian or System language. The
  choice is saved in settings and the app restarts to apply it. English is the
  default; Smart input understands both English and Russian phrases.

1.2. Planner
- Period modes “Now / 3d / 7d / 30d / All”, grouping by date and hiding
  completed events. The selected mode is remembered.
- Two rows of sections: “Upcoming / Past / Search” and “Important / Payments /
  Delivery / Habits”.
- Quick add supports natural input, for example: “meeting tomorrow at 14:00
  for an hour #work @office” (Russian phrases work too).
- “Important” (Ctrl+7): an event with the Important checkbox appears in the
  month of its date regardless of the year (birthdays, anniversaries); events
  without a date are listed at the bottom under “No date”.
- “Notes” (Ctrl+3): comma-separated tags act as folders (`personal, finance`)
  and show the note inside each folder; untagged notes stay in the general
  list. Folders with a counter expand on click, ↑/↓ buttons change note order,
  and the editor collapses on a header or empty-area click.

1.3. Time
- World clock: cities are sorted by current UTC offset, UTC+14 at the top and
  UTC−11 at the bottom. “Custom city / enter time…” calculates the offset from
  the entered city time and your clock. The paperclip in the header enables
  drag-and-drop ordering of clocks; press it again to lock.
- Timer, stopwatch and Pomodoro. Timer and Pomodoro show a card when finished.
- “Date calculator” at the bottom is split into two groups. On top: minutes,
  hours, days, months, years (empty means 0) and the “Before” / “After”
  buttons calculate from the current time. Below a divider: the “Date” label,
  date field and the “Elapsed time” button share one row and show full years,
  months and days from the chosen date until today. Controls span the full
  width; the tiny “Reset” button in the
  top-right corner of the heading zeroes all fields and sets the date to
  today.
- “Exact time (NTP)” in the menu: check once a day or manually, choose a
  server. The status line shows “Time is accurate” or a drift over 10 seconds:
  “Your clock is behind / ahead by …”.

1.4. Payments, subscriptions and archive
- A payment is an event with the “Payment” checkbox, cost and currency
  (USD/EUR/BYN/RUB). The “paid” mark is shared by Payments, Planner and the
  calendar and is stored per day.
- “Payments” opens from Planner or Ctrl+6. The “Archive” button is to the left
  of “New”.
- The “History” checkbox in the payment editor: a one-time payment moves to
  the archive after being marked (without History it is deleted); a recurring
  payment stays on schedule and adds a record for every paid date.
- Payment tag folders: under the Payments / Archive / New header there are
  All and one button per shared tag. Comma-separated tags in the Tags field
  put one payment into several folders.
- An early mark on a recurring payment closes the current period and advances
  the due date by the recurrence (26.12 marked on 18.12 → 26.01). The period
  stays closed while the archive record exists (or the mark exists without
  History); deleting the record before the due date reopens it, deleting it
  after the due date does not move the date back.
- In the archive, right-click a record: “Restore” (return as unpaid), “Create
  copy” (copy dated today), “Delete” (record only). The list shows 50 records
  and loads more on scroll. “Clear” removes the whole archive after
  confirmation.
- Payments are not shown in “Past”.

1.5. Delivery
- “Delivery” in Planner (Ctrl+8) lists delivery plans. Create plans here with
  the “Create delivery plan” button.
- The editor has title, description, currency, “History” and a month calendar.
  Modes “Delivery / Payment / Usage”: click a day to mark it, click again to
  remove it (for Payment a dialog asks for amount and description), right-click
  clears the day. Completed days cannot be changed by a click, only cleared by
  right-click. For a payment you enter only amount and description — the date,
  title and currency come from the plan.
- Delivery creates an event “Delivery: <plan>” in Upcoming; payment creates a
  regular “Payment: <plan>” in Payments. A usage day is visible only in the
  plan calendar; the day count is shown below it.
- After “Done” the delivery disappears from Upcoming and the payment from
  Payments. If the plan has History enabled, a record goes to Archive; the day
  itself stays in the plan until cleared or the plan is deleted.
- “View” opens the plan calendar for three months; “Edit” updates all linked
  events; deleting the plan deletes them (archive records remain).

1.6. Habits
- A habit is an event with repeats and day marks. The streak is calculated
  from consecutive marks and does not break at a week boundary.
- The card has “Streak” and “Total marks” (how many days were marked all time;
  the streak does not affect it), and below “Total days” — days since the
  event date or habit creation, including today. Missed days lower the streak
  but not Total marks or Total days.
- Seven circles are a sliding window: today on the right, six previous days on
  the left. The window moves automatically at midnight.

1.7. Search and shortcuts
- Ctrl+N — new event, Ctrl+F — quick add, Ctrl+Shift+F — search,
  Ctrl+1/2/3/4 — sections, Ctrl+5 — habits, Ctrl+6 — payments,
  Ctrl+7 — important, Ctrl+8 — delivery, Ctrl+T — test notification,
  Ctrl+Q — quit.
- In Planner, search runs on Enter or the search button, with a short delay;
  the list is not redrawn on every keystroke.
- “Custom value…” in Repeat accepts a calendar interval: `1h3d2m1y` (hours,
  days, months, years). `2m` means every two months, not 60 days; empty units
  are skipped.

1.8. Notifications and sound
- Menu (☰) → “Notifications”: enable, sound, signal repeat, repeat while the
  card is open, conflict check and buffer, test notification.
- “Notification sound: …” opens one window with all 11 signals. Click a name to
  select and play it, press ▶ to preview without changing the choice.
- “Signal repeat” — 1, 2, 3 or 5 times in a row (default 3) so the signal is
  noticeable among other sounds. “Toll” is the longest option.

1.9. Window and appearance
- “Window” → taskbar icon, interface scale 75/100/125/150% (after restart),
  hover tooltips and the “Detached windows” submenu.
- “Start with Windows” creates a Windows Task Scheduler task with the path to
  the current .exe.
- “Colors and dots…”: presets Graphite, Black (OLED), Soft, Light; button
  color; event dot color (or “Same as buttons”); turn dots off.
- Menu (☰) → “Support the project…” — voluntary Boosty (boosty.to/zh0ra),
  Donate.stream (donate.stream/zh0ra) and TON/GRAM address (copy button). All
  features are available without support.

1.10. Detached windows
- Middle-click a section button (Calendar / Planner / Notes / Time), a Planner
  pill (Upcoming… Habits) or a Time tab to open that section in a separate
  non-modal window; a placeholder with “Return to main window” stays in place.
- “Window → Detached windows”: “Free” keeps the window where you place it;
  “Snap to main window” attaches windows to a free edge of the main window,
  matches its height and follows its move and resize.
- “Auto-stretch windows” shares the free width of each side equally between
  its windows; when space runs out, extra windows cascade on top.
- “Remember open windows” saves the open windows, position, size and snap side
  and restores them on the next launch. On Windows shutdown the list is
  captured before child windows can close; when a monitor is disconnected or
  the resolution shrinks, windows return into view.
- Closing a window or “Return to main window” brings the section back;
  minimizing to tray hides detached windows and restores them with the main
  window.

1.11. Sync with Android
- The circular-arrows button in the top bar (left of “Always on top”) starts
  the LAN sync server; a second click opens the window with the PC address and
  a 6-digit pairing code. The code is accepted only while that window is open.
- Window checkboxes: “Start automatically” starts the server with the app;
  “Run in background” keeps the server running after the window is closed
  while the app stays open (including in the tray).
- On the phone: “Settings → Sync with PC” → “Find PC” (or enter the address)
  → code → “Connect”. The PC and phone must be on the same Wi‑Fi network.
  The first sync on a non-empty phone asks “Merge” or “Replace”.
- The “Sync now” button in Planner runs a full sync. The “Auto-sync” toggle
  on the phone syncs on app open, on local changes and via long-poll while the
  app is open; a closed app catches up on the next open.
- Data stays on the local network with no cloud; the PC keeps backups in
  data/sync/backup-* before overwriting. The pairing token is stored only on
  the phone.

2. WHERE DATA LIVES
-------------------
The data folder next to the app executable:
- data/events.json — events. Format: {{"events": [ {{...}}, ... ]}}.
- data/settings.json — window, theme, sound, API, plugins and language
  settings.
- data/holidays.json — enabled countries, holiday occurrences, custom dates,
  web calendars and tombstones for deleted source holidays.
- data/templates.json — user event templates.
- data/notes.json — notepad notes.
- data/payment_archive.json — history of completed payments and deliveries.
- data/deliveries.json — delivery plans.
- data/plugins/ — plugin files *.py (created when the folder is first opened).

Event fields in events.json:
id, title, status ("Done" / "Not done"), date ("YYYY-MM-DD" or null),
time ("HH:MM" or null), description, color, duration_minutes, location, tags
(array of strings), recurrence (null, "daily", "weekly", "biweekly",
"monthly", "yearly", "day_of_month:25", "every_calendar:1h3d2m1y"), habit
(bool), habit_log (array of dates), notify (bool), notify_before_minutes,
snoozed_until, payment (bool), cost (string), currency
("BYN"/"USD"/"EUR"/"RUB"), payment_history (bool), important (bool),
delivery_plan_id, delivery_kind ("delivery"/"payment"), created_at, updated_at.

Backup: close the app and copy the whole data folder. Moving to another
computer: copy the app executable and the data folder next to it. Do not edit
settings.json while the app is running: it saves settings on changes and exit.

3. LOCAL HTTP API
-----------------
3.1. Enabling
Menu (☰) → “Local API” → “Enable API on 127.0.0.1”. “Address and token…”
shows the address, copies the token to the clipboard and gives a request
example. Settings: api_enabled (bool), api_port (default 8765), api_token.
The server listens on loopback only; the port is not opened externally.

3.2. Authorization
All paths except /health require a token:
  Authorization: Bearer <api_token>
or
  ?token=<api_token>
The token is generated automatically on first enable and stored in
data/settings.json as api_token.

3.3. GET /health
No token required. Response: {{"ok": true, "app": "Smart Planner", "version": "..."}}.

3.4. GET /events
Parameters: date=YYYY-MM-DD (optional), limit=1..2000 (default 500). Without
date returns all events. Response:
  {{"events": [{{...}}, ...], "count": N, "date": "YYYY-MM-DD" | null}}
Recurring events return matching occurrences for the requested date.

3.5. GET /search
Parameters: q=string (required), limit (default 500).
Response:
  {{"query": "...", "results": [{{"date": "display", "event": {{...}}}}, ...],
    "count": N}}

3.6. GET /habits
Response:
  {{"habits": [{{"event": {{...}}, "streak": 3, "marks": 12,
               "days": 20, "done_today": true}}, ...]}}
streak — current streak; marks — total marks all time; days — total days
since the event date or habit creation.

3.7. POST /events
Body is a JSON object. You can pass event fields directly, a wrapper
{{"event": {{...}}}} or {{"text": "smart input"}}.
Only title is required (or text from which it is parsed).
Supported fields: title, date, time, description, location, tags,
duration_minutes, recurrence, notify, habit.
Example: {{"title": "Check API", "date": "2026-12-08", "time": "10:00",
"tags": ["work"], "duration_minutes": 30}}
Response 201: {{"event": {{...}}}}. id is generated by the app. Status, color
and exact reminder time are configured in the app.

3.8. POST /habits/<event_id>/toggle
Body: {{"date": "YYYY-MM-DD"}} (optional; today by default).
Response: {{"done": true|false}}. event_id is the habit id from /habits.

3.9. Errors and limits
401 — missing or invalid token; 400 — invalid JSON or missing title;
404 — unknown path; 500 — internal error. The API cannot modify or delete
events: use the app or a plugin for that. Data never leaves the machine.

3.10. Examples
PowerShell:
  $token = (Get-Content .\\data\\settings.json -Raw | ConvertFrom-Json).api_token
  $h = @{{ Authorization = "Bearer $token" }}
  Invoke-RestMethod http://127.0.0.1:8765/health
  Invoke-RestMethod -Headers $h "http://127.0.0.1:8765/events?date=2026-12-08"
  Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
    -Body '{{"title":"Check API","date":"2026-12-08","time":"10:00"}}' `
    http://127.0.0.1:8765/events

curl (Windows 10+ or Linux):
  TOKEN=...; curl -H "Authorization: Bearer $TOKEN" \\
    "http://127.0.0.1:8765/events?date=2026-12-08"
  curl -X POST -H "Authorization: Bearer $TOKEN" \\
    -H "Content-Type: application/json" \\
    -d '{{"title":"Check API","date":"2026-12-08"}}' \\
    http://127.0.0.1:8765/events

For non-ASCII text in PowerShell 5.1, send UTF-8 bytes:
  $body = [Text.Encoding]::UTF8.GetBytes('{{"title":"Meeting"}}')
  Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json; charset=utf-8" -Body $body ...

4. PLUGINS
----------
4.1. Enabling
Menu (☰) → “Plugins” → “Allow local plugins”. Plugins are executable Python
code, so they are disabled by default. Plugins folder: data/plugins (“Open
plugins folder”). After adding a file use “Reload plugins”.

4.2. Contract
- A *.py file in data/plugins; names starting with “_” are skipped.
- A register(ctx) function is required.
- register may return a list of (label, callback) pairs — they also become
  menu items.
- Actions appear in Menu (☰) → “Plugins” → “Actions” and run in the GUI
  thread. An error in one plugin does not crash the app: it is shown in the
  load errors list.

4.3. What ctx provides
- ctx.storage — EventStorage: all(), for_date("YYYY-MM-DD"),
  search("query", limit=50), add(Event(...)), update(Event),
  delete(event_id), habits(), habit_streak(event), toggle_habit(event_id, day).
- ctx.settings — settings: get("key", default), set("key", value).
- ctx.window — main window (can open dialogs and be used as parent).
- ctx.add_action("Label", callback) — add a menu item.

4.4. Example data/plugins/hello.py
  from datetime import date
  from PySide6.QtWidgets import QMessageBox

  def register(ctx):
      def show_today():
          events = ctx.storage.for_date(date.today().isoformat())
          QMessageBox.information(
              ctx.window, "My plans",
              f"Events today: {{len(events)}}"
          )
      ctx.add_action("Count today's events", show_today)
      return [("Show date", lambda: print(date.today()))]

To create an event from a plugin:
  from src.models import Event
  ctx.storage.add(Event(title="From plugin", date="2026-12-08", time="10:00"))

4.5. Debugging
Check that the file is in data/plugins, its name does not start with “_”,
it defines register(ctx), and plugins are allowed. Load errors are shown in a
dialog; after editing press “Reload plugins”. A plugin may write to stdout or
stderr, but a packaged .exe has no console window — run from source for
debugging: python main.py.

5. SHARING WITH SOMEONE ELSE
----------------------------
1) Close the app.
2) Copy the folder with the executable and data/ entirely.
3) The recipient starts the app; all data is already in place.
4) If Windows shows a SmartScreen warning, choose “More info” → “Run anyway”:
   the file is not signed.
5) Antivirus software may flag a PyInstaller build (PDM heuristic). It is not
   an infection; add the folder to exclusions or sign the file yourself.
6) For an agent, copy the text with “Copy prompt” or the whole FAQ with
   “Copy all”.

6. AGENT PROMPT
---------------
{prompt}

7. FREQUENT QUESTIONS
---------------------
- Where are settings? data/settings.json. Edit them while the app is closed.
- Where are detached-window settings? Menu (☰) → Window → Detached windows;
  middle-click a section button to open it in a separate window.
- How do I reset the layout? Delete window_geometry and calendar_split keys in
  settings.json while the app is closed (or set them to null).
- API does not respond: is “Enable API on 127.0.0.1” on, is the port free, does
  the token match? Check GET /health — it works without a token.
- A plugin did not appear: are plugins allowed, does it define register(ctx),
  and does its filename avoid a leading “_”? Press “Reload plugins”.
- Where is the backup? The whole data folder. There is no separate database.
- Can I use it offline? Yes, everything is local. Only explicit holiday updates,
  NTP checks and the loopback API use the network.
- How do I change the language? Menu (☰) → “Language”. English is the default,
  Russian is included, and “System language” follows the OS locale.
"""
