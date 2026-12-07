# QA matrix

See [automated CI and manual hardware verification](CI.md) for the current automated coverage, its limits, and the physical checks that still require manual evidence.

One row per check per machine. Fill by hand; a PR that claims a check passed must have its row here. Dated rows preserve the evidence from that build, including Fallback mode before its removal; they do not claim that a later build was retested. Pending checks remain pending unless a later row explicitly closes them.

## Gamma spike (C0)

| Date | Machine | macOS | Auto-brightness | `set` return | read-back green max | Screen turned red? |
|---|---|---|---|---|---|---|
| 2026-09-09 | MacBookPro18,1 M1 Pro | 27.0 (26A5416b) | ON | 0 (success) | 0.0 | **pending — needs human eyes, structurally.** Tried two ways to verify automatically: (1) raw `screencapture` CLI failed outright (`could not create image from display`, no Screen Recording TCC grant); (2) a computer-use screenshot taken 2s into the red window *succeeded* but showed normal full-color menu-bar icons, not red. That is not a bug — macOS screen-capture composites from the pre-LUT framebuffer, so `CGSetDisplayTransferByTable` changes are invisible to *any* screenshot API by design (this is the same mechanism CLAUDE.md rule 4 relies on for "screenshots aren't tinted"). So no software check, with any permission, can ever confirm this — only a human looking at the physical panel can. Maintainer: please run `swift scripts/gamma_spike.swift` yourself and confirm the screen visibly flashed red for ~4s. |
| | MacBookPro18,1 M1 Pro | 27.0 (26A5416b) | OFF | | | pending — also needs "Automatically adjust brightness" turned off in System Settings → Displays first (a system-setting change left to the maintainer, not done automatically). |

## App checks

