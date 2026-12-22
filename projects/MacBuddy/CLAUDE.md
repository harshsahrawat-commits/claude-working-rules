<!-- Copy of CLAUDE.md from harshsahrawat-commits/MacBuddy at commit b902c8f, copied whole on 2026-12-22.
     Never edit it here: change the project's own file, and this copy follows within the hour.
     scripts/public_check.py holds a copy back only when it holds something shaped like a key. -->

# CLAUDE.md

@docs/working-rules.md
@docs/code-review.md

<!-- The two lines above load the owner's working rules and review standard, copies kept current by the
     master's robot; never edit them here. Below are this project's own rules only. -->

## What this project is

Mac Buddy, a native macOS app in Swift: a small floating companion, Pebble, that shows CPU, graphics and memory use, gives calm advice, and keeps its history on the Mac. It is public source code that people build themselves (`README.md`); there is no server, no account and no download yet.

## Commands

`CONTRIBUTING.md` holds them. They need an Apple-silicon Mac: `./scripts/build.sh`, then `./scripts/check.sh`, `./scripts/scheduler-check.sh`, `python3 scripts/install-checks.py` and the app's own `--runtime-checks`. `swift test` is not the way in. A cloud session cannot build the app; its pull request's check does, on GitHub's Mac.

## Production

There is none beyond `main` itself: `./scripts/install.sh` brings a person's own copy up to whatever is on `main`. A signed, ready-to-run download waits for the owner (`docs/DISTRIBUTION.md`).

## Supermemory

This project's space is `repo_macbuddy__b83a56686e89ee0f`, pinned in `.claude/.supermemory-claude/config.json`. Never read or write `repo_macbuddy__82c663473ca51117`, which the plugin works out for itself when nothing is pinned. Move no memories between spaces unless the owner asks again, and check a memory against the source before using it.

## The words we use

- **Pebble:** the character on the screen. **Strip**, **expanded panel** and **dashboard:** the app's three views, as in `README.md`.

## Code review in this project

<!-- docs/code-review.md calls this section "This project". -->

- **Who uses it:** the owner, and anyone who builds the app from this repository to watch their own Mac.
- **The default branch is `main`; the required checks are** "ARM64 build and isolated checks" and "Shared rules change only through their robot" (`.github/workflows/ci.yml`). GitHub does not enforce them, so whoever merges looks that both are green on that commit.
- **A change is sensitive when it touches** a person's saved history or preferences (`History.swift`, `Models.swift` and `OverlayPreferences.swift` in `Sources/MacBuddyCore/`; `MonitorModel.swift` and `SettingsView.swift` in `Sources/MacBuddy/`); the installer and anything that replaces or removes an installed app (`scripts/install.sh`, `scripts/install-lifecycle.swift`); the readers of the Mac's sensors and processes (`Sources/NativeTelemetry/`, `Sources/MacBuddyCore/Telemetry.swift`); or `.github/workflows/`. Payments, accounts and a server: none yet.
- **Planted faults use,** on a Mac, `./scripts/check.sh` and `./scripts/scheduler-check.sh`, and for the installer `python3 scripts/install-checks.py` (with `--native` when `install-lifecycle.swift` changes). `check.sh` also reads the Mac's live process counters; none of them opens the person's own history. A cloud reviewer cannot run them and says so in its summary.
- **A reviewer also checks these,** from `CONTRIBUTING.md` and `docs/PRIVACY.md`:
  - Existing preferences and history still open after the change, with a test.
  - A reading that is not available says so; it is never shown as zero or guessed.
  - The app never quits another process, never sends anything off the Mac, and changes a setting of macOS only when the person turns on its switch (starting at login, notifications).
  - No personal history, logs, keys or unredacted process lists in the repository.
