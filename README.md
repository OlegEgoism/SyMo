# SyMo ([RU](README_RU.md))

<img src="logo.png" width="96" alt="SyMo logo" />

A lightweight system monitor for the Ubuntu tray: CPU, memory, disk and network usage, graphs,
a shutdown timer and notifications to Telegram and Discord.

<img src="img.png" width="960" alt="SyMo: tray menu, graphs and settings" />

## Install

Ubuntu 22.04 or newer (x86_64 or arm64). Open a terminal (`Ctrl+Alt+T`) and run:

```bash
sudo curl -fsSLo /usr/share/keyrings/symo.gpg https://olegegoism.github.io/SyMo/symo.gpg
echo "deb [signed-by=/usr/share/keyrings/symo.gpg] https://olegegoism.github.io/SyMo ./" | sudo tee /etc/apt/sources.list.d/symo.list
sudo apt update && sudo apt install symo
```

Start SyMo from the application menu. From then on it starts by itself when you log in,
and updates arrive with `sudo apt upgrade`.

- No `curl`? Run `sudo apt install curl` first.
- Without the repository: download `symo_<version>_amd64.deb` (or `_arm64.deb`) from
  [Releases](https://github.com/OlegEgoism/SyMo/releases/latest) and run `sudo apt install ./symo_*.deb`.
- No tray icon (GNOME without Ubuntu's additions): `sudo apt install gnome-shell-extension-appindicator`,
  then log out and back in.

## How to use

**Menu.** Click the SyMo icon in the tray (top right corner of the screen). The menu shows the current
readings, *Overview*, *Power Off*, *Reboot*, *Lock*, *Scheduler*, *Ping network*,
*System information*, the language, the settings and *About* (with *Check for updates*).

**Graphs.** Click a reading in the menu to open its graph. The mouse wheel zooms, dragging pans,
hovering shows the values.

<img src="docs/screenshots/graph-cpu-en.png" width="720" alt="CPU usage and temperature graph" />

**Overview.** The *Overview* item shows all graphs in one window. The buttons at the top pick the
time range (5 min, 1 h, 8 h); clicking a graph opens it in its own window.

<img src="docs/screenshots/overview-en.png" width="720" alt="Overview window with all graphs" />

**Shutdown timer.** *Scheduler* → minutes and action → *Apply*.
A minute before the deadline a window appears where you can cancel it.

**Settings.** The *Settings* menu item:

- *Display* — what to show in the tray, start on login and update checks;
- *Menu* — which items to show and in what order (▲▼ buttons);
- *Intervals* — how often the readings update;
- *Notifications* — Telegram, Discord and alerts on overheating and full memory or disk;
- *Graphs* — history length and colors;
- *Advanced* — disk and ping host, the log, reset, export and import of settings.

<img src="docs/screenshots/settings-menu-en.png" width="600" alt="Settings, Menu tab" />

**Telegram bot** sends the system status, graphs and screenshots and can power off the computer.

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. *Settings* → *Notifications*: paste the token and click *Connect*.
3. Open your bot in Telegram and press *Start* — SyMo fills in the chat ID itself.
4. Click *Apply*. Send `/help` to the bot to see all commands.

Power off and screenshots work only when allowed with the checkboxes on the same tab.
To get alerts only, untick *Send the status every…*.

<img src="docs/screenshots/settings-notifications-en.png" width="600" alt="Settings, Notifications tab" />

**Discord.** In the channel settings: *Integrations* → *Webhooks* → *New Webhook*. Copy its URL
into *Settings* → *Notifications* → *Webhook URL*.

## Uninstall

```bash
sudo apt remove symo
sudo rm /etc/apt/sources.list.d/symo.list /usr/share/keyrings/symo.gpg
```

Settings stay in `~/.symo_settings.json`, `~/.symo_telegram.json` and `~/.symo_discord.json` —
delete them if you don't need them. Tokens are kept in the system keyring ("Passwords and Keys").

## More

- [SyMo Launcher](https://extensions.gnome.org/extension/9526/symo-launcher/) — a GNOME extension
  with a button that starts SyMo from the panel.
- Archive without admin rights, building, running from source and releasing —
  [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
- Videos: [short](https://youtube.com/shorts/X1tlQ4XuLSM?feature=share), [overview](https://youtu.be/zvdoo9JA88k).
- License GPL-2.0-or-later, see [LICENSE](LICENSE). Author — [OlegEgoism](https://github.com/OlegEgoism):
  [Telegram](https://t.me/OlegEgoism), olegpustovalov220@gmail.com.
