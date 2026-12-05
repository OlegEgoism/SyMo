# SyMo для разработчиков ([EN](DEVELOPMENT.md))

← [README](../README_RU.md)

## Архив без прав администратора

SyMo ставится в `~/.local/opt/SyMo`, только для вас.

1. Со страницы [Releases](https://github.com/OlegEgoism/SyMo/releases/latest) скачайте
   `SyMo-<версия>-linux-x86_64.tar.gz` (или `-aarch64`) и файл `.sha256` к нему.
2. Проверьте, распакуйте и установите (`--no-autostart` — без автозапуска):

   ```bash
   sha256sum -c SyMo-*.tar.gz.sha256
   tar xzf SyMo-*.tar.gz
   ./SyMo-*/install.sh
   ```

3. Удаление: `~/.local/opt/SyMo/uninstall-symo.sh` (`--purge` удалит и настройки).

Не ставьте архив и пакет одновременно. Для снимков экрана из Telegram нужен
`sudo apt install gnome-screenshot` (пакет `.deb` ставит его сам).

Проверить, что файл собран CI проекта из исходников на GitHub:
`gh attestation verify SyMo-*.tar.gz -R OlegEgoism/SyMo`.

## Сборка пакета из исходников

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

Сборка занимает несколько минут. Пакет работает на той версии Ubuntu, где собран, и на более новых.

Флаг `--system-site-packages` обязателен: без него pip падает с `Dependency "cairo" not found`.
Если `.venv` уже создан без флага (например, PyCharm), удалите его (`rm -rf .venv`) и создайте заново.

## Запуск из исходников (`app.py`)

Без сборки; изменения в коде видны после перезапуска.

```bash
sudo apt install python3-venv python3-dev python3-gi python3-gi-cairo gir1.2-gtk-3.0 \
  gir1.2-ayatanaappindicator3-0.1 build-essential
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -c constraints.txt --upgrade pip
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Сначала закройте установленный SyMo («Выход» в меню): одновременно работает только один экземпляр,
иначе `app.py` завершится с сообщением `SyMo уже запущен`. Остановить — `Ctrl+C`.
Настройки (`~/.symo_*.json`) общие с установленным пакетом.

**PyCharm:** *Settings* → *Python Interpreter* → *Add Interpreter* → *Existing* → `.venv/bin/python`.
Если PyCharm создаёт `.venv` сам, включите *Inherit global site-packages*.

## Устройство проекта

| Путь | Что внутри |
|---|---|
| `app.py`, `app_core/` | приложение: трей, меню, метрики, графики, настройки |
| `notifications/` | Telegram и Discord |
| `gnome_extension/` | расширение SyMo Launcher (GNOME 42–44 и 45+) |
| `build.sh` | сборка `.deb`, архива и расширения в `dist/` |
| `build-deb.sh`, `install.sh`, `uninstall-symo.sh` | упаковка и установка без root |

Версия приложения — `APP_VERSION` в `app_core/constants.py`, версия расширения —
`version-name` в `gnome_extension/*/metadata.json`. Переводы — в `app_core/language.py`:
тест проверяет, что во всех языках одинаковые ключи и плейсхолдеры `{}`.
Журнал приложения — `~/.symo_app.log`.

## Тесты и проверки

Их же запускает CI на каждый push:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests
.venv/bin/python -m pyflakes app.py app_core notifications tests
.venv/bin/shellcheck -S warning *.sh
```

## Выпуск релиза

1. Поднимите `APP_VERSION` в `app_core/constants.py` и закоммитьте.
2. Запушьте тег с той же версией: `git tag v<версия> && git push origin v<версия>`.

CI соберёт пакеты для amd64 и arm64 на Ubuntu 22.04 и прикрепит файлы из `dist/` к релизу.

**apt-репозиторий** CI публикует на GitHub Pages, если в секретах есть ключ подписи:

1. Создайте ключ без пароля (им подписывает CI):
   `gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key "SyMo APT <olegpustovalov220@gmail.com>" ed25519 sign never`
2. Положите вывод `gpg --armor --export-secret-keys "SyMo APT"` в секрет `APT_GPG_PRIVATE_KEY`
   (*Settings* → *Secrets and variables* → *Actions*) и больше нигде его не храните.
3. После первого релиза включите Pages: *Settings* → *Pages* → *Deploy from a branch* → `gh-pages`, `/ (root)`.

Без секрета этот шаг пропускается. Локально репозиторий собирает `./build-apt-repo.sh dist site`.
