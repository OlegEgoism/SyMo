import time

from app_core.alerts import HOLD_SEC, REPEAT_SEC, AlertMonitor
from app_core.settings import normalize_settings
from app_core.system_usage import MetricsSnapshot

SETTINGS = {'alert_cpu_temp_c': 90, 'alert_ram_percent': 95, 'alert_disk_percent': 0}


def _snapshot(temp=50.0, ram=1.0):
    return MetricsSnapshot(timestamp=time.time(), cpu_temp=temp, cpu_usage=1.0, ram_used=ram, ram_total=100.0,
                           swap_used=0.0, swap_total=0.0, disk_used=99.0, disk_total=100.0, net_recv=0.0,
                           net_sent=0.0, uptime="", keyboard_clicks=None, mouse_clicks=None)


def test_alert_needs_the_threshold_held_and_rearms_after_hysteresis():
    monitor = AlertMonitor()
    assert monitor.check(_snapshot(temp=80), SETTINGS, 0) == []
    assert monitor.check(_snapshot(temp=91), SETTINGS, 1) == []          # только что превысило
    assert len(monitor.check(_snapshot(temp=91), SETTINGS, 1 + HOLD_SEC)) == 1
    assert monitor.check(_snapshot(temp=92), SETTINGS, 2 + HOLD_SEC) == []   # всё ещё выше: не повторять
    assert monitor.check(_snapshot(temp=88), SETTINGS, 3 + HOLD_SEC) == []   # в зоне гистерезиса
    assert monitor.check(_snapshot(temp=91), SETTINGS, 4 + 3 * HOLD_SEC) == []
    assert monitor.check(_snapshot(temp=80), SETTINGS, 5 + 3 * HOLD_SEC) == []   # спало ниже порога − 5
    assert monitor.check(_snapshot(temp=91), SETTINGS, 6 + 3 * HOLD_SEC) == []
    assert len(monitor.check(_snapshot(temp=91), SETTINGS, 6 + 4 * HOLD_SEC)) == 1


def test_short_spike_is_ignored():
    monitor = AlertMonitor()
    for second in range(HOLD_SEC - 1):
        assert monitor.check(_snapshot(temp=95), SETTINGS, second) == []
    # Значение опустилось ниже порога: отсчёт начинается заново.
    assert monitor.check(_snapshot(temp=89), SETTINGS, HOLD_SEC) == []
    assert monitor.check(_snapshot(temp=95), SETTINGS, HOLD_SEC + 1) == []


def test_alert_repeats_after_an_hour_and_respects_zero():
    monitor = AlertMonitor()
    assert monitor.check(_snapshot(ram=96), SETTINGS, 0) == []           # диск выключен порогом 0
    assert len(monitor.check(_snapshot(ram=96), SETTINGS, HOLD_SEC)) == 1
    assert monitor.check(_snapshot(ram=96), SETTINGS, HOLD_SEC + REPEAT_SEC - 1) == []
    assert len(monitor.check(_snapshot(ram=96), SETTINGS, HOLD_SEC + REPEAT_SEC)) == 1


def test_no_sensor_means_no_alert():
    monitor = AlertMonitor()
    assert monitor.check(_snapshot(temp=None), SETTINGS, 0) == []
    assert monitor.check(_snapshot(temp=None), SETTINGS, HOLD_SEC) == []


def test_switch_turns_all_alerts_off_and_keeps_thresholds():
    monitor = AlertMonitor()
    off = normalize_settings({**SETTINGS, "alerts_enabled": False})
    assert off["alert_cpu_temp_c"] == SETTINGS["alert_cpu_temp_c"]
    assert monitor.check(_snapshot(temp=99, ram=99), off, 0) == []
    assert monitor.check(_snapshot(temp=99, ram=99), off, HOLD_SEC) == []
    # После включения отсчёт начинается заново.
    on = normalize_settings(SETTINGS)
    assert on["alerts_enabled"] is True
    assert monitor.check(_snapshot(temp=99), on, HOLD_SEC + 1) == []
    assert len(monitor.check(_snapshot(temp=99), on, 2 * HOLD_SEC + 1)) == 1