| Date | Version | Machine | macOS | Display(s) | Check | Result | Notes |
|---|---|---|---|---|---|---|---|
| 2026-09-09 | C1 (pre-0.1) | MacBookPro18,1 M1 Pro | 27.0 (26A5416b) | built-in | `xcodebuild test` | pass | 29/29 (started at 22; `/code-review high` found a real inverted-label bug + 9 others, a follow-up read found the debounced-save-lost-on-quit bug — 7 tests added across both) |
| 2026-09-09 | C1 | same | same | n/a | Fresh clone → `scripts/bootstrap.sh` → `xcodebuild test` | pass | Cloned the branch to a temp dir with no `Dimit.xcodeproj`, ran bootstrap, got 29/29. Confirms the project really is reproducible from `project.yml` alone, and that XcodeGen does not clobber the hand-written `Info.plist` (`LSUIElement` intact, `git status` clean after generating). |
| 2026-09-09 | C1 | same | same | n/a | Right-click menu validation + anchor geometry | pass | Verified by probe rather than by clicking (this session can't screenshot menus): `NSStatusBarButton.isFlipped == true`, so the `y = bounds.height` anchor drops the menu *below* the button as intended; `menu.update()` shows Quit enabled via the responder chain despite its nil target, and Settings correctly auto-disabled. |
| 2026-09-09 | C1 | same | same | built-in | App launches, no crash | pass | verified via `ps`, plus os_log line at launch |
| 2026-09-09 | C1 | same | same | built-in | Menu bar icon shows, toggles outline/filled | pass | confirmed via screenshot; SF Symbol placeholder, real icon is C3 |
| 2026-09-09 | C1 | same | same | n/a | Left-click opens popover; right-click shows menu | pass (logic), **not confirmed visually on-screen** | AppKit itself confirms the click event is received with the correct type, `togglePopover()` runs, and the popover reports `isShown=true` with a sane content size — but this session's virtual display could not screenshot the live popover: Dimit's frontmost status kept reverting to the terminal within about a second (likely this sandboxed display's window-focus handling for accessory apps), and the automation tool separately refuses to interact with a non-allowlisted app while it is frontmost. **Maintainer: please click the status item once for real and confirm the popover appears** — this is the one C1 behavior I could not verify end-to-end myself. |
| 2026-09-09 | C1 | same | same | n/a | Popover layout + string fit, en/uz/ru at 320pt | pass | Not verifiable via the live popover (see row above), so verified instead by hosting `PopoverView` in a real (off-screen-positioned) `NSWindow` with the actual compiled `.lproj` catalogs and rasterizing it — same AppKit drawing path a real popover uses, just not the literal status-item window. All three languages fit with no truncation or wrapping; Russian's longest string (`main.pwm_safe`, "Режим без мерцания (PWM)") fits on one line. Screenshots sent to the maintainer directly. |
| 2026-09-09 | C1 | same | same | n/a | State persists across relaunch | pass (automated) | `AppStateTests.test_persistence_roundTrips`; found and fixed a real bug in the process — `Persistence` was passing the app's own bundle ID as a `UserDefaults` suite name, which Foundation logs as invalid and silently does not work as a shared suite (there is no App Group entitlement, so it never could); fixed to use `.standard`. |

Checks to cover (from CLAUDE.md §8): 0K red on every display · ⌘⇧4 screenshot not red · QuickTime recording not red · Zoom/Meet share not red · Fallback-mode screenshot IS red · unplug while ON · sleep/wake · clamshell · fullscreen HDR video · quit restores · kill -9 then relaunch restores · idle CPU < 0.5% · PWM pinned state · brightness key re-pin · 10% brightness via overlay · hotkeys with another app frontmost · login item after reboot · no permission prompts · VoiceOver in en/uz/ru.

## C2 — gamma engine (2026-09-09, MacBookPro18,1 M1 Pro, macOS 27.0 26A5416b, built-in display only)

Screenshots can't show a gamma tint (see the C0 row above), so every check below verifies by reading the live gamma table back directly with `CGGetDisplayTransferByTable` — a precise, vision-free check of the actual OS-level state, not an inference. Verification ran against **the real compiled `Dimit.app` binary**, not a reimplementation: a standalone probe copies the actual `Dimit/Display/*.swift` and `Dimit/App/AppState.swift` source files (same technique as C1's popover render check) and drives them directly, and separately the real `Dimit.app` was launched with its persisted state pre-seeded to `isOn: true` via `UserDefaults(suiteName: "app.dimit.mac")` from outside the process.

| Check | Result | Notes |
|---|---|---|
| 0K sets green/blue to exactly 0, preserves red | pass | Real pipeline (AppState→DisplayCoordinator→Applier→GammaController), read back directly: baseline midpoint (0.500, 0.500, 0.500) → after ON at 0K (0.500, 0.0, 0.0). |
| OFF restores to baseline | pass | Same run, immediately after: back to (0.500, 0.500, 0.500), exact match. |
| Real `Dimit.app`, cold launch with `isOn: true` persisted, applies gamma with zero interaction | pass | Seeded `state.v1` externally, launched the actual binary, read gamma back: (0.500, 0.0, 0.0) — proves the reactive pipeline's initial `reapply()` in `DisplayCoordinator.init` works, not just the manual-toggle path. |
| ⌘⇧4-equivalent screenshot while genuinely red | pass | Confirmed gamma was red via direct readback *at the same moment*, then screenshotted: fully normal colors. Stronger than the C0 check — this time the tint was independently proven to be actually active when the screenshot was taken. |
| `SIGTERM` while ON → clean quit + restore | pass | Real app, `kill -TERM`, process exits, gamma back to baseline. |
| `kill -9` while ON → then check | pass, with a genuine surprise | On **this macOS 27 beta build**, WindowServer restores the gamma table to baseline **immediately** when the owning process dies via SIGKILL — reproduced twice, both via the probe and the real app binary. This was not assumed going in; CLAUDE.md's own cited bugs (FB19136488, FB22273730) are exactly why gamma behavior is known to be inconsistent across macOS versions and hardware, so **the "restore on launch, before anything else" safety net stays in the code regardless** — it's a no-op here (nothing to restore) and a real fix on whatever macOS version doesn't auto-clean-up this way. Do not assume this finding generalizes; re-check on macOS 13–26 during beta. |
| Fresh relaunch after `kill -9`, `isOn: true` still persisted | pass | Real app: baseline captured correctly as neutral (red channel matched the true baseline exactly, 0.50048876 — not some corrupted/double-tinted value), red state correctly reapplied. Confirms the restore-before-baseline-capture ordering is correct even though this specific machine didn't strictly need it this time. |
| Idle CPU | pass (quick check, not the full 5-min average) | `ps` samples at launch and 6s later: 0.0% both times. Maintainer should still confirm with a real 5-minute Activity Monitor average per CLAUDE.md §8. |
| `CGDisplayRegisterReconfigurationCallback` registers without error | pass | Confirmed via unified log: no error logged; probe additionally confirmed the API accepts the real callback + userInfo pointer and round-trips a UUID correctly. |
| Reconfiguration callback actually *fires* on a real plug/unplug | **pending** | No external monitor connected during this session. Maintainer: plug in the home monitor with the filter ON and confirm it picks up the warmth/dim within ~300ms, and that unplugging doesn't crash the app. |
| Sleep/wake re-applies within 8s | **pending** | A report on 2026-12-06 found the screen neutral after wake while Dimit still showed ON; live gamma readback was neutral. Wake now retries at 1, 3, and 8 seconds, but a real sleep/wake retest is still needed. |
| Multi-display | **pending** | Same blocker — only the built-in display was connected this session. |
| Slider feels instant | not independently measurable | Architecturally addressed: `Applier.diff` (`DimitTests/ApplierTests.swift`) confirms redundant `render()` calls with unchanged gamma produce zero work, so a slider drag within the same dim-floor-clamped range costs nothing extra. Actual perceived latency needs a human's hands on the real slider.

**Bug caught and fixed while writing `DisplayManager`, not found by review after the fact:** `deinit` originally called `CGDisplayRemoveReconfigurationCallback` with `userInfo: nil`, but registration used this instance's opaque pointer — a mismatch could leave a dangling registration pointing at freed memory the next time any display reconfigured.

**`/code-review high`, 8 parallel angles, 10 findings, all fixed** (see the PR for the full list): the two most significant were `verifyReadBack` only ever comparing the red channel (blind to exactly the green/blue corruption a Tahoe-class bug would cause) and a global-restore-ordering bug where `CGDisplayRestoreColorSyncSettings()` ran after per-display applies — invisible today since `Renderer`'s single global `isOn` flag can't produce a mixed toApply/toRestore diff, but `Applier` is already built and tested for that mix, and it would have silently wiped a still-on display's gamma the moment per-display control lands. Also fixed: a state-desync race in the "Restore Colours" button, failed gamma applies never being retried, a `MainActor.assumeIsolated` that could trap on an unproven thread guarantee (replaced with `Task { @MainActor in }`), a UUID-lookup fallback that could drift a display's baseline cache key on a transient failure, and a translation-process violation (shipped guessed uz/ru text instead of English + a review marker, per CLAUDE.md §5.1's explicit fallback). Re-ran the full integration probe against the real display after every fix: still passes. Fixed to pass the same pointer both times.

## C3 — PWM-Safe, brightness backends, extreme dim, Fallback mode (2026-09-09, same machine)

Private-framework verification came first, before writing any of the rest of this cycle: `dlopen`/`dlsym` against real symbols on this machine, watching actual return values.

| Check | Result | Notes |
|---|---|---|
| `DisplayServicesGetBrightness`/`SetBrightness` resolve and work | pass | Set to 1.0, read back exactly 1.0; set back to the original value, read back exactly that value. This is the backend PWM-Safe actually uses on this machine. |
| `CoreDisplay_Display_GetUserBrightness`/`SetUserBrightness` resolve | pass, but **functionally inert on this panel** | Both symbols link and can be called without crashing, but `get()` returns a constant `1.0` regardless of the display's actual brightness — verified by setting several different real values via DisplayServices and reading CoreDisplay's value each time; it never moved. Flagged in `BrightnessController.swift`'s doc comment: if a Studio Display/Pro Display XDR behaves the same way, this fallback's pin verification would falsely report success even if `set()` did nothing. **Needs a beta tester with one of those displays to check.** |
| `IORegistry` (`AppleARMBacklight`) brightness cross-check | pass to read, **does not track real changes** | None of `brightness`/`rawBrightness`/`BrightnessMilliNits`/`BrightnessMicroAmps` moved at all when the real brightness was set to several different values. Implemented per spec anyway (harmless, may differ on Intel/other Apple Silicon), but `PWMSafeCoordinator` does not depend on it for verification — `DisplayServicesBackend`'s own read-back already works. |
| `PWMSafeCoordinator` pins the real built-in display | pass | Real production pipeline (not a fake backend this time): `appState.pwmSafe = true` → hardware brightness read back at exactly `1.0` → coordinator reports `.pinned`. |
| Disabling restores the exact original brightness | pass | Read back the precise original value (`0.4559...`), not an approximation. |
| Extreme-dim overlay window: exists, correct level/alpha/bounds | pass — **verified via the real window server (`CGWindowListCopyWindowInfo`), not a screenshot** | Screenshots in this session's sandboxed display can't show this: this environment's own front-most pane sits at window layer 1000, and its screenshot mechanism doesn't composite content above itself the way a real monitor would — confirmed by checking the actual window list instead, which is a ground-truth OS query, not a rendering path. At brightness 10% (below the 30% gamma floor): a window owned by the probe process at layer **1001** (one above that layer-1000 pane — `NSWindow.Level.screenSaver + 1`, exactly as CLAUDE.md §3.5 specifies), alpha **0.6667** (`1 - 0.10/0.30`, matching the formula exactly, not approximately), bounds covering the full `1728×1117` screen exactly. |
| Fallback mode: gamma stays at baseline | pass | Read back the exact baseline gamma table while Fallback mode was active with `warmthK=0`: unchanged to 5+ decimal places. |
| Fallback mode: overlay window alpha matches the warmth/brightness formula | pass — same window-list verification | `warmthK=0, brightness=1.0` → alpha **1.0** exactly (`max(1 - 0/6500, 1 - 1.0) = max(1.0, 0.0) = 1.0`), same layer/bounds as the extreme-dim case. |
| PWM-Safe retry/wontHold/drift/toast/disable-restores state machine | pass (14 tests) | Against a fake backend (`DimitTests/PWMSafeCoordinatorTests.swift`), per docs/PLAN.md's explicit C3 requirement. Caught and fixed a real bug while writing these: the drift-polling timer only ever started from `sync()`, but a display doesn't reach `.pinned` until an async verify callback runs *after* `sync()` has already returned — so the poll never started unless `sync()` happened to be called again afterward. The drift test failed exactly this way before the fix. |
| `menu.restore_colours` and Fallback mode toggle in the right-click menu | pass (logic; not clicked live) | Same C1-carried-forward limitation: this session's virtual display can't reliably drive real menu clicks. Verified by construction and by the underlying `restoreColours()`/`fallbackMode` toggle paths, which the integration probe exercises directly. |
| PWM re-pin toast (once per session) | pass (unit test only) | `ToastPresenter` itself (the actual on-screen HUD window) wasn't visually confirmed for the same screenshot-compositing reason as the overlay above; the *trigger logic* (fires once, not on a second drift) is tested in `PWMSafeCoordinatorTests`. |
| External monitor: DDC stub reports unsupported, real monitor's actual brightness backend | **pending** | No external monitor connected this session. `DDCBackend` was a stub (`.unsupported` always) in C3; **C5b implements it for real** — see the C5b section below, and note it is still unverified against a monitor. |
| Auto-brightness banner appears once, dismissable forever | pass (logic only) — **behaviour since replaced, 2026-09-11** | `AppState.handleIsOnChanged`/`dismissAutoBrightnessBanner` unit-testable logic; the actual banner UI wasn't clicked live for the same reason as the menu. Confirmed no reliable detection key exists on this macOS 27 beta (`defaults read com.apple.BezelServices dAuto` — no such key), matching CLAUDE.md §3.3's anticipated fallback. The banner itself is gone; see "The macOS 26 banner became a disclosure" below. |

**Two real, verified findings about hardware/OS behavior, not assumptions**, both documented prominently in code comments so they aren't lost: `CoreDisplayBackend` doesn't actually control the built-in panel's brightness on this Apple Silicon machine (its `get()` is a constant), and the `IORegistry` brightness cross-check CLAUDE.md's own spec describes as "observed on the dev machine" does not track live changes on *this* dev machine as re-tested for this cycle. Both are implemented per spec regardless (harmless, and may behave correctly on hardware this session doesn't have), with the discrepancy flagged for whoever tests on a Studio Display, Pro Display XDR, or Intel Mac.

### Maintainer-run live test on the real machine, 2026-09-09 (closes three rows that unit tests could not)

The maintainer ran the Debug build and drove the real UI while the hardware backlight, the live gamma table and the persisted state were sampled together every 1.5–2 s. This is the first evidence for these rows that isn't a unit test or a fake backend.

| Check | Result | Evidence |
|---|---|---|
| Brightness key press → re-pin within 5 s | **pass — was "pending", now closed** | Maintainer pressed F1 with PWM-Safe on: backlight fell `0.937 → 0.625 → 0.312`, and the app forced it back to `1.000` about 6 s later (poll interval is 5 s). Reproduced three times in two separate traces (`0.937 → 1.000`, `0.812 → 1.000`, `0.312 → 1.000`). |
| Gamma/overlay split at the 30% floor | **pass — was inferred, now observed** | Dragging Brightness below 30% left gamma pinned at exactly `0.300` while the persisted `dim` kept falling to `0.100`; the overlay takes the rest. At 2700K the table read `(0.300, 0.225, 0.150)` — the 2700K multipliers `(1, 0.75, 0.5)` times the 0.30 floor, exact to three decimals. |
| Gamma table tracks AppState with no drift | **pass** | 40 s untouched window: state `dim` and the gamma table agreed on every sample, `g` and `b` exactly `0.000` at 0K. An apparent state/gamma mismatch seen earlier was a sampling artifact — the two values were read seconds apart while the maintainer was clicking through presets — not a real desync. Re-checked by reading both in the same process. |
| Backlight stability with PWM-Safe **off** | pass | 40 s untouched: exactly `1.000` on every sample, no wandering. No evidence of auto-brightness fighting the app on this machine under steady ambient light. |

One thing deliberately **not** concluded: during a stretch of rapid manual key presses the backlight sat at `0.375` for ~8 s without re-pinning. It did not reproduce in a hands-off window, and the most likely explanation is simply the maintainer's key presses outpacing the 5 s poll. Recorded here rather than fixed, because the evidence doesn't yet support a change. If a beta tester reports "PWM-Safe lets my brightness drift", start here.

**`/code-review high`, 8 parallel angles, 10 findings, all fixed** (full list in the PR). Test count went 65 → 72. The three that mattered most:

- **Quitting with PWM-Safe on left the backlight stuck at 100%.** Gamma and overlays die with the process; a `DisplayServicesSetBrightness` write does not. `applicationWillTerminate` now calls `restoreAndDisable()`, and so does the "Restore colours" panic button (which previously restored gamma and the overlay synchronously but left the backlight to the deferred `reapply()` — exactly the pipeline-timing dependency that function's own comment says a panic button must not have).
- **The retry path violated CLAUDE.md §3.4's "never call set-brightness more than 4×/second."** Failed pins recursed immediately, firing all three attempts within a few milliseconds. Every retry is now spaced by the same delay as the verify.
- **Adding `fallbackMode` to `PersistedState` would have wiped every existing user's settings on upgrade.** Swift's synthesized `Decodable` throws `keyNotFound` for a missing non-optional key rather than defaulting it — verified empirically against an earlier assumption to the contrary, then fixed with a hand-written `init(from:)` using `decodeIfPresent` for every field. `DimitTests/PersistenceTests.swift` now pins that behaviour so the next added field can't regress it.

Also fixed: stale async verify callbacks from a previous enable landing on a re-enabled session (generation-based invalidation), `sync()` clobbering in-flight pin state on every pipeline pass, pinning a display whose brightness couldn't be read in the first place (nothing to restore on disable), a redundant per-pass rewrite of every overlay window's properties, and a duplicated `NSScreen`-by-`displayID` lookup. Re-ran the full hardware integration probe after the fixes: pin, verify, restore-to-exact-original, overlay geometry and Fallback-mode gamma all still pass on the real display.

## C4 — Settings, hotkeys, login item, onboarding, diagnostics (2026-09-09, same machine)

This cycle is mostly UI, and this session cannot click a popover, a menu or a window. Where a row says "render," it means the SwiftUI hierarchy was hosted off-screen in an `NSHostingView` and rasterized to PNG in all three languages (`DimitTests/LayoutRenderTests`, with `TEST_RUNNER_DIMIT_RENDER_DIR` set) — the same trick used for the popover in C1. Where it says "probe," a real launch of the built app was observed through `CGWindowListCopyWindowInfo` and `defaults`. Everything else needs the maintainer.

| Check | Result | Notes |
|---|---|---|
| Build and tests | pass | 106 tests (72 → 106). |
| Settings window: layout in en / uz / ru | pass (render) | 520×460 in every language; Russian — the longest — resolves everywhere a translation exists (Запускать при входе, Язык, Проверять обновления автоматически, ДЕНЬ/ВЕЧЕР/НОЧЬ, Теплота/Яркость) and falls back to English exactly where the catalog says `needs_review`. The tab bar itself drew garbled in the off-screen render (a `TabView` sizes its tabs against a window it doesn't have there) — **maintainer: confirm the three tab titles look right in the real window.** |
| Settings opens from the gear, the right-click menu and ⌘, | pass (by construction, not clicked) | All three paths call the same `SettingsWindowController.show()`; the gear is no longer `.disabled`. Same click limitation as C1. |
| Language override applies live, no relaunch | pass (render + unit test) | SwiftUI surfaces via `.environment(\.locale)` at each root (render). AppKit surfaces — right-click menu, window titles, toast — via `AppState.localized(_:)`: unit test asserts `main.on` → ВКЛ / YOQISH / ON as the override changes. |
| Preset editing, per-preset reset, reset all, live update of the active preset | pass (7 unit tests + render) | The editor's warmth label initially rendered "4 000K" in Russian and "4,000K" in English — SwiftUI's locale-aware integer interpolation — while the popover showed "4000 K" / "4000K". Caught by looking at the render, not by a test; fixed by making `ValueFormatting` the one place either number becomes text, pinned by `ValueFormattingTests`. |
| Onboarding shows on first launch, centred | pass (probe) | Fresh launch (flag unset): one 460×392 window, centred on the visible frame after a fix — the first probe found it at y=33, because `center()` ran on a window SwiftUI hadn't sized yet. |
| Onboarding shows **only** once | pass (probe), **after a real bug** | Sequence: first launch → window; SIGTERM without finishing → flag must stay unset; relaunch → window again; flag set → no window. The first run **failed step 2**: quitting marked onboarding complete, because AppKit fires `windowWillClose` during termination. Fixed by recording completion in `windowShouldClose` (sent for the user's close gesture only) and on Get Started. Flag reset afterwards so the maintainer still gets the real first run. |
| Onboarding buttons: Next / Get Started / Restore Colours / updates checkbox | **pending** | Need a click. Wiring is direct (`finish()`, `restoreColours`, `$appState.updateChecksEnabled`). |
| Every hotkey works while another app is frontmost | **pending — maintainer only** | Posting synthetic key events needs Accessibility, which this session doesn't have and the app must never request (CLAUDE.md §1.5). What *is* verified: the six handlers are one-line calls into `AppState.cycleToNextPreset` / `adjustWarmth` / `adjustBrightness`, each unit-tested including clamping at both ends. Maintainer: with Safari frontmost, press ⌃⌥⌘Z and watch the menu-bar icon flip; then record a shortcut for "Cycle Presets" in Settings and press it. |
| Login item toggles and survives reboot | **pending — maintainer only** | `SMAppService.mainApp` must be called from inside the running app, and doing it from an unattended session would register a DerivedData path as a login item. Maintainer: from a copy in /Applications, toggle it in Settings → General, confirm it appears in System Settings → General → Login Items, reboot. |
| No new permission prompts | pass (probe) | Five launches during the onboarding probes, only the onboarding window ever appeared. `KeyboardShortcuts` is Carbon `RegisterEventHotKey`, `OSLogStore(scope: .currentProcessIdentifier)` and `SMAppService.mainApp` need no TCC grant — all three checked against their documentation before use. |
| Diagnostics bundle | pass (unit + real hardware) | `buildText` has six pure tests; `current()` is run once against the real `DisplayManager` and the real backend list and must list every enumerated display. The clipboard write itself needs a click. |
| VoiceOver reads every control in three languages | **pending — maintainer only** | Labels are present by construction (sliders and icon buttons carry `accessibilityLabel`; Settings/onboarding use native `Toggle`/`Picker`/`Button` whose visible text is their label). Turn VoiceOver on, open the popover and Settings, switch language, listen. |
### Maintainer-run capture test, 2026-09-09 — the §1.4 promise, verified for the first time

Real Zoom call with screen sharing, plus a QuickTime screen recording, on this machine (macOS 27.0 beta, built-in display), driven by the maintainer with the v0.2 build.

| Check | Result | Notes |
|---|---|---|
| Filter keeps working on the physical screen during a Zoom share | **pass** | Maintainer: "when screen shared it was working ok". |
| Zoom viewers see normal, untinted colours | **pass** | The share was not tinted. |
| QuickTime screen recording is not tinted | **pass** | Maintainer: "in the video no any effects" — no tint in the recorded file. |
| Filter keeps working while a recording is running | **pass** | Initially reported ambiguously ("nothing worked"), then confirmed on re-test: everything worked. `scripts/watch_gamma.swift` exists to make this unambiguous next time — it prints the live gamma table and flags the moment it changes. |

**This is the core product promise** (CLAUDE.md §1.4: "Screenshots, screen recordings and screen-shares must not be tinted") and it now has real-world evidence rather than only the architectural argument that capture reads the pre-LUT framebuffer.

**Scope, stated precisely so this isn't over-claimed:** this exercises the **gamma** path — normal operation at brightness ≥ 30%. It does **not** cover the two paths that use an actual overlay window, which is where the independent review's capture concern actually lives:

- brightness **below 30%**, where the extreme-dim overlay is on screen, and
- **Fallback mode**, which is entirely overlay-driven (and is *expected* to appear in recordings — the UI says so).

Those rely on `sharingType = .none`, which Apple now describes as legacy with no guarantee against ScreenCaptureKit. Zoom and QuickTime honoured it or never hit that path; a ScreenCaptureKit-based recorder might not. Still open, still a C6 beta item — see the review table below.

### Independent review, 2026-09-09 (GPT-5 Astra) — verified findings

A second reviewer with repo access, its own hardware runs and its own probes. Its two patches were read line by line and applied; the P1s it deliberately left unpatched were fixed here. Its report is not in the repo (it lives under the gitignored `build/review/`), so the load-bearing claims are recorded here.

| Finding | Independently reproduced? | Outcome |
|---|---|---|
| **Wake loses the tint.** `lastApplied` claims a tint WindowServer has already wiped, so the diff skips the wake re-apply. | **Yes, by me, on this display.** Tint at 2700K → `CGDisplayRestoreColorSyncSettings()` to stand in for WindowServer → post the real `screensDidWakeNotification` → read the LUT. Green stayed **0.50048876** (neutral) instead of **0.37536657**. Identical to the reviewer's numbers, from an independently written probe. After the fix the same probe restores the tint. | Fixed. This is why the C2 QA row "sleep/wake re-applies" was never closed — it had never actually worked. |
| **Fallback at NIGHT covers the whole screen.** `max(warmthAlpha, brightnessAlpha)` = exactly 1.0 at 0K. | Yes, by arithmetic — and two of our own tests asserted the 1.0 as correct, so they were pinning the bug. | Fixed: red veil capped at 0.70, composited under a black dim veil. 0K keeps 30% of the screen, NIGHT keeps 12%, and dimming at 6500K is now black rather than red. |
| **Brightness write rate.** Only retries were spaced; 3 enable/disable cycles → 6 writes in 0.16 ms. | Yes — and writing the fix surfaced the actual cause: restores fired even where the pin had been deferred or had failed, writing a value the panel already held. | Fixed. One write path; pins wait a per-panel cooldown, restores never do (they run from `applicationWillTerminate`). `PWMRateLimitTests` asserts §3.4 literally against the production interval. |
| **Disconnect loses the original brightness.** Unplug at 40% while pinned to 100%, replug → "original" re-reads as 100%. | Yes, by trace + a new test. | Fixed: remembered values now outlive the connection, and are dropped only when actually restored. |
| **Stale PWM callbacks** (generation reuse after `restoreAndDisable`, no display-membership check). | Accepted on the reviewer's evidence; its three regression tests fail before and pass after. | Fixed by its patch 02. |
| **Capture exclusion isn't guaranteed.** Apple DTS: no public API prevents ScreenCaptureKit capture; `sharingType = .none` is legacy. | Not reproduced — needs a capture matrix across macOS versions. | **Open, and it affects a headline promise** (CLAUDE.md §1.4 "screen-shares must not be tinted"). Not fixable in code. Must be measured in C6 beta before that claim is made in the README. |
| **CoreDisplay can report a false verified pin** on a panel where its getter is constant 1.0 and its setter inert. | Not reproduced — needs a Studio Display / Pro Display XDR / Intel Mac. | **Open.** Matches the constant-1.0 getter already recorded in the C3 rows above. Beta-tester task. |
| **Drift poll pauses during menu tracking** (`scheduledTimer` registers in default mode only). | Not reproduced directly (no menu held open during a poll), but the mechanism is confirmed: the same `.default` vs `.common` distinction was the subject of C5's own `ScheduleCoordinator` review. | **Fixed in C5.** `startPollingIfNeeded()` now builds the `Timer` directly and adds it via `RunLoop.main.add(timer, forMode: .common)`, the identical pattern `ScheduleCoordinator`'s tick timer uses from its own first line. |
| **No sleep-time restore path**; **diagnostics text is English-only**. | Traced, not reproduced. | **Open.** Diagnostics-in-English is deliberate (see the PR); the sleep path is a real gap for C5. |

Its CPU numbers, for the record: idle **0.127%** against a 0.5% budget (passes); state-write → gamma read-back p95 **3.38 ms** against a 50 ms budget, though that stops at the API call, not at photons; **cold popover 180 ms against a 100 ms budget — fails.** Battery was never measured (AC attached throughout), so no battery claim is established either way.

| Stale debug instance | note | The maintainer's Xcode run of the 0.1 build (PID 69866) was still alive at the end of this session, paused in lldb on a SIGTERM. Stop it in Xcode (⌘.) before running 0.2 — two instances fight over the gamma table and the status bar. |

## C5a — Sunset/sunrise and fixed-times scheduling (2026-09-09, same machine)

| Check | Result | Notes |
|---|---|---|
| Build and tests | pass | 153 tests (118 → 153). |
| NOAA sunrise/sunset for Tashkent, 2026-09-08, within ±3 min of a real reference | pass — **three independent confirmations** | (1) Cross-checked against three public sunrise/sunset calculators for that date before writing any Swift (05:56–05:57 / 18:43–18:45). (2) `SolarCalculatorTests` against that reference, plus a second independent reference (London, 2026-12-21 winter solstice) — added specifically because the algorithm went through two wrong versions that each still "worked" well enough to look plausible on a single reference (see below). (3) The real coordinator, on this machine's real `Calendar.current`/`TimeZone.current` (`Asia/Tashkent`), for **today** (2026-09-09, one day past the written reference): computed 05:57 / 18:43 — matches to the minute. |
| Two wrong formulas caught before either shipped | pass, by construction | First version swapped sunrise and sunset outright (caught by a same-day `sunrise < sunset` test). The "fix" put both events 9+ hours off — still internally consistent (sunrise before sunset, correct day-length seasonality) and would have passed a less careful review. Re-derived from first principles (mean solar noon at the observer's longitude, corrected by the equation of time) rather than patched again; verified in a standalone Python reference before touching Swift. |
| Three-phase model (day/evening/night) merges correctly across midnight | pass (2 tests + real probe) | A query just after midnight correctly finds the previous evening's NIGHT phase rather than nothing; a query at today's sunrise correctly returns to DAY. |
| Manual-override pause/resume, against the real Combine pipeline and a real `Timer` (not just injected-clock unit tests) | pass | Real `AppState` + real `ScheduleCoordinator` (no injected clock), Tashkent, `sunsetToSunrise` mode: (a) the coordinator's own write registered no pause; (b) a subsequent real `appState.warmthK = 5555` correctly recorded a pause anchored to the active phase's start; (c) the real repeating `Timer` ran for 3 real seconds with the paused value held (`5555`) the whole time, confirming production scheduling doesn't fight the pause. |
| Schedule tab renders correctly in all 3 modes × all 3 languages | pass (off-screen render) | Manual/Sunset→Sunrise/Fixed-times, en/uz/ru. The mode picker, city picker (showing the correct localized city name), the collapsed manual-coordinates `DisclosureGroup`, `DatePicker`s and the ramp `Stepper` all render without truncation or wrapping. The Uzbek segmented-picker divider visible mid-render is normal `.segmented` chrome between unselected segments, not truncation — confirmed against the Manual-only render, which shows the same divider with nothing untranslated nearby. |
| "Use my location" requests Location permission only when tapped | pass, by construction | `LocationProvider.requestOneTimeLocation` has exactly one call site, the button's action in `ScheduleSettingsTab`. Not clicked live (this session's standing limitation on real clicks) — CLAUDE.md §8's "no Location prompt unless the user taps the button" is satisfied by there being no other call site to accidentally trigger it from, not by an interactive test. |
| Real sleep/wake interaction with an active schedule; DDC (Opus 5 half, separate PR) | **pending** | Same standing limitations as every prior cycle — needs the maintainer's hands, or the DDC half specifically needs Opus 5 and the home monitor. |

### 8-angle review — findings and fixes

The first pass (before review) shipped with `target()` deliberately **not** touching ON/OFF, reasoning that an automatic mode switching the filter on unprompted was the worse surprise. The review's altitude angle found the real consequence and it's the most important fix in this cycle:

| Finding | Confirmed how | Fix |
|---|---|---|
| **The schedule could never turn itself back off.** Once a user turned the filter on under a non-manual schedule, there was no state it could ever reach that looked like "off" again — even the sunrise phase just held `isOn=true` at a permanent 4000K tint forever, with zero UI indication why. A mode literally named "Sunset→Sunrise" that can never stop at sunrise defeats the one thing its name promises. | Traced through `Renderer.render`'s `isOn` gate and `PresetStore`'s literal values — a mode-name reading, not a runtime reproduction. | `target()` now controls `isOn`: the schedule's own `.day` phase means genuinely off (neutral, `isOn=false`) once its ramp completes. Manually toggling ON/OFF is treated exactly like a slider drag — a manual override that pauses the schedule until the next boundary. Six new tests in `ScheduleEngineTests`/`ScheduleCoordinatorTests`. |
| **Switching mode live from Settings silently did nothing.** `@Published` fires from `willSet`, before the new value is stored; the config-change handler read `appState.scheduleConfig` synchronously inside the Combine sink and saw the *previous* value. Only a second, unrelated config change would happen to engage it. `DisplayCoordinator` hit this exact bug already and fixed it with `.receive(on: .main)`; the same fix was missing here. | **Reproduced directly** — a temporary probe test confirmed a single live `scheduleConfig` mutation left `warmthK` untouched until a follow-up change. | Added `.receive(on: DispatchQueue.main)` to the `$scheduleConfig` subscription, matching `DisplayCoordinator`'s literal pattern. New regression test drives the coordinator the same way the real UI does: one live mutation, no direct `evaluateNow()` call. |
| **`activePreset` stayed permanently blank once a schedule started.** `warmthK`/`brightness`'s `didSet` unconditionally clears it on every write (C4); a schedule ticking those fields every 10–60s left the popover's DAY/EVENING/NIGHT picker with nothing highlighted for as long as the schedule ran. | Traced the `didSet` chain; confirmed by test. | `evaluateNow()` re-sets `activePreset` last (same pattern `apply(preset:)` uses) whenever a ramp lands exactly on a preset's values; stays `nil` mid-ramp, matching a manual slider drag. |
| **A bedtime earlier than sunset silently broke the night phase**, permanently, for the rest of the night. `phases`/`target` pick the active phase by raw start time; London at midsummer (sunset ≈21:19) with an ordinary 21:00 bedtime let EVENING's later clock time outrank a NIGHT phase that had already begun 19 minutes earlier. | **Reproduced with a real city** (London, 2026-06-21) before being accepted as a real bug, not a contrived edge case. | Phase start times are now forced chronological at generation time (`ScheduleEngine.chronological(_:)`) — any phase that would sort at or before the one before it is nudged one second later. |
| **`PWMSafeCoordinator`'s drift-poll timer still had the exact `.default`-mode bug** `ScheduleCoordinator`'s own code (and this file's prior C4 section) called out as "still open" — a menu held open, or a window being dragged, silently stalls PWM re-pinning. | Not re-reproduced directly in C5 (no menu held open during a poll), but the mechanism is identical to `ScheduleCoordinator`'s own timer, which is tested. | Fixed alongside, one line: `RunLoop.main.add(timer, forMode: .common)`, the same pattern `ScheduleCoordinator` used from its first line. Closes the docs/QA.md item carried forward from C4. |
| `ScheduleConfig`/`TimeOfDay`/`Coordinate` used fully synthesized `Codable` — the next field added to any of them would wipe every existing user's entire saved state, the exact bug class this codebase has already hit and fixed twice. | Traced against `PersistedState`'s own documented history of this bug. | All three now have hand-written `decodeIfPresent`-per-field decoders, matching `PersistedState`'s. |
| No teardown for `ScheduleCoordinator` on quit — a tick already queued on the run loop could fire between `applicationWillTerminate`'s restore calls and the process actually exiting, re-tinting the display on the way out. | Traced; not reproduced (a genuine race requiring precise timing at quit). | Added `ScheduleCoordinator.stop()`, called first in `applicationWillTerminate`, before the gamma-restore calls. |
| Manual lat/lon accepted any parseable-but-invalid value (e.g. "413" instead of "41.3") with no error shown — silently fed into `SolarCalculator`, producing either nonsense times or a spurious "sun never rises." | Traced; plausible fat-finger scenario. | Range-validated (±90 / ±180) before the Apply button enables or the value is stored. |
| A slow permission dialog double-clicked "Use my location" would silently drop the first click's result — `LocationProvider` overwrites its one stored completion with no in-flight guard. | Traced; low severity (the end state is usually still correct). | Button disables itself while a request is outstanding — prevents the double-call at the one real call site rather than adding queueing `LocationProvider` doesn't otherwise need. |
| Three tests asserted the wrong thing after the above fixes (one inverted comparison, one that needed to account for the newly-correct `.receive(on:)` deferral) | Caught by the test suite itself, immediately after each fix. | Fixed in place; both are now correct regression tests for the fixes, not for the bugs. |

One thing the review flagged and this cycle did **not** change: `ScheduleCoordinator`'s manual-override guard (`isApplyingScheduleTick`) is a synchronous flag, not a per-write source tag on `AppState`. The altitude angle noted this is less robust than tagging every write with who made it — correct, but it would mean routing every existing write path (sliders, hotkeys, presets) through a new setter for a currently-hypothetical risk (the guard's one real constraint — the Combine subscription it protects must stay synchronous — is now called out explicitly in both the code comment and `docs/ARCHITECTURE.md`). Revisit if a future change ever needs to debounce that subscription.

## C5b — DDC/CI for external monitors, experimental (2026-09-09, same machine)

**The headline: no external monitor was connected, so the I2C traffic this cycle exists to send has never reached real hardware.** That is not a footnote — it is the defining fact about this cycle, and the reason the feature ships behind a persisted default-OFF flag *and* an "Experimental" label whose own help text says so.

### Verified here

| Check | Result | Notes |
|---|---|---|
| All four `IOAVService` private symbols resolve | pass | `IOAVServiceCreate`, `CreateWithService`, `ReadI2C`, `WriteI2C`, inside the public IOKit framework on macOS 27.0 beta. Probed before writing any code, same discipline as C3. |
| Which IORegistry class actually carries DDC on macOS 27 | pass — **and it isn't the documented one** | `IOMobileFramebufferShim` matches **zero** services here. `DCPAVServiceProxy` is the live path; its `Location` property reads `Embedded` for the built-in panel. The matching code is built on that probe, not on a reference implementation's assumptions. |
| Message framing and checksums against the **VESA DDC/CI 1.1 spec's own worked examples** | pass | Three published vectors reproduce exactly (§6.2 `6E 51 82 F5 01`→`0x49`, §6.3 reply→`0x1D`, §6.4 null→`0xBE`), plus Get-brightness→`0xAC` and Set-brightness-100→`0xCC`. The earlier version of this test recomputed the implementation's own XOR expression, so it could not have caught a wrong seed — which turned out to be the single highest-risk unknown in the file. |
| Inert when the toggle is off | pass | 0.07 ms, no IORegistry walk, no I2C. |
| Never touches the built-in panel, even with the toggle on | pass | `canControl` false in 0.00 ms; resolution order still picks DisplayServices; PWM-Safe still pins the built-in normally with DDC enabled. |
| Cached resolution stays cheap on the pipeline hot path | pass | 200 `canControl` calls in 0.29 ms total. |

### Not verified — and one of these is a stated "Done when"

| Item | Status |
|---|---|
| **Does any of it actually work on a monitor?** Pin, verify, restore, the whole point. | **Unverified.** Needs the maintainer's home monitor. This is the single thing that would close the cycle. |
| PLAN's C5 "Done when: … **never hangs the UI**" | **Not met, and known.** `readVCP` blocks the main thread for a 50 ms spec-mandated wait per attempt. `set` no longer reads first (the maximum is cached per connection), but a pin still costs one read, and the 5-second drift poll costs one read *forever* while an external monitor is pinned. Bounded deliberately at 2 attempts × 2 checksum seeds rather than MonitorControl's 5 retries, so the worst case is ~200 ms rather than ~500 ms — but on the main actor either way. **Moving DDC transactions off the main actor is a prerequisite for promoting DDC out of Experimental**, which CLAUDE.md §3.4 already schedules for 1.1. |
| Which checksum seed real monitors accept for a *get* request | **Unresolved, and handled by not choosing.** The spec includes the 0x51 source address (giving `0xAC` for brightness); m1ddc and MonitorControl both omit it (`0xFD`) and ship successfully to a lot of hardware. `readVCP` tries the reference seed first, then the spec seed. A request whose checksum a monitor rejects gets no reply at all, so the fallback costs one extra round trip only when the first attempt was already doomed. |
| Multi-monitor DDC | **Deliberately unsupported.** DDC engages only with exactly one external display and one `External` proxy. m1ddc *does* achieve per-display pairing (via `IOObjectConformsTo(…, "IOMobileFramebuffer")`, which still matches 3 nodes here), so this is conservatism rather than a hard limit — but implementing that pairing with no second monitor to test against would mean shipping an untestable guess about *which monitor receives a write*. |
| Real-world DDC quirks | **Known, unhandled, documented.** ddcutil and the Linux kernel driver both auto-detect a "doubled first byte" reply and displays that omit the protocol flag in the length byte. Neither is handled here. Watch for them during hardware testing. |

### Closing the DDC question for this monitor (2026-09-10, morning — maintainer away, monitor left connected)

| Check | Result | Evidence |
|---|---|---|
| **EDID over the same I2C service** (address 0x50, offset 0) | **pass** | `00 ff ff ff ff ff ff 00`, manufacturer **XMI**, product **0x2701**, made week 32 of 2021, name descriptor "Mi Monitor". The bus, `IOAVServiceReadI2C` and Dimit's service resolution are all fully functional — this rules out a driver or wiring problem. |
| Get VCP 0x10 with the spec seed and 200 ms / 500 ms waits | null message both times | The monitor isn't slow; it has nothing to say. |
| Capabilities request (0xF3) with a 300 ms wait | null message | A DDC/CI-enabled panel answers this with a capabilities-string fragment (opcode 0xE3) even when individual VCP codes are unsupported. |

**Conclusion:** the panel's DDC/CI *command* channel is switched off or absent — the classic OSD "DDC/CI: Off" signature (EDID works, every 0x37 command gets a null or error frame). Dimit's `unsupported` verdict is correct for this monitor as configured; there is no code change that would make it answer. **What would change it:** the maintainer opening the monitor's menu, finding DDC/CI, setting it to On, and re-running `scratchpad/ddcprobe/probe` (or simply toggling PWM-Safe with DDC enabled in Settings → Displays). Until someone does that, this monitor stays an `unsupported` data point, not a failure.

### Bugs found by review before any hardware saw them

Two independent review passes plus a spec-research pass caught four things that would each have mattered:

- **The I2C read offset was wrong** — passing `0x51` where MonitorControl passes `0`. Verified against its source directly. This alone would have made every read talk to the wrong place.
- **Turning the Experimental toggle off stranded a pinned monitor at 100% permanently**, through quit, recoverable only from the monitor's own OSD. `restoreAndDisable()` re-resolved the backend through `canControl`, which the toggle had just switched off. PWM-Safe now remembers *which backend pinned each panel* and restores through that — undo must never depend on a gate that can close. Same bug class as C3's "backlight left pinned on quit", re-entering through a new door.
- **`get`/`set` didn't enforce what `canControl` promised.** With one external monitor attached, `set(builtInDisplay, …)` would have resolved the *external* monitor's service and written brightness to the wrong panel. Only call ordering prevented it.
- **A read failure was reported to the user as drift.** `checkForDrift` coerced "couldn't read" to 0, which reads as "drifted to zero" — firing the re-pin toast at a user whose brightness hadn't moved and writing to the panel every 5 seconds. Latent for the Apple backends; DDC's flaky reads are what made it reachable.

Also fixed: reply checksums are now validated (seed `0x50`, per spec §6.3 — a corrupted reply could otherwise report a pin as successful while the backlight sat elsewhere); enabling the toggle mid-session used to appear to do nothing, because displays already written off as `.unsupported` were never re-probed; and `DiagnosticsBundle` no longer reports `supportsDDC: false` for a monitor DDC may be actively driving.

## External-monitor session (2026-09-10, same MacBook Pro + Xiaomi "Mi Monitor" 2560×1440 @ 144 Hz, vendor 0x61a9 model 0x2701)

The first time a second display has been connected to the dev machine. It closes the external-monitor rows pending since C2, and it is the first real-hardware evidence for C5b's DDC/CI code — evidence that went the *other* way from what a green test suite suggests, which is exactly why these rows exist. Every number below was read from the OS (`CGGetDisplayTransferByTable`, `DisplayServicesGetBrightness`, raw `IOAVService` I2C), not from a screenshot.

### Display engine on two displays — closed

| Check | Result | Evidence |
|---|---|---|
| Both displays enumerate with stable UUIDs | pass | Built-in id 1 (vendor 0x610), Mi Monitor id 2 (0x61a9/0x2701); UUIDs match what m1ddc lists independently. |
| **0K tints the external monitor through the real pipeline** (C2 "Done when", pending since 2026-09-09) | **pass** | Launched the actual 0.3 binary with `isOn: true, warmthK: 0` seeded; both tables read `(0.500, 0.000, 0.000)` at midpoint — green and blue exactly zero on the Mi Monitor too. At 2700K both read `(0.500, 0.375, 0.250)`, the exact multipliers. |
| Quit restores both displays | pass | SIGTERM → both back to `(0.500, 0.500, 0.500)`; built-in backlight back to its pre-launch 1.0. |
| **Unplug/replug while ON re-applies** (C2 "Done when") | **pass, with timings** | A watcher sampled the external table every 100 ms while the maintainer replugged: `04.483` display gone → `09.790` back with the stale 2700K table → `10.030` WindowServer resets it to neutral → `10.135` **Dimit re-applies 2700K, 105 ms after the reset** (the 300 ms debounce is the ceiling, not the typical). Dimit survived the disconnect without a crash or a stuck table. |
| Both displays follow one set of controls | pass, by design | Maintainer noticed changing warmth on either screen changes both and asked whether that's right. It is: CLAUDE.md §1.1 and §3.3 — one state, all displays; per-display overrides are a 1.1 item (§10). |
| Backlight pin/restore on the built-in with a second display attached | consistent, not conclusive | Read 1.0 before, during and after — the maintainer runs the panel at 100%, so the pin was a no-op. C3's rows already proved pin and exact restore from 0.4559. |

### DDC/CI against a real monitor — the feature does not work on this one, and Dimit says so correctly

| Check | Result | Evidence |
|---|---|---|
| Service resolution (`DDCLink.singleExternalService`) | pass | Exactly one `DCPAVServiceProxy` with `Location == External` (plus the `Embedded` one); service created in 0.3 ms. The IORegistry matching built blind in C5b is right. |
| Monitor speaks DDC/CI at all | **yes** | Idle reads return the spec §6.4 null message `6e 80 be` repeating, with a correct checksum (seed 0x50). Requests change what comes back. This is a DDC/CI endpoint, not a dead bus. |
| `readVCP(0x10)` through the production code | **nil, every time** | 2 seeds × 2 attempts, 232 ms each, all four rejected by `parseVCPReply`. |
| What the monitor actually sends to Get VCP | a constant "no" frame | `6e 85 c2 00 00 03 00 71` — **identical** for brightness, contrast, VCP version (0xDF), input source, power, a bogus code 0x99, and a request with the length flag stripped. A monitor that implemented Get VCP would answer differently per code. Interpreted as an error/unsupported frame, not data. |
| Which checksum seed this monitor accepts | **the spec's, not the reference implementations'** | Requests seeded 0x6E^0x51 (spec, ddcutil) get the null message = "parsed, nothing to say"; requests seeded 0x6E alone (m1ddc, MonitorControl) get the `c2` error frame. Same for Set: spec seed → null (acknowledged), reference seed → error frame. One monitor, one data point, but it is the opposite of what both references assume — `readVCP` tries both, so nothing changes; recorded in `DDCController.swift`. |
| Set VCP 0x10 = 100 (the exact PWM-Safe command, spec vector checksum `0xCC`) | acknowledged by the bus; **effect not clearly established** — a later 20→100→20→100 write sequence (both seeds) got an "I think working ok" from the maintainer, not a definite dim/brighten observation, and the OSD's DDC/CI setting was never confirmed. Treat writes as unverified until someone watches the panel during that sequence. | `IOAVServiceWriteI2C` returned success and the monitor answered null. Whether the panel actually went to 100% only the OSD can say — **maintainer: check the OSD's brightness value and whether it has a DDC/CI toggle (Xiaomi ships one, often off).** If DDC/CI was off, this whole table is "off" behaviour and needs re-running once. |
| **Reference implementation cross-check: m1ddc 1.2.0 reads garbage** | the strongest result of the session | `m1ddc get luminance` → **110**, `get contrast` → **110**, `max luminance` → **−128**. It parses that same constant frame at fixed byte offsets with no checksum or opcode check. Dimit's `parseVCPReply` validates the reply checksum (seed 0x50), the 0x02 opcode, the result byte and the echoed VCP code — all added by the C5b review before any hardware was seen — and therefore reports `unsupported` instead of pinning PWM-Safe against a fictitious "110". |
| DDC toggle ON with this monitor, in the real app | `unsupported`, cleanly, no hang | Full 0.3 launch with `ddcEnabled: true, pwmSafe: true`: pipeline ran, both displays tinted, nothing logged, no stall visible. Resolution is cached as `.unusable` per connection, so the cost is paid once. |
| Main-thread cost of a non-answering monitor | **232 ms once per connection**, measured | 4 attempts × (50 ms spec wait + ~8 ms I2C). This is the "never hangs the UI" clause PLAN's C5 "Done when" still fails; the fix (DDC off the main actor) stays a prerequisite for leaving Experimental. |

**Net for C5b's "Done when":** "pins the home monitor to 100% or shows `unsupported` cleanly" — closed on the `unsupported` branch, for real this time. "Never hangs the UI" — still not met (232 ms, above). Whether any Mi Monitor can be driven at all depends on the OSD question above.

**Housekeeping:** `m1ddc` was installed via Homebrew for the cross-check (`brew uninstall m1ddc` to remove). The maintainer's saved state was backed up before the seeded launches and restored after; Dimit was quit with SIGTERM and both displays verified neutral afterwards.

### Same monitor over HDMI — identical DDC/CI result (2026-09-12)

The maintainer reconnected the Xiaomi Mi Monitor over **HDMI** (the earlier session used the other cable) and asked whether PWM-Safe works on it. It does not, for the same reason, and the cable is not the reason. Probed with the production `DDCController.swift` / `BrightnessController.swift` compiled into a scratch binary, plus a raw IOAVService probe for the wire bytes.

| Check | Result | Evidence |
|---|---|---|
| Both displays enumerate | pass | Built-in id 1 (vendor 0x610, model 0xa051); Mi Monitor id 3, vendor **0x61a9**, model **0x27b1**. Note the model differs from the 0x2701 recorded over the previous cable on 2026-09-10 — this panel reports a different product code on this input. Recorded, not explained. |
| Brightness backend for the built-in | pass | `DisplayServices` and `CoreDisplay` both `canControl=true`, read 1.000. |
| Brightness backend for the Mi Monitor | **none** | All four backends report `canControl=false`, so `PWMSafeCoordinator` marks it `unsupported` — the correct verdict, and what the maintainer sees in the UI. |
| Is there an I2C channel over HDMI at all? | **yes** | EDID read at 0x50 returns a valid header (`00 ff ff ff ff ff ff 00`), manufacturer **XMI**, product 0x27b1. So the failure is not a dead channel or a cable limitation. |
| Does the monitor answer DDC/CI commands? | **no — same signature as before** | Get VCP 0x10 with the reference seed (0x6E) → `6e 85 c2 00 00 03 51 71`, the same `c2` error frame as 2026-09-10. With the spec seed (0x6E^0x51) → `6e 80 be` repeating: a null message, "parsed, nothing to say". EDID fine, every command refused. |

**Conclusion, unchanged by the cable:** this panel's DDC/CI *command* channel is switched off or absent — see "Closing the DDC question for this monitor" above for the same finding over the other connection. PWM-Safe needs a hardware brightness backend; without DDC there is none for a third-party monitor, and no code change can produce one. **What would still change it:** finding a `DDC/CI` item in the monitor's own OSD and setting it to On, then re-running the probe. Warmth and software dimming are unaffected and continue to work on this monitor (gamma applies to both displays).

### Schedule active across display sleep/wake, two displays (2026-09-10, 01:29 local)

| Check | Result | Evidence |
|---|---|---|
| Sunset→sunrise schedule (Tashkent) turns the filter on by itself at night | **pass** | Seeded `isOn: false`, mode `sunsetToSunrise`; 5 s after launch both displays read `(0.200, 0.000, 0.000)` — NIGHT's 0K at 40% dim exactly — and the persisted state showed `isOn: true, warmthK: 0, brightness: 0.4, activePreset: "night"`. The C5a review's "schedule controls ON/OFF" and "activePreset re-set when a ramp settles" fixes both hold on real hardware. |
| Display sleep → wake with the schedule active | pass (display-sleep path) | `pmset displaysleepnow`, 10 s, `caffeinate -u` to wake. The external display leaves the active list during display sleep and returns already tinted `(0.200, 0, 0)` (no neutral sample at 100 ms resolution — either WindowServer doesn't reset on display-sleep wake, or the re-apply beat the sampler). Built-in identical. |
| Full system sleep → wake with the schedule active | **pass — maintainer-run, 2026-09-10** | Maintainer slept and woke the Mac with the schedule on and both displays attached: "sleep wake working". Closes the row that C2 opened and the C4 review flagged as never actually closed. |
| Quit restores both displays; maintainer's saved state restored afterwards | pass | Both `(0.500, 0.500, 0.500)` after SIGTERM; `state.v1` re-imported from the pre-test backup. |

## C6 — release scripts and the beta artifact (2026-09-10, same machine, ad-hoc signed)

No Developer ID certificate and no notarization credentials exist on this machine yet (`security find-identity -v -p codesigning` → 0 identities), so everything below is the **ad-hoc** path. The Developer ID path in the same scripts is written against Apple's documented `xcodebuild archive` / `-exportArchive` / `notarytool` flow and cannot be exercised until the account holder installs the certificate — docs/RELEASE.md §0.

| Check | Result | Evidence |
|---|---|---|
| `scripts/build.sh` produces a universal Release app | pass | `lipo -archs` → `x86_64 arm64`; final build `0.4 (202609092103)` — build number is now the UTC minute, after the first two v0.4 builds collided on the hour format (`2026091001` twice); `codesign --verify --deep --strict` satisfied. |
| Hardened runtime on, no entitlements | **pass after a real catch** | `codesign -dvv` flags `0x10002(adhoc,runtime)`. The script's entitlement check flagged the first v0.4 build, and a hurried re-check dismissed it as a false positive — wrongly: the Release build carried `com.apple.security.get-task-allow`, the debugger-attach entitlement Xcode injects unless `CODE_SIGN_INJECT_BASE_ENTITLEMENTS=NO`, which notarytool rejects outright. Now passed on every build, the check fails the build instead of warning, and the rebuilt app lists no entitlements. |
| `scripts/build_dmg.sh` produces a mountable image with the app + Applications link | pass, failure path too | 1.3 MB UDZO; mounted read-only, `Dimit.app` and the `Applications` link asserted present, signature verified *inside* the image, detached. **Failure path exercised:** an unsigned copy of the app → `ERROR: signature broken inside the image`, exit 1, and **no volume left mounted** (the trap the review asked for). Built with `hdiutil`, not create-dmg — deviation and reason in the script header. |
| The Release build launches and quits cleanly | pass | `open build/release/Dimit.app` → process alive after 3 s → SIGTERM → gone. |
| `scripts/notarize.sh` | written; only its refusal path can run here | Run against the ad-hoc build: `not Developer-ID signed (ad-hoc build?)`, exit 1, before any upload. The Developer ID path needs the certificate and a `notarytool` keychain profile (docs/RELEASE.md §0). Its first version could never have passed its own gate (`codesign -dv` prints no `Authority=` line) and stapled the app only after sealing it into the DMG — both found by the 8-angle review below, before any release used it. |
| Fresh-browser download opens on another Mac using the published instructions | **pending — tester** | The C6 "Done when" line that only a tester can close; the instruction text is in docs/TESTING_CHECKLIST.md and docs/RELEASE.md §3. |
| At least one row per macOS major the testers own | **pending — testers** | Table below fills as reports arrive. |

**`/code-review high`, 8 angles, 10 findings, all fixed before merge.** The three that would have bitten on the first real release: `notarize.sh`'s Developer-ID gate could never pass (`codesign -dv` never prints `Authority=`); the app was stapled only *after* being sealed into the DMG, so a copy dragged out of the image would fail offline Gatekeeper; and every `xcodebuild … | grep … || true` swallowed a failed build. Also fixed: hourly build numbers colliding (now UTC to the minute), `codesign --verify && echo` exempt from `set -e`, a DMG mount with no cleanup trap, `get-task-allow` enforced only in the script (now a Release-config setting in `project.yml`), three checklist rows that contradicted the app (relaunch re-applies the tint by design; PWM-Safe lives in the popover; ~47 uz/ru strings are known placeholders), the right-click→Open instruction that macOS 15+ no longer honours, and four doc passages still promising create-dmg / a different step order / v0.3.

### Capture matrix (C4 review item; the README may only claim what this table shows)

| Capture method | Gamma path (brightness ≥ 30%) | Extreme-dim overlay (< 30%) | Fallback mode |
|---|---|---|---|
| ⌘⇧4 screenshot | **not tinted** — maintainer + C2 probe, macOS 27 | **not dimmed** — maintainer, 2026-09-11: "below 30% no effect on any screenshots" | pending (expected: tinted; the UI said so) |
| ⌘⇧5 / QuickTime recording | **not tinted** — maintainer, macOS 27 (v0.2) | pending | pending |
| Zoom screen share | **not tinted** — maintainer, macOS 27 (v0.2) | pending | pending |
| Google Meet / Teams | pending | pending | pending |
| ScreenCaptureKit recorder (OBS or similar) | pending | pending | pending |

The two overlay columns rely on `sharingType = .none`, which Apple describes as legacy with no guarantee against ScreenCaptureKit (docs/QA.md § Independent review). Fallback mode was subsequently removed; its column records the unanswered historical checks.

**Below-30% screenshots are now measured, and `sharingType = .none` holds for them (2026-09-11).** The maintainer reports that dimming below the 30% floor has "no effect on any screenshots" — the overlay window does not enter a ⌘⇧4 capture, which is what the C4 review asked for and what the README's capture claim was previously limited to. The README no longer caps its claim at 30%. Still pending in that column: recordings and shares below 30% (QuickTime, Zoom, Meet/Teams) and any ScreenCaptureKit recorder at any brightness — the case Apple's own guidance says is not guaranteed, so OBS-class recorders stay named as untested in the README.

## C7 — Sparkle opt-in updates and cleanup (2026-09-10, same machine)

| Check | Result | Evidence |
|---|---|---|
| Build and tests with Sparkle 2.9.6 linked | pass | 183 tests (180 → 183): `UpdateControllerTests` pin that automatic checks are off on a fresh install even though the fake updater defaults them on, follow the opt-in both ways, and that a manual check is forwarded regardless. |
| **No network request with the opt-in off** (CLAUDE.md §4.3; C7 "Done when") | **pass** | Real Debug build launched with `updateChecksEnabled: false`; `lsof -nP -i -a -p <pid>` sampled every 5 s for 60 s: **0 sockets**, and no Sparkle log line. Repeated with Sparkle's own bookkeeping back-dated (`SUHasLaunchedBefore`, `SULastCheckTime` = nine days ago) so a check would be *due*: still 0 sockets — the opt-in, not the schedule, is what gates it. |
| **The opt-in path actually fires, and only then** | **pass — definitive both ways** | The production appcast was not reachable during this check, so a copy of the build was pointed (Info.plist patched, re-signed ad-hoc) at a local `http.server` serving a minimal appcast, with Sparkle's last-check date back-dated so a check was due. **Opt-in off, 60 s: 0 requests. Opt-in on, 60 s: exactly one `GET /appcast.xml`.** Same binary, same schedule state; the only difference was the checkbox. |
| `SUEnableAutomaticChecks = NO` in Info.plist | pass, by construction | Sparkle's own "check automatically?" dialog never appears; the onboarding checkbox is the only place the question is asked. |
| EdDSA key pair | generated | `generate_keys` (Sparkle 2.9.6) — private half in the login Keychain, public half `SUPublicEDKey` in Info.plist. `generate_keys -x` exports it for a second Mac; docs/RELEASE.md §0. |
| `scripts/make_appcast.sh` | written; refuses to run here | Requires a Developer-ID-signed app (an ad-hoc build in the appcast would be refused by Gatekeeper on the user's Mac); exited before writing feed output. This is the original C7 script result; the GitHub Pages output path needs its own release verification. |
| "Check for Updates…" menu item | pass (by construction, not clicked) | Right-click menu, `menu.check_updates` in en/uz/ru, enabled only while `SPUUpdater.canCheckForUpdates`. Same standing click limitation as every menu item since C1. |
| Historical C7 product-copy claims | pass, by review of that copy | Capture claim limited to ≥ 30% brightness (this file § C6 capture matrix); DDC described as experimental and unconfirmed; PWM described as a mechanism, no health claim (CLAUDE.md §1.7); tested-on list is exactly the hardware in this file. |
| Notarized v1.0 | **pending — maintainer** | No Developer ID on this machine (§ C6). |
| Manual "Check for Updates…" before the feed exists | known, documented | With the production feed unreachable during C7, a manual check showed Sparkle's own "update error" dialog — in Sparkle's localizations, which include `ru` but not `uz`, so Uzbek users see English. docs/RELEASE.md makes a reachable appcast a tagging gate; nothing to fix in the app. |
| App strings still English in uz/ru (47 keys: Settings tabs, hotkeys, schedule, onboarding, Restore Colours, DDC help) | translated, **review pending** | Written during C7 and left in `needs_review` so the catalog editor flags them (CLAUDE.md §5.1's mechanism). A fluent reviewer must review these app strings; this row does not mark that review complete. |

**`/code-review high`, 8 angles, 10 findings, all fixed before the original C7 merge.** App and release-tool findings preserved here: the “Check for Updates…” enable state was dead code (NSMenu auto-enables items and re-derives the state on pop-up; fixed with `autoenablesItems = false`); `make_appcast.sh` would have committed and deployed every old ZIP and delta forever (archives were moved out of tracked source, deltas disabled and `old_updates/` removed); and uz/ru Settings strings were still English (translations added and flagged for fluent review). Also: `SPUStandardUpdaterController` is now retained rather than dropped after `init`; tool lookup prefers the DerivedData used by `build.sh`; tests assert that opting in never starts a check by itself; product copy no longer described an unnotarized 0.4 build as notarized; and the Mi Monitor finding was described as “unconfirmed”, not “not supported”. These are historical review results, not verification of the current GitHub Releases/Pages flow.


## Maintainer-reported UI bug: the OFF button's label was unreadable (2026-09-10)

The maintainer ran the C7 build, looked at the popover and said: *"when it is off i can't see the letters."* The screenshot showed a solid black ON/OFF button with "OFF" barely visible on it. Nothing in 183 tests had caught it, because every render test in `LayoutRenderTests` measured **geometry** and none had ever looked at a **colour**.

**Cause.** `.buttonStyle(.borderedProminent)` derives its label colour from the tint's computed luminance, and the button passed it `.tint(.secondary)` for the OFF state. `.secondary` is not a fill colour — it resolved to a near-black fill, and the automatic contrast then chose a dark label to sit on it. This is also a deviation from ARCHITECTURE.md §10, which says OFF is **outlined**, not filled.

**Fix.** A `ZapButtonStyle` with explicit colours: the specified warm gradient (#FF6A00 → #FF2D2D) with a white label when ON, a 1.5pt outline with `.primary` text when OFF. Nothing is left for a style to guess.

**Measured**, by rasterizing the real `ZapButton` and computing WCAG contrast between the extremes in a box around the centred glyphs (`LayoutRenderTests.onOffButtonContrast`):

| State | Appearance | Before | After |
|---|---|---|---|
| OFF | Light | **3.48:1** — the reported bug | **12.49:1** |
| OFF | Dark | 13.11:1 | 12.93:1 |
| ON | Light | 2.32:1 | **3.44:1** |
| ON | Dark | 2.23:1 | **3.44:1** |

Two things worth keeping from this:

- **The bug existed in one appearance only.** Light mode failed; dark mode was fine either way. A test that checked one appearance would have passed the broken build, so the test checks both.
- **The first version of the test was wrong and passed on the broken code.** It took min/max across the whole rendered image, where the lightest pixel was the backdrop beyond the button's edge and the darkest was the button's own fill — a large ratio that says nothing about the label. Caught by deliberately reverting the fix and watching the test pass anyway; fixed by cropping to the label's own area. Both tests were then re-verified to fail on the original code (3.48:1 and 2.32:1) and pass on the new one.

The ON state's 3.44:1 clears WCAG's 3:1 bar for large text (17pt bold) but not the 4.5:1 normal-text bar. That ceiling belongs to the specified brand colours, so the test's floor is the large-text bar and raising it is a palette decision for the maintainer, not a silent edit.

**Two things this fix could not verify here, both needing the maintainer's hands:**

| Item | Status |
|---|---|
| **Is the whole OFF button clickable?** It no longer has an opaque fill, and a SwiftUI control's hit region depends on how a `.clear`-filled shape is treated. | **Handled, not measured.** Three attempts to observe the real hit region failed: `NSHostingView.hitTest` returns nil for every point when the view isn't in a window, and returns the host view itself for every point when it is — giving the *same* answer for the opaque ON state, so it cannot discriminate. Closed instead by declaring `.contentShape(shape)` in the style, which defines the hit area explicitly. Maintainer: click the OFF button near its left edge, not the centre, and confirm it toggles. |
| **Does the button still show a keyboard focus ring?** It moved from a system `.borderedProminent` style to a custom `ButtonStyle`, and custom styles do not necessarily inherit the system focus effect. CLAUDE.md §8 requires "full keyboard operation". | **Open.** Not verifiable off-screen. Maintainer: System Settings → Keyboard → turn on "Keyboard navigation", open the popover, press Tab until the ON/OFF button is focused, and confirm a visible ring appears. If it doesn't, the fix is a `@FocusState`-driven ring in `ZapButtonStyle` — real work, so it is recorded here rather than guessed at now. |

## Maintainer-reported UI bug: the menu-bar icon grew when PWM-Safe pinned (2026-09-10)

Reported alongside the OFF-button one, from the same build: *"when it is off i see circle which is good, and when it is on i see circle white, but in bottom something appears, why we need it?"*

The thing appearing at the bottom is the **PWM-pinned badge** (CLAUDE.md §3.9: "small dot when PWM pinned" — it means Dimit is actively holding the backlight at 100%). It is meant to be there. It looked wrong for three separate reasons, all confirmed by rendering `MenuBarIcon.image(...)` at 14× and looking at it:

| Defect | Detail |
|---|---|
| **The icon changed size when pinned** | The badge was composited onto a hard-coded 18×18 canvas, but `circle`/`circle.fill` come back at **15×15** — so pinning scaled the glyph up 20% and the menu-bar icon visibly grew next to its neighbours. |
| **The badge was over twice its spec** | 6pt on an 18pt canvas (33%); ARCHITECTURE.md §10 says a 3pt dot on a 16pt icon (~19%). |
| **It merged into the circle** | Drawn straight over `circle.fill` with no separation, so the two fused into one lopsided blob rather than reading as a badge. |

**Fixed:** the canvas is now the base symbol's own size (no resize), the dot is the §10 ratio (`width * 3 / 16`, so it stays proportional if the symbol size changes), and a 1pt knockout is punched before the dot is filled so it separates cleanly from the circle.

**Pinned by two tests** (183 → 187 with the button's two): that the pinned and unpinned icons are the same size and both stay template images, and that the pinned one is actually different from the unpinned one — without the second, a version that ignored `pwmPinned` entirely would pass the first. The size test was verified to fail against the old code (15×15 vs 18×18) before being trusted.

**Open at the time, resolved 2026-09-11:** the auto-brightness banner's text names **macOS 26** specifically, but it was shown on macOS ≥ 26 — so every macOS 27 user read a warning about a version they are not on. The banner no longer appears by itself (see "The macOS 26 banner became a disclosure" below), so nobody reads that text unless they went looking for it; the wording itself is unchanged and still names 26.

## Every ad-hoc build since C7 was dead on arrival (found 2026-09-10, by the maintainer double-clicking it)

`scripts/build.sh` produced an app that passed every check the script made — valid signature, universal, no entitlements, hardened runtime on — and **died before `main()`** when the maintainer opened the copy installed in `/Applications`. Three crash reports, all the same:

```
Library not loaded: @rpath/Sparkle.framework/Versions/B/Sparkle
Reason: … code signature … not valid for use in process:
        mapping process and mapped file (non-platform) have different Team IDs
```

| Fact | Evidence |
|---|---|
| The cause is the **hardened runtime on an ad-hoc build** | Release build: `flags=0x10002(adhoc,runtime)`, no entitlements. Library validation then only allows libraries signed by the app's own Team ID; an ad-hoc signature has none, so the separately-signed `Sparkle.framework` is refused. |
| Why the Debug build never showed it | Debug: `flags=0x2(adhoc)` — hardened runtime **off**, plus `get-task-allow`, which relaxes library validation. It ran fine under Xcode for the whole of C7. |
| Why no earlier release showed it | No build before C7 embedded a framework. `v0.4` predates Sparkle and is unaffected; every build after it was broken. |
| Fix | `build.sh` passes `ENABLE_HARDENED_RUNTIME=NO` on the ad-hoc path only (an ad-hoc build can't be notarized and Gatekeeper rejects it regardless, so the runtime protected nothing there). The Developer ID path keeps it on per CLAUDE.md §7, where Xcode re-signs the framework with the same Team ID. `assert_release_signature` now takes the signing mode and demands the opposite runtime state in each. |
| The check that was missing | `build.sh` now **runs the artifact**: alive after 3 s, clean exit on SIGTERM, or the build fails. Verified both ways — the old `/Applications` copy dies under it within 3 s; the fixed build passes (`202609100730`), launches from `/Applications` under `launchd` with `Sparkle.framework` mapped. |

**Read this as a lesson, not just a fix:** the release script had five static assertions and shipped a binary that could not start. No amount of inspecting an artifact substitutes for starting it. The Developer ID path has the same launch check and has never been exercised at all; its first real run is the first thing to watch when the certificate arrives.

The **Launch at login** failure that started this investigation is still open and now testable: it was only ever tried from a Debug build running under Xcode's debugger. Four hypotheses about it were tested and disproven on the way here (not the DerivedData location — a probe registered from `/tmp`; not a broken signature; not the four duplicate `app.dimit.mac` copies on disk; not the embedded test plugin). The app now logs the failing call's domain, code, bundle path and service status, so the next attempt is a measurement rather than a guess.

## Maintainer walkthrough of Settings (2026-09-10) — four reports, one real bug

The maintainer used the app and asked four questions. Three had the same shape: the feature worked, and the interface said something false or nothing at all. Recorded because "it doesn't work" and "it doesn't say what it's doing" arrive from users identically.

| Reported | What was actually true | Change |
|---|---|---|
| *"it asked my location but didn't show it after"* | **Real bug.** CoreLocation returned coordinates near Tashkent (precise device location redacted) and they were stored correctly, but `currentLocationDescription` had only two branches — city, or "Using manual coordinates" — so a device fix displayed as *manual coordinates* and named nowhere. The City row simultaneously read "No location set", contradicting the line under it. | Shows the nearest city by name, resolved **offline** against the bundled list (`CityList.nearest`, 75 km cap, haversine). Reverse geocoding would name it exactly but is a network call, and CLAUDE.md §4.3 allows the app one, for Sparkle, on opt-in. Verified by rendering the tab with that location result: **"Using your location · Tashkent"**. The picker's empty row now reads "Choose a city" so the two lines agree. |
| *"i don't think fallback mode is working"* | **Not broken.** `isOn` was `false`. Fallback mode changes *how* the screen is tinted, not *whether* — with the filter off it correctly does nothing. Verified with the filter on: overlay at window level **1001**, alpha **0.700**, full-screen, gamma left neutral at `(0.500, 0.500, 0.500)`. | The toggle now says so, but only when it applies (`fallbackMode && !isOn`). Kept: it is the only recourse when gamma is silently ignored (CLAUDE.md §3.3), which is the failure it exists for. |
| *"why we need manual coordinates?"* | Fair. It existed because the city list had 14 entries; almost nobody types a latitude. | **Removed** — UI, both text fields, `applyManualCoordinates`, the validation ranges and six strings. The city list went 14 → **33** (all Uzbek regional centres, plus Ankara, Dubai, Astana, Ashgabat, Baku, St Petersburg, Kyiv, Seoul, Tokyo, Delhi, Berlin, Paris, Los Angeles), and "Use my location" covers the rest. |
| *"what is transition? it is not understandable"* | Fair. Labelled `Transition · 20 min`, explained nowhere. | Relabelled **Fade over** with a caption; range `1...120` → `0...120` so the caption's "set it to 0 to switch instantly" is reachable (`ScheduleEngine` already treats a zero ramp that way). |

Five tests cover `CityList.nearest`, including the Tashkent location case, the Fergana-valley case where three cities sit within ~80 km of each other, a mid-Pacific point that must name nothing rather than guess, and an antimeridian point that must not wrap onto London or Tokyo. 187 → 192.

### Launch at login — resolved, and what it cost to find out (2026-09-10)

**Maintainer-confirmed working** from `/Applications/Dimit.app`, on the build with the hardened-runtime fix. No crash reports since.

The failure was only ever reproduced against a Debug build running from DerivedData under Xcode's debugger, and `SMAppService` reports EINVAL with no detail, so the precise reason that instance was refused is **still unconfirmed**. What is confirmed: the shipping path works, and four plausible explanations do **not** account for it —

| Hypothesis | Disproved by |
|---|---|
| The app must live in `/Applications` | A minimal probe app registered a login item successfully from `/tmp` |
| The bundle's signature was broken | `codesign --verify --deep --strict` passed on the exact bundle that failed |
| Four copies of `app.dimit.mac` on disk confused LaunchServices | Registering with a deliberate duplicate present still succeeded |
| The embedded `DimitTests.xctest` plugin | The probe registered fine with the same plugin copied into it |

Recorded because the lesson generalises: **four confident hypotheses, all wrong, none cheap.** What actually resolved it was the crash report, and what will resolve the next one is that `LaunchAtLogin.setEnabled` now logs the error domain, code, bundle path and service status before rethrowing — so a user hitting this produces a diagnosable line in "Copy diagnostics" instead of "Invalid argument".

## Apple's macOS 26 colour-table bug — what we know, and what we never reproduced

**Apple's bug is real and documented** (developer.apple.com/forums/thread/795074 and /819331, fetched 2026-09-10): on some Macs running macOS 26, `CGSetDisplayTransferByTable` is silently ignored while read-back returns the values it stored — DTS reproduced that on 26.3.1, so **no software check in Dimit can detect it**, exactly as CLAUDE.md §3.3 predicted. f.lux users report the same on 26.5.1 and swap display profiles nightly as a workaround. Thread 819331 adds that on XDR built-ins, toggling auto-brightness can leave the colour table "in an inconsistent state … looks permanently bad until the user changes presets" — which is why the in-app advice is worded as a thing that helps on many machines, not a fix. Both threads describe the bug as fixed-then-regressed across 26.x builds. macOS 27 (the dev machine) does not have it.

**We have never reproduced it ourselves.** One tester on 26.6.2 reported colour changes failing on 2026-09-10; on 2026-09-11 the same tester on the same Mac and the same macOS build reported everything working, and that earlier report was withdrawn from the tester table at the maintainer's request. Nothing in the gamma path changed between the two, so this is not a fix anyone can claim — it is simply a bug we cannot demonstrate on hardware we can reach. The README therefore describes FB18559786 / FB19136488 / FB22273730 as affecting *some* Macs, on Apple's evidence rather than ours.

**What it cost while we believed we had a reproduction:** Fallback mode (the overlay tint) was promoted from a Settings toggle to a one-tap banner button, and then removed entirely as too confusing — see "Fallback mode removed" below. The removal still stands.

### Tester reports (one row per Mac)

| Date | Tester | Mac | macOS | Display(s) | Result | Notes |
|---|---|---|---|---|---|---|
| 2026-09-10 | maintainer, second Mac | **MacBook Air (M2)** — model reported by the maintainer on 2026-09-11 ("if i am not mistaken"), not read off About This Mac | **15.6** (Sequoia, stable) | built-in | **Works** — maintainer: "working good"; warmth and dimming apply | First stable-macOS machine where the colour-table path works, closing the RELEASE.md §2 gate "at least one Mac on a stable macOS release". Quit/restore not yet reported from this machine. |
| 2026-09-11 | a beta tester | **MacBook Pro (M4)**, built-in XDR / ProMotion | **26.6.2** | built-in | **Works** — maintainer relaying the tester: "all worked … everything is working fine" | Warmth, dimming, PWM-Safe, install and UI all working. An earlier report from this Mac (2026-09-10) had colour changes failing; it was withdrawn at the maintainer's request after this one, and the section above records what that leaves us able to claim about Apple's bug. |

### Fallback mode was silently sticky (2026-09-10)

The maintainer deleted the app, installed the new build, and found Fallback mode still on — reasonably asking whether a first launch defaults to it, and offering to have the feature removed if not fixable.

**It does not default to it, and that was verified rather than asserted:** `PersistedState.defaults.fallbackMode` is `false`, and wiping `app.dimit.mac` and launching the real app persisted no `state.v1` at all (so it reads the defaults). What he saw is that **preferences outlive the `.app`** — deleting a bundle never removes its `UserDefaults` — so his own earlier experiment was still in effect. Pinned by `test_freshInstall_startsWithFallbackModeOff`.

The underlying complaint was still right, and became more right in the previous commit. Fallback mode is sticky, and nothing outside Settings → Advanced ever indicated it was on. That was tolerable while enabling it required going to look for it; the macOS-26 banner's new one-tap button made accidental, unexplained activation easy. **The popover now shows a row whenever the mode is active, with a "Turn off" button in it** — so it cannot be silently on. Rendered in en/ru; the popover stays at its fixed 320 pt.

Removing the feature instead was declined *at the time*, on the belief that a tester's Mac could not tint at all without it. That belief rested on the 26.6.2 report later withdrawn (see the section above), and the maintainer removed the feature the next day regardless.

**Deliberately not claimed in the new string:** that screenshots will show the tint. `OverlayDimmer` sets `sharingType = .none` on the overlay (line 100), which is supposed to exclude it from capture, while `fallback.help` tells users "Screenshots will look tinted in this mode." Those contradict, neither has ever been tested, and the beta tester has been asked to settle it. The new row says only what is certain.

**Also confirmed while checking (a side finding, not a bug):** on a true first launch Sparkle writes `SUEnableAutomaticChecks = 0` and the process holds no network sockets — the opt-in rule in CLAUDE.md §1.2/§4.3 holds on a clean install.

## Fallback mode removed (2026-09-10, maintainer decision)

After the 26.6.2 report, Fallback mode went from a Settings toggle to a one-tap banner button to a visible popover row in the space of a few hours — and the maintainer, using the app, found the whole thing confusing and asked for it to go. The engineering tradeoff was recorded: f.lux users affected by the same Tahoe bug swap colour profiles manually, and the overlay code remains shared with the dim floor. The maintainer reaffirmed the removal. Removed: `AppState.fallbackMode`, `RenderState.fallbackMode`, `PersistedState.fallbackMode`, `OverlayTint` (the overlay is now always black), `Config.fallbackMaxWarmthVeil`, the Advanced toggle, the right-click menu item, the popover row, the banner button, seven strings, and ten tests that covered only the removed branch.

**Consequences, stated so nobody rediscovers them as bugs:**

- On a Mac where Apple ignores the colour table (the macOS 26 bug above — Apple's evidence; we have no such machine), Dimit **cannot change colours**. The in-app help names the bug and the auto-brightness step that helps on many machines; the README limitations say the same and explain that dimming and PWM-Safe still work.
- Saved state from any C3–C7 build still carries a `"fallbackMode"` key. `PersistedState`'s per-field `decodeIfPresent` decoder ignores unknown keys, so those users keep every other setting on upgrade — pinned by `test_decodingJSONFromBeforeC4Fields_preservesEveryOtherField`, whose fixture deliberately keeps the dead key.
- The "do screenshots show the overlay?" question (`sharingType = .none` vs the old help text) no longer needs an answer for tinting; for dimming below 30% it was **answered on 2026-09-11 — screenshots are unaffected** (capture matrix above). Recordings and shares below 30%, and ScreenCaptureKit recorders at any brightness, are still open.

## The macOS 26 banner became a disclosure (2026-09-11, maintainer decision)

The yellow banner from C3 opened itself the first time the filter was turned ON, on every Mac running macOS 26 or later, and said an Apple bug might stop colours from changing. It was written while we believed a tester's Mac reproduced that bug. With that report withdrawn and no machine we can reach reproducing it, the banner was warning people who have no problem — and CLAUDE.md §3.3 had always conceded the condition is undetectable from inside the process, so it could never be aimed better than "everyone on 26+".

**What replaced it.** A collapsed `DisclosureGroup` at the foot of the popover reading *"Colours not changing?"*, shown on macOS ≥ 26 only. Opening it reveals the same `banner.gamma_blocked` text and the same Displays-settings button. The user is the detector the app doesn't have: they can see whether the screen turned warm.

| Check | Result | Evidence |
|---|---|---|
| Offered on macOS ≥ 26, never below | pass | `AppStateTests.test_gammaBugHelp_isOfferedOnMacOS26AndLater` / `_isNotOfferedBeforeMacOS26`, with the OS version injected (`AppState.init(persistence:osMajorVersion:)`) instead of read from the runner, so both branches are actually exercised on one machine — the old test could only assert whichever branch this Mac happened to be on. |
| Nothing makes help appear by itself | pass | `test_gammaBugHelp_doesNotChangeWhenTheFilterIsToggled`. `showsGammaBugHelp` is a `let` set once in `init`, and `isOn`'s `didSet` hook is gone entirely, so a regression here fails to compile rather than shipping. |
| Costs about one line when closed, in all three languages | pass | `LayoutRenderTests.test_popover_gammaBugHelpIsOneCollapsedLine_andAbsentBeforeMacOS26`: popover stays 320 pt wide, and the row adds between 12 and 60 pt of height in en/uz/ru (Russian is the long one). The 12 pt floor is deliberate — an earlier `> 0` would have passed on rounding noise. |
| Whole suite | pass | 184 tests, 0 failures (183 before: three banner tests removed, four added). |

**Not verified by clicking:** the disclosure has not been opened on a running app — the same standing limitation as every other popover control in this environment (this file, C3/C4 rows). Its two children are a `Text` and the Displays-settings `Button` that the banner already shipped.

**Removed:** `AppState.showAutoBrightnessBanner`, `dismissAutoBrightnessBanner()`, the `isOn` `didSet` hook that triggered it, `Persistence.hasShownAutoBrightnessBanner`, and the `banner.dismiss` string. The `autoBrightnessBannerShown.v1` default is left in place on existing installs: it would only record that someone once closed a banner that no longer exists.

## Performance

| Date | Version | Machine | Idle CPU (5 min avg) | Popover open (ms) | Slider latency |
|---|---|---|---|---|---|
