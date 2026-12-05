import io
import types
import json

from app_core import updates


def test_version_comparison():
    assert updates.parse_version("v1.2.10") == (1, 2, 10)
    assert updates.parse_version("beta") is None
    assert updates.is_newer("v1.3.0", "1.2.0") and updates.is_newer("1.10", "1.9.9")
    assert not updates.is_newer("1.2.0", "1.2.0") and not updates.is_newer("", "1.2.0")


def test_fetch_latest_version(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda request, timeout: io.BytesIO(json.dumps({"tag_name": "v2.0.1"}).encode()))
    assert updates.fetch_latest_version() == "2.0.1"

    def offline(request, timeout):
        raise OSError("no network")

    monkeypatch.setattr(updates.urllib.request, "urlopen", offline)
    assert updates.fetch_latest_version() is None


def test_failed_check_retries_within_the_hour(monkeypatch):
    settings = {'check_updates': True, 'update_last_check': 0.0}
    checker = updates.UpdateChecker(settings, lambda: None, lambda version, first: None)
    started = []
    monkeypatch.setattr(updates.threading, "Thread", lambda target, **kw: types.SimpleNamespace(
        start=lambda: started.append(target)))
    checker.check()
    assert started and settings['update_last_check'] > 0
    # Сети не было: время прошлой проверки откатывается, следующий ежечасный вызов повторит её.
    checker._on_checked(None, 0.0)
    assert settings['update_last_check'] == 0.0
    # Время из будущего (часы переводили назад) не откладывает проверку на сутки и больше.
    settings['update_last_check'] = updates.time.time() + 10 * updates.CHECK_INTERVAL_SEC
    started.clear()
    checker.check()
    assert started
