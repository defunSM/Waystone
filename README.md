# Waystone

Path of Exile 2 price-checking overlay, built Wayland-first for Arch Linux. **This fork targets niri** (upstream targets Hyprland).

## niri setup

Add this line to the end of `~/.config/niri/config.kdl`:

```kdl
include optional=true "/run/user/1000/waystone-binds.kdl"
```

poed writes that file live: `Alt+Z`/`Alt+X`/`Alt+S`/`Alt+W` binds exist only while the PoE2 window is open, and `Esc` only while the panel is visible. Each bind runs `echo <action> 1<>$XDG_RUNTIME_DIR/waystone-trigger.fifo`, and poed reads the actions from that FIFO. The window guard uses `niri msg`, the copy keystroke is sent with `ydotool` (enable it with `systemctl --user enable --now ydotool`; you must be in the `input` group; `wtype` keys arrive garbled through xwayland-satellite), and screenshots come from `grim`. Controller: **Share** price-checks the item selected with the stick. Keep the **mouse pointer off the game window**: while it rests over the game, PoE2 copies the item under the pointer instead, and an empty spot copies nothing ("nothing copied"). Share also has to be unbound in Steam Input for PoE2, or the game reacts to it and the copy fails. While the panel is open, waystone takes exclusive control of the controller (`EVIOCGRAB`), so Steam and the game don't see these: **D-pad** or **left stick** up/down selects a row (the item icon, mods, Search, Trade site, then each listing, which shows its item card), left/right switches between the mods and the listings, **LB**/**RB** lower/raise the minimum, **LT**/**RT** switch between the Home, Price check and Stash tabs, **A** toggles a mod (on the icon: opens the item on poe2wiki; on a listing: opens the trade search), **X** runs Search, **Y** opens the trade site, **B** closes. These are read from `/dev/input/by-id/*-event-joystick`, so you need to be in the `input` group, and the game still sees both presses. niri has no cursor-position IPC, so dragging a panel follows the pointer at roughly half speed.

Exists because existing tools (Exiled Exchange 2, Sidekick) are broken on Wayland — Electron refuses the portal GlobalShortcuts API, so this project goes around Electron entirely.

## Install (Arch)

From the [AUR](https://aur.archlinux.org/packages/waystone):

```sh
yay -S waystone
```

Then run `waystone`. Requires Hyprland (hotkeys are bound dynamically via `hyprctl` while the PoE2 window exists).

## Features

- **Price check** (`Alt+Z`): hover an item in-game, press the hotkey, get a layer-shell panel with trade listings or currency exchange rates. Press again to re-check the hovered item, `Esc` to close.
- **Unique scan** (`Alt+X`): scans the screen for unique items and shows click-through price badges, highlighting anything worth more than a configurable exalted threshold.
- **Stash tracker** (`Alt+S`): with your stash open on the **Currency** tab, reads every stack from the screen (PoE2 has no stash API a login can read), prices it from poe2scout and saves a snapshot to `~/.local/state/waystone/stash.json`. The panel shows your net worth in divine, its change over the week split into *farmed* (more currency) and *market* (price changes), the biggest movers, and a holdings table. Counts are read from the digits on each slot, so it's tuned for a 1440p game window; unrecognised slots are counted and shown, never guessed.
- **Home** (`Alt+W`, or the Home tab in the title bar): stash net worth from your last scan, your last 50 price checks (with today's poe2scout price for currency and uniques; **Open** re-prices one from its saved item text, no game needed) and notes you can pin. Lookups and notes are saved in `~/.local/state/waystone/` (`lookups.json`, `notes.json`). The Price check and Stash tabs show the last result and the last scan again.
- Currency and material prices come from [poe2scout](https://poe2scout.com), with the official trade2 bulk exchange as fallback. The currency card shows two rates with their 7-day change, a 7-day chart, and exchange rates against exalted, divine, chaos and mirror (chart and change need poe2scout data). Gear listings use trade2 search/fetch, rate-limited.

## Screenshots

Seller names in these shots are placeholders.

**Item price check**: hover an item and press `Alt+Z` (or controller Share). The parsed mods on the left have tier tags and a switch each; the lowest listing and live listings are on the right. Change mods, then press Search (it turns yellow while changes are pending).

![Item price check](screenshots/Item_lookup.png)

**Controller navigation**: the D-pad or left stick moves through the mods, Search, Trade site and the listings; left/right switches panes. A selected listing shows its item card, and A opens it on the trade site.

![Controller navigation](screenshots/Controller_nav.png)

**Settings**: the gear button swaps the listings for text size, the auto-search switch and the full keybind list.

![Settings](screenshots/Settings.png)

**Currency lookup**: current rates with their 7-day change, a 7-day chart and cross-rates against the common currencies, from poe2scout.

![Currency lookup](screenshots/Currency_lookup.png)

**Unique scan**: `Alt+X` scans the screen (here a Ritual window) and prices every unique it recognizes.

![Unique scan](screenshots/auto_Scan.png)

## Architecture

Two processes connected by a Unix socket (JSON-lines protocol):

- **poed** (Python) — everything Wayland/desktop: GTK4 + gtk4-layer-shell overlay, global hotkeys via xdg-desktop-portal GlobalShortcuts, clipboard (`wl-paste`), Ctrl+C injection into the game window (`xdotool`, PoE2 runs under Proton/XWayland), brain process lifecycle.
- **brain** (Node/TypeScript) — everything PoE: item-text parser, trade-query builder, trade2 + bulk API clients, rate limiter, cache. Parser and game data vendored from [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2) (MIT) under `brain/vendor/ee2/`.

**Flow:** - Hotkey → portal activation → focused-window guard → inject Ctrl+C → read clipboard → send to brain → parsed item priced via trade APIs → result rendered in the overlay panel.

## AI disclosure

This project was built with the help of AI. Side projects like this wouldn't be possible for me without it.

If that's a concern for you, the source is right here — read through it, issues and PRs are welcome.

## Development setup

Arch packages:

```
python-gobject python-opencv python-numpy gtk4 gtk4-layer-shell niri wl-clipboard ydotool grim nodejs
```

Python ≥ 3.12.

```sh
cd brain && npm install
```

Run the daemon:

```sh
cd poed && python -m poed
```

On first run a commented config is written to `~/.config/waystone/config.toml` with all defaults — edit it to set your account name, or an optional `poesessid` session cookie, then restart. The league can also be changed from the pill next to the panel title; the pick is saved to the config.

## Testing

- Brain: `cd brain && npm test` (vitest, golden clipboard samples → expected parse + query JSON).
- poed/protocol: `cd poed && pytest` (round-trips against a live brain child process).

## License

[AGPL-3.0-or-later](LICENSE), except `brain/vendor/ee2/` — brain parser and game data vendored from Exiled Exchange 2 under MIT (see `brain/vendor/ee2/PROVENANCE.md`).
