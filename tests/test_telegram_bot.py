import json
import time
import types

import pytest

from app_core.localization import tr
from app_core.power_control import Action
from notifications import telegram as tg


def test_helpers():
    assert tg.is_valid_chat_id("123") and tg.is_valid_chat_id("-1001234567890") and tg.is_valid_chat_id("@my_channel")
    assert not tg.is_valid_chat_id("@ab") and not tg.is_valid_chat_id("１２３") and not tg.is_valid_chat_id("")
    assert tg.parse_user_ids("1, 2;3  4,1") == [1, 2, 3, 4] and tg.parse_user_ids("") == []
    assert tg.parse_user_ids("1, @x") is None and tg.parse_user_ids("123²") is None
    assert tg._parse_delay_minutes([]) == 1 and tg._parse_delay_minutes(["10"]) == 10
    assert tg._parse_delay_minutes(["0"]) is None and tg._parse_delay_minutes(["1441"]) is None


class FakePower:
    def __init__(self):
        self.calls = []
        self.scheduled = None

    def schedule(self, act, minutes, notify_remote=None):
        self.calls.append(("schedule", act, minutes))
        self.scheduled = act

    def cancel_schedule(self):
        act, self.scheduled = self.scheduled, None
        self.calls.append(("cancel", act))
        return act

    def run_action(self, act, notify_remote=None):
        self.calls.append(("run", act))


@pytest.fixture
def bot(monkeypatch):
    notifier = tg.TelegramNotifier(autoload=False)
    notifier.configure("T", "100", True, 60)
    notifier.sent = []
    notifier.slow = []
    notifier.send_message_async = notifier.sent.append
    notifier.set_power_control(FakePower())
    idle = []
    monkeypatch.setattr(tg.GLib, "idle_add", lambda fn, *a: idle.append((fn, a)) or 1)
    notifier.buttons = []
    notifier.answered = []

    def reply(text, html_markup=False, buttons=None):
        notifier.sent.append(text)
        notifier.buttons.append(buttons)

    notifier.run_state = tg._BotRun(time.time() - 1000, reply, lambda job: notifier.slow.append(job) or True,
                                    answer_callback=notifier.answered.append)
    notifier.run_state.bot_username = "symo_bot"

    def send(text, chat_type="private", from_id=100, age=0, extra=None):
        notifier.sent.clear()
        notifier.slow.clear()
        notifier.run_state.last_denial.clear()
        message = {"date": time.time() - age, "text": text, "chat": {"id": 100, "type": chat_type},
                   "from": {"id": from_id}}
        message.update(extra or {})
        notifier._process_update({"update_id": 1, "message": message}, notifier.run_state)
        while idle:
            fn, args = idle.pop(0)
            fn(*args)
        return notifier.sent

    def press(data, chat_type="private", from_id=100):
        notifier.sent.clear()
        notifier.slow.clear()
        query = {"id": "q1", "data": data, "from": {"id": from_id},
                 "message": {"chat": {"id": 100, "type": chat_type}, "date": time.time() - 3600}}
        notifier._process_callback(query, notifier.run_state)
        while idle:
            fn, args = idle.pop(0)
            fn(*args)
        return notifier.sent

    notifier.send = send
    notifier.press = press
    return notifier


def test_power_needs_opt_in_and_goes_through_the_timer(bot):
    assert bot.send("/poweroff") == [tr("bot_command_disabled")]
    bot.allow_remote_power = True
    assert "/cancel" in bot.send("/poweroff")[0]
    assert bot.power_control_ref.calls[-1] == ("schedule", Action.POWER_OFF, 1)
    bot.send("/reboot@SyMo_Bot 15")
    assert bot.power_control_ref.calls[-1] == ("schedule", Action.REBOOT, 15)
    bot.send("/cancel")
    assert bot.power_control_ref.calls[-1] == ("cancel", Action.REBOOT)
    assert bot.send("/cancel")[-1] == tr("bot_nothing_to_cancel")


def test_group_members_need_to_be_allowed(bot):
    bot.allow_remote_power = True
    calls = bot.power_control_ref.calls
    assert "555" in bot.send("/poweroff", chat_type="supergroup", from_id=555)[0] and calls == []
    bot.send("/cpu_graph", chat_type="group", from_id=555)
    assert len(bot.slow) == 1                                   # чтение доступно всем
    bot.allowed_user_ids = [555]
    bot.send("/lock", chat_type="group", from_id=555)
    assert calls[-1] == ("run", Action.LOCK)


