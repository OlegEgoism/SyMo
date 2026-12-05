# SyMo ([EN](README.md))

<img src="logo.png" width="96" alt="Логотип SyMo" />

Лёгкий системный монитор для трея Ubuntu: загрузка процессора, памяти, диска и сети, графики,
выключение по таймеру и уведомления в Telegram и Discord.

<img src="img.png" width="960" alt="SyMo: меню в трее, графики и настройки" />

## Установка

Нужна Ubuntu 22.04 или новее (x86_64 или arm64). Откройте терминал (`Ctrl+Alt+T`) и выполните:

```bash
sudo curl -fsSLo /usr/share/keyrings/symo.gpg https://olegegoism.github.io/SyMo/symo.gpg
echo "deb [signed-by=/usr/share/keyrings/symo.gpg] https://olegegoism.github.io/SyMo ./" | sudo tee /etc/apt/sources.list.d/symo.list
sudo apt update && sudo apt install symo
```

Запустите SyMo из меню приложений. Дальше он запускается сам при входе в систему,
а обновления приходят вместе с `sudo apt upgrade`.

- Нет `curl` — сначала выполните `sudo apt install curl`.
- Без репозитория: скачайте `symo_<версия>_amd64.deb` (или `_arm64.deb`) со страницы
  [Releases](https://github.com/OlegEgoism/SyMo/releases/latest) и выполните `sudo apt install ./symo_*.deb`.
- Нет значка в трее (GNOME без доработок Ubuntu): `sudo apt install gnome-shell-extension-appindicator`,
  затем выйдите из системы и войдите снова.

## Как пользоваться

**Меню.** Нажмите на значок SyMo в трее (правый верхний угол экрана). В меню — текущие показатели,
«Выключение», «Перезагрузка», «Блокировка», «Планировщик», «Проверить сеть», «Информация о системе»,
язык и настройки.

**Графики.** Нажмите на показатель в меню — откроется его график. Колесо мыши меняет масштаб,
перетаскивание сдвигает график, при наведении видны значения.

<img src="docs/screenshots/graph-cpu-ru.png" width="720" alt="График загрузки процессора и температуры" />

**Выключение по таймеру.** «Планировщик» → минуты и действие → «Применить».
За минуту до срока появится окно, где действие можно отменить.

**Настройки.** Пункт «Настройки» в меню:

- «Отображение» — что показывать в трее и в меню, порядок пунктов, автозапуск;
- «Интервалы» — как часто обновлять показатели;
- «Уведомления» — Telegram, Discord и оповещения о перегреве и заполнении памяти и диска;
- «Логирование» и «Графики» — журнал, цвета и длина истории графиков.

<img src="docs/screenshots/settings-ru.png" width="600" alt="Настройки, вкладка «Отображение»" />

**Telegram-бот** присылает состояние системы, графики и снимки экрана и может выключить компьютер.

1. Создайте бота у [@BotFather](https://t.me/BotFather) и скопируйте его токен.
2. Узнайте свой ID, например у [@userinfobot](https://t.me/userinfobot).
3. «Настройки» → «Уведомления»: вставьте токен и ID, отметьте «Уведомления в Telegram»,
   нажмите «Проверить», затем «Применить».
4. Напишите боту `/help` — он покажет все команды. Выключение и снимки экрана работают,
   только если разрешить их флажками на той же вкладке.

<img src="docs/screenshots/settings-notifications-ru.png" width="600" alt="Настройки, вкладка «Уведомления»" />

**Discord.** В настройках канала: «Интеграции» → «Вебхуки» → «Новый вебхук». Скопируйте его адрес
в «Настройки» → «Уведомления» → Webhook URL.

## Удаление

```bash
sudo apt remove symo
sudo rm /etc/apt/sources.list.d/symo.list /usr/share/keyrings/symo.gpg
```

Настройки остаются в `~/.symo_settings.json`, `~/.symo_telegram.json` и `~/.symo_discord.json` —
удалите их, если они не нужны. Токены хранятся в связке ключей системы («Пароли и ключи»).

## Ещё

- [SyMo Launcher](https://extensions.gnome.org/extension/9526/symo-launcher/) — расширение GNOME
  с кнопкой запуска SyMo на панели.
- Архив без прав администратора, сборка, запуск из исходников и выпуск релиза —
  [docs/DEVELOPMENT_RU.md](docs/DEVELOPMENT_RU.md).
- Видео: [короткое](https://youtube.com/shorts/X1tlQ4XuLSM?feature=share), [обзор](https://youtu.be/zvdoo9JA88k).
- Лицензия GPL-2.0-or-later, см. [LICENSE](LICENSE). Автор — [OlegEgoism](https://github.com/OlegEgoism):
  [Telegram](https://t.me/OlegEgoism), olegpustovalov220@gmail.com.
