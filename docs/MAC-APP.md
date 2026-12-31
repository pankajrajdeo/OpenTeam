# The Mac app

A window with the page, a menu bar item and notices. It is built on your own Mac, so nothing is downloaded and no Apple account is needed. It needs macOS 12 or later and Apple's command line tools (`xcode-select --install`). Without it, `openteam open` shows the same page in your browser.

```sh
openteam app install    # builds OpenTeam.app in ~/Applications
openteam app remove
```

`openteam install` rebuilds it after an update (if it is open, quit and reopen it), `openteam uninstall` removes it, and `openteam doctor` says whether it is current.

## What it does

- The window is always signed in.
- The red button hides the window; click the Dock icon to show it again. Quit ends the app, not the work.
- The menu bar item and the Dock icon show how many things wait for you. "Open at login" starts the app without its window.
- Other links open in your browser. Downloads go to your Downloads folder and never replace a file.
- Keys: Command N new conversation, Command comma settings, Command R reload, Command plus, minus and 0 for the size.
- When OpenTeam is not running, the window says so and offers "Start OpenTeam".

## What macOS asks

It may ask to allow notices, the microphone (first dictation) and the Downloads folder (first download). If you missed the notices question, switch them on in System Settings > Notifications > OpenTeam. If macOS refuses notices to the app, they still appear, but clicking one does not open the conversation. The app is signed only for this Mac, so macOS may ask again after a rebuild.

## Known limits

- Suggestions under a field (model names, AWS profiles) may not show; type the name.
- Clicking a notice works only while the app runs.