def test_untrusted_and_stale_messages(bot):
    bot.allow_remote_power = True
    bot.allowed_user_ids = [555]
    assert bot.send("/lock", chat_type="group", from_id=555, extra={"sender_chat": {"id": -1}}) == []
    assert bot.send("/poweroff", chat_type="supergroup", from_id=1087968824) == []
    assert bot.send("/poweroff", age=600) == [tr("bot_command_stale")]
    assert bot.power_control_ref.calls == []
    assert bot.send("hello") == [] and bot.send("/status@other_bot") == []
    assert bot.send("/whatever", chat_type="group", from_id=555) == []
    assert bot.send("/whatever")                                 # в личном чате — подсказка


def test_config_round_trip(tmp_path, monkeypatch):
    path = tmp_path / "tg.json"
    monkeypatch.setattr(tg, "TELEGRAM_CONFIG_FILE", path)
    notifier = tg.TelegramNotifier(autoload=False)
    assert notifier.save_config("T", "-100", True, 60, allowed_user_ids=[5, 6], allow_remote_power=True)
    data = json.loads(path.read_text())
    assert data["allowed_user_ids"] == [5, 6] and data["allow_remote_power"] and not data["allow_remote_screenshot"]
    assert path.stat().st_mode & 0o777 == 0o600
    path.write_text(json.dumps({"TELEGRAM_BOT_TOKEN": "T", "TELEGRAM_CHAT_ID": "1", "enabled": True}))
    old = tg.TelegramNotifier()
    assert old.allowed_user_ids == [] and not old.allow_remote_power


def test_response_errors_and_retry_after():
    r = types.SimpleNamespace
    assert tg.TelegramNotifier._extract_retry_after(r(json=lambda: {"parameters": {"retry_after": 7}})) == 7
    assert tg.TelegramNotifier._extract_retry_after(r(json=lambda: {"parameters": {"retry_after": 999}})) == 30
    ok = r(status_code=200, json=lambda: {"ok": True})
    bad = r(status_code=400, json=lambda: {"ok": False, "description": "Bad Request: chat not found"})
    assert tg.TelegramNotifier._response_error(ok) is None
    assert tg.TelegramNotifier._response_error(bad) == "HTTP 400: Bad Request: chat not found"
    text, mode = tg.TelegramNotifier._prepare_text("a < b & c", False)
    assert mode is None and text == "a < b & c"


def test_buttons_run_commands_with_the_same_rules(bot):
    bot.allow_remote_power = True
    bot.send("/poweroff")
    assert bot.buttons[-1] == [[(f"❌ {tr('cancel_action_button')}", "cancel")]]
    bot.press("cancel")                                         # сообщение старое, но нажатие свежее
    assert bot.power_control_ref.calls[-1] == ("cancel", Action.POWER_OFF) and bot.answered == ["q1"]
    calls = list(bot.power_control_ref.calls)
    bot.press("poweroff", chat_type="group", from_id=555)       # чужой участник группы
    assert bot.power_control_ref.calls == calls
    bot.press("cpu_graph", chat_type="group", from_id=555)
    assert len(bot.slow) == 1
    assert bot.press("bad data!") == [] and bot.slow == []


def test_command_menu_follows_permissions(bot):
    names = [c["command"] for c in bot.bot_commands()]
    assert "poweroff" not in names and "screenshot" not in names and "battery_graph" in names
    bot.allow_remote_power = bot.allow_remote_screenshot = True
    names = [c["command"] for c in bot.bot_commands()]
    assert {"poweroff", "reboot", "cancel", "screenshot", "status", "help"} <= set(names)
    assert all(len(c["description"]) <= 256 for c in bot.bot_commands())
    assert "/gpu_graph" in bot._help_text() and "/keyboard_graph" in bot._help_text()


def test_input_graphs_hidden_without_counters(bot):
    # На Wayland счётчиков нет: их графики всегда пусты, предлагать их незачем.
    bot.set_app_context(types.SimpleNamespace(input_counters=types.SimpleNamespace(available=False)))
    names = [c["command"] for c in bot.bot_commands()]
    assert "keyboard_graph" not in names and "mouse_graph" not in names and "cpu_graph" in names
    assert "/mouse_graph" not in bot._help_text() and "/cpu_graph" in bot._help_text()


def test_start_shows_help_and_missing_graph_points_to_it(bot):
    # /start Telegram отправляет сам, когда бота открывают впервые.
    assert bot.send("/start")[0].startswith(tr("bot_help_message"))
    bot.app_ref = types.SimpleNamespace(metrics_history=types.SimpleNamespace(samples=lambda _key: []))
    sent = []
    bot.send_message = lambda text, **_kw: sent.append(text)
    bot._send_metric_graph("gpu")
    assert sent == [f"❌ {tr('graph_unavailable')}. {tr('unknown_command_help')}"]


