# Keyboard and offline guidance

UI-01, NFR-05, LIB-02, BACK-01, WISH-01 and ALERT-01. The review used authored games, no active providers and disposable profiles.

| Journey | Baseline at 2685e95 | Result |
| --- | --- | --- |
| After a Library search, reach the next page with 100 visible games | 103 Tabs from the matching count to Next | Four Tabs and Enter using “Skip to page controls”. The same shortcut is available on multi-page Backlog, Wishlist and Alerts lists. |
| Change the status of the last game in a long Backlog page | The only control was above the list | Select with Space, Tab to “Choose status for selected games”, then Enter to focus the status control. The editor keeps the selection. |
| Leave the mobile account menu | Escape and Tab out left the menu over the next focused link | Escape returns focus to the menu button. Moving focus or pressing outside the menu closes it. Without scripts an open menu occupies its own space. |
| Understand an empty Alerts view | A silent feed could suggest active polling. Mark all read remained actionable. | The empty view explains disabled checks and delivery. It points to the current profile’s pricing status and either Wishlist setup or existing configured rules. Mark all read is disabled at zero unread. |

## Evidence and limits

- Used a guarded loopback app, disposable Brave 159.0.8154.113 Chromium context, 1,012 synthetic games and reduced motion. At 1440×900, 1280×800 and 390×844 the keyboard counts above reproduced. Library, Backlog, Wishlist and Alerts had no page-wide horizontal overflow, active animations or smooth scrolling. No external page requests or script errors occurred. The separate [browser checks](../../tools/check_browser.py) exercised normal and script-disabled mobile navigation, keyboard jumps and reduced motion. The sample focus-on-panel contrast was 11.09 to 1.
- [Focused regressions](../../tests/test_sustained_ui.py) check shortcut destinations, empty and single-page behavior and profile-specific alert guidance. Existing form validation, profile authorization and script-independent submissions remain in effect.
- A second engine, Firefox 162.0.2, rendered a script-free local Alerts template at 390×844 in a disposable offline profile. The first screenshot showed a red error banner for ordinary no-script navigation. A second showed the revised informational treatment. Both runs wrote viewable screenshots but timed out before the browser command exited. Treat this as visual evidence only. No Firefox interaction, WebKit, physical-device or accessibility certification claim.
