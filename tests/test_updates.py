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


def test_apt_install_is_detected(tmp_path):
    package_dir, sources = tmp_path / "opt" / "symo", tmp_path / "sources.list.d"
    (package_dir / "app").mkdir(parents=True)
    sources.mkdir()
    binary = package_dir / "app" / "SyMo"
    binary.touch()
    assert not updates.installed_from_apt_repo(binary, package_dir, sources)      # .deb без репозитория
    (sources / "symo.list").write_text("deb [signed-by=/usr/share/keyrings/symo.gpg] "
                                       "https://olegegoism.github.io/SyMo ./\n")
    assert updates.installed_from_apt_repo(binary, package_dir, sources)
    assert not updates.installed_from_apt_repo(tmp_path / "app.py", package_dir, sources)   # исходники


def test_manual_check_reports_the_result(monkeypatch):
    settings = {'check_updates': False, 'update_last_check': 0.0}
    found, reported = [], []
    checker = updates.UpdateChecker(settings, lambda: None, lambda version, first: found.append(version))
    monkeypatch.setattr(updates, "fetch_latest_version", lambda: "99.0")
    monkeypatch.setattr(updates.GLib, "idle_add", lambda fn, *args: fn(*args))
    monkeypatch.setattr(updates.threading, "Thread", lambda target, **kw: types.SimpleNamespace(start=target))
    # Ручная проверка работает и при выключенной автопроверке.
    checker.check_now(reported.append)
    assert reported == ["99.0"] and found == ["99.0"]