def test_polling_waits_until_old_updates_are_skipped(monkeypatch):
    import requests

    notifier = tg.TelegramNotifier(autoload=False)
    notifier.configure("T", "100", True, 60)
    skips = [None, None, 7]
    monkeypatch.setattr(notifier, "_skip_pending_updates", lambda: skips.pop(0))
    monkeypatch.setattr(notifier, "publish_commands", lambda: True)
    monkeypatch.setattr(notifier, "_fetch_bot_username", lambda: "symo_bot")

    class Stop(tg.threading.Event):
        def wait(self, timeout=None):
            return self.is_set()

    stop = Stop()
    offsets = []

    def get(url, params=None, timeout=None):
        offsets.append(params['offset'])
        stop.set()
        return types.SimpleNamespace(status_code=200, json=lambda: {"ok": True, "result": []})

    monkeypatch.setattr(requests, "get", get)
    notifier._bot_worker(stop)
    # Без сети пропуск старых обновлений повторяется; опрос начинается только после него.
    assert skips == [] and offsets == [8]


def test_connect_finds_the_private_chat_and_ignores_groups(monkeypatch):
    import requests

    notifier = tg.TelegramNotifier(autoload=False)
    notifier.configure("T", "", False, 60)
    me = types.SimpleNamespace(status_code=200, json=lambda: {"ok": True, "result": {"username": "My_Bot"}})
    batches = [
        {"ok": True, "result": [{"update_id": 3}]},                                    # пропуск старых
        {"ok": True, "result": [{"update_id": 4, "message": {"chat": {"id": -100, "type": "group"}}}]},
        {"ok": True, "result": [{"update_id": 5, "message": {"chat": {"id": 42, "type": "private"}}}]},
    ]
    offsets = []

    def get(url, params=None, timeout=None):
        if url.endswith("/getMe"):
            return me
        offsets.append(params["offset"])
        batch = batches.pop(0)
        return types.SimpleNamespace(status_code=200, json=lambda: batch)

    monkeypatch.setattr(requests, "get", get)
    assert notifier.fetch_bot_name() == "My_Bot"
    assert notifier.wait_for_private_chat(tg.threading.Event(), timeout=5) == "42"
    # Сообщения до нажатия «Подключить» не учитываются: опрос начинается после последнего из них.
    assert offsets == [-1, 4, 5]

    monkeypatch.setattr(requests, "get", lambda url, params=None, timeout=None: types.SimpleNamespace(
        status_code=401, json=lambda: {"ok": False, "description": "Unauthorized"}))
    assert notifier.fetch_bot_name() is None and notifier.last_error == "HTTP 401: Unauthorized"


def test_status_can_be_turned_off_keeping_alerts(tmp_path, monkeypatch):
    from app_core.app import SystemTrayApp
    from notifications import discord

    monkeypatch.setattr(tg, "TELEGRAM_CONFIG_FILE", tmp_path / "tg.json")
    monkeypatch.setattr(discord, "DISCORD_CONFIG_FILE", tmp_path / "dc.json")
    assert tg.TelegramNotifier(autoload=False).save_config("T", "1", True, 60, send_status=False)
    assert discord.DiscordNotifier(autoload=False).save_config("https://x/y", True, 60, False)
    tel, disc = tg.TelegramNotifier(), discord.DiscordNotifier()
    assert tel.send_status is False and disc.send_status is False
    # Старые файлы без этого поля: состояние присылается, как раньше.
    (tmp_path / "tg.json").write_text(json.dumps({"TELEGRAM_CHAT_ID": "1", "enabled": True}))
    assert tg.TelegramNotifier().send_status is True

    sent = []
    app = types.SimpleNamespace(
        telegram_notifier=tel, discord_notifier=disc,
        last_telegram_notification_time=float("-inf"), last_discord_notification_time=float("-inf"),
        telegram_dispatcher=types.SimpleNamespace(submit=sent.append),
        discord_dispatcher=types.SimpleNamespace(submit=sent.append))
    snapshot = types.SimpleNamespace(cpu_usage=1.0, cpu_temp=None, ram_used=1.0, ram_total=2.0, swap_used=0.0,
                                     swap_total=0.0, disk_used=1.0, disk_total=2.0, net_recv=0.0, net_sent=0.0,
                                     uptime="1:00:00", battery_percent=None, gpu_usage=None,
                                     keyboard_clicks=None, mouse_clicks=None)
    SystemTrayApp._send_periodic_notifications(app, snapshot)
    assert sent == []
