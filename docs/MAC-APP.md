# The Mac app

A small app for the running program: a window with the page, a menu bar item and notices. It is built on your own Mac, so nothing is downloaded and no Apple account is needed. It needs macOS 12 or later and Apple's command line tools (`xcode-select --install`). Without it, `openteam open` shows the same page in your browser.

```sh
openteam app install    # builds OpenTeam.app in ~/Applications, after `openteam install`
openteam app remove
```

`openteam install` builds it again after an update, `openteam uninstall` removes it, and `openteam doctor` says whether it is there and current. If it is open while it is built again, quit it and open it.

## What it does

- The window is always signed in. The app asks `openteam open` for a one-time link when it starts and whenever the page says "Not signed in".
- The red button hides the window; a click on the Dock shows it again. Quit ends the app, not the work: the program goes on.
- The menu bar item says how many things wait for you (also as a number on the Dock icon), the same number as in the list on the page, and how many conversations are at work. "Open at login" starts the app without its window.
- Links to other places open in your browser. Downloads go to your Downloads folder and never replace a file.
- Keys: Command N new conversation, Command comma settings, Command R reload, Command plus, minus and 0 for the size.
- When OpenTeam is not running, the window says so and has "Start OpenTeam", which runs `openteam start`.

## What you allow once

- **Notices.** macOS asks at the first start. If the question went away, switch them on in System Settings, Notifications, OpenTeam. Where macOS refuses notices to the app altogether, they are shown through the system's script runner instead, and a click on one does not open the conversation.
- **Microphone**, at your first dictation.
- **Downloads folder**, at your first download, if macOS asks.

The app is signed only for this Mac (ad hoc), so macOS may ask again after it was built again.

## Known limits

- Suggestions under a field (model names, AWS profiles) may not show; type the name.
- A click on a notice works while the app runs.

## The parts

`system/app.py` builds, checks and removes the app. `system/macapp/` holds its Swift: `App.swift` (start, menus), `Window.swift` (window, sign-in), `Browser.swift` (what a web view lacks), `Status.swift` (menu bar, Dock, notices), `Program.swift` (what it asks of the program). The command it runs is written into its `Info.plist`.

With tools older than those of macOS 14 the built program is marked as built with 14. Without this, WebKit switches off the popovers that the page uses.
