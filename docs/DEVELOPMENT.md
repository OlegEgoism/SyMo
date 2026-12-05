# SyMo for developers ([RU](DEVELOPMENT_RU.md))

← [README](../README.md)

## Archive without admin rights

SyMo goes to `~/.local/opt/SyMo`, for your user only.

1. From [Releases](https://github.com/OlegEgoism/SyMo/releases/latest) download
   `SyMo-<version>-linux-x86_64.tar.gz` (or `-aarch64`) and its `.sha256` file.
2. Verify, unpack and install (`--no-autostart` skips start on login):

   ```bash
   sha256sum -c SyMo-*.tar.gz.sha256
   tar xzf SyMo-*.tar.gz
   ./SyMo-*/install.sh
   ```

3. To uninstall: `~/.local/opt/SyMo/uninstall-symo.sh` (`--purge` also removes settings).

Don't install the archive and the package at the same time. Screenshots from Telegram need
`sudo apt install gnome-screenshot` (the `.deb` package installs it for you).

To confirm the file was built by the project's CI from the sources on GitHub:
`gh attestation verify SyMo-*.tar.gz -R OlegEgoism/SyMo`.

## Build the package from source

```bash
git clone https://github.com/OlegEgoism/SyMo.git && cd SyMo
sudo apt install git python3-venv python3-dev python3-gi python3-gi-cairo gir1.2-gtk-3.0 \
  gir1.2-ayatanaappindicator3-0.1 build-essential patchelf
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -c constraints.txt --upgrade pip
.venv/bin/pip install -r requirements-build.txt
./build.sh
sudo apt install ./dist/symo_*.deb
```

The build takes a few minutes. The package runs on the Ubuntu version it was built on and newer ones.

`--system-site-packages` is required: without it pip fails with `Dependency "cairo" not found`.
If `.venv` already exists without the flag (for example, created by PyCharm), delete it (`rm -rf .venv`) and create it again.

## Run from source (`app.py`)

No build needed; code changes take effect on the next restart.

```bash
sudo apt install python3-venv python3-dev python3-gi python3-gi-cairo gir1.2-gtk-3.0 \
  gir1.2-ayatanaappindicator3-0.1 build-essential
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -c constraints.txt --upgrade pip
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Quit the installed SyMo first (*Exit* in the menu): only one instance runs at a time, otherwise
`app.py` exits and prints `SyMo уже запущен` ("SyMo is already running"). Stop it with `Ctrl+C`.
The settings files (`~/.symo_*.json`) are shared with the installed package.

**PyCharm:** *Settings* → *Python Interpreter* → *Add Interpreter* → *Existing* → `.venv/bin/python`.
If PyCharm creates `.venv` itself, tick *Inherit global site-packages*.

## Project layout

| Path | Contents |
|---|---|
| `app.py`, `app_core/` | the app: tray, menu, metrics, graphs, settings |
| `notifications/` | Telegram and Discord |
| `gnome_extension/` | SyMo Launcher extension (GNOME 42–44 and 45+) |
| `build.sh` | builds the `.deb`, archive and extension into `dist/` |
| `build-deb.sh`, `install.sh`, `uninstall-symo.sh` | packaging and per-user install |

The app version is `APP_VERSION` in `app_core/constants.py`; the extension version is
`version-name` in `gnome_extension/*/metadata.json`. Translations live in `app_core/language.py`;
a test checks that every language has the same keys and `{}` placeholders.
The app log goes to `~/.symo_app.log`.

## Tests and checks

CI runs the same on every push:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests
.venv/bin/python -m pyflakes app.py app_core notifications tests
.venv/bin/shellcheck -S warning *.sh
```

## Releasing

1. Bump `APP_VERSION` in `app_core/constants.py` and commit.
2. Push a tag with the same version: `git tag v<version> && git push origin v<version>`.

CI builds amd64 and arm64 packages on Ubuntu 22.04 and attaches the files from `dist/` to the release.

**apt repository.** CI publishes it to GitHub Pages once a signing key is set up:

1. Create a key without a passphrase (CI signs with it):
   `gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key "SyMo APT <olegpustovalov220@gmail.com>" ed25519 sign never`
2. Put the output of `gpg --armor --export-secret-keys "SyMo APT"` into the repository secret
   `APT_GPG_PRIVATE_KEY` (*Settings* → *Secrets and variables* → *Actions*) and keep it nowhere else.
3. After the first release, enable Pages: *Settings* → *Pages* → *Deploy from a branch* → `gh-pages`, `/ (root)`.

Without the secret this step is skipped. Locally, `./build-apt-repo.sh dist site` builds the repository.
