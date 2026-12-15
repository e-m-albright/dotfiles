from dotfiles.features.remote.service import RemoteService
from dotfiles.testing.fakes import FakeProcessRunner


def _tailnet(runner: FakeProcessRunner, ip: str = "100.64.0.1") -> None:
    runner.script(("tailscale", "status"), exit_code=0)
    runner.script(("tailscale", "ip", "-4"), stdout=f"{ip}\n")


def test_tailscale_up_down_and_dry_run() -> None:
    runner = FakeProcessRunner()
    service = RemoteService(runner=runner)
    assert service.tailscale_up(dry_run=False).level == "success"
    assert service.tailscale_down(dry_run=False).level == "success"
    before = list(runner.calls)
    assert "DRY RUN" in service.tailscale_down(dry_run=True).message
    assert runner.calls == before


def test_tailscale_failure_is_visible() -> None:
    runner = FakeProcessRunner()
    runner.script(("tailscale", "up"), exit_code=1, stderr="needs login\n")
    assert "needs login" in RemoteService(runner=runner).tailscale_up(dry_run=False).message


def test_private_site_enable_and_status() -> None:
    runner = FakeProcessRunner()
    command = (
        "tailscale",
        "serve",
        "--https=8443",
        "--bg",
        "--yes",
        "http://127.0.0.1:8765",
    )
    runner.script(
        ("tailscale", "serve", "status"),
        stdout=(
            "Available on your tailnet:\n"
            "https://mac.example.ts.net:8443\n"
            "|-- proxy http://127.0.0.1:8765\n"
        ),
    )
    service = RemoteService(runner=runner)

    assert service.private_site_enable(dry_run=False).level == "success"
    assert command in runner.calls
    assert service.private_site_url() == "https://mac.example.ts.net:8443"


def test_private_site_dry_run_and_missing_status() -> None:
    runner = FakeProcessRunner()
    runner.script(("tailscale", "serve", "status"), stdout="No serve config\n")
    service = RemoteService(runner=runner)

    assert "DRY RUN" in service.private_site_enable(dry_run=True).message
    assert not any(call[:2] == ("tailscale", "serve") and len(call) > 2 for call in runner.calls)
    assert service.private_site_url() is None


def test_caffeine_status_reports_effective_sleep_prevention() -> None:
    active = FakeProcessRunner()
    active.script(
        ("pmset", "-g", "assertions"),
        stdout=(
            'pid 1038(Caffeine): UserIsActive named: "Caffeine is Active"\n'
            "  Timeout will fire in 597 secs Action=TimeoutActionRelease\n"
        ),
    )
    assert RemoteService(runner=active).caffeine_status().summary == "active · preventing sleep"


def test_caffeine_status_reports_inactive_or_unavailable() -> None:
    unavailable = FakeProcessRunner()
    unavailable.script(("pmset", "-g", "assertions"), exit_code=1)
    assert RemoteService(runner=unavailable).caffeine_status().summary == "unavailable"

    inactive = FakeProcessRunner()
    inactive.script(("pmset", "-g", "assertions"), stdout="PreventSystemSleep 0\n")
    assert RemoteService(runner=inactive).caffeine_status().summary == "inactive"


def test_status_includes_private_site_and_sleep_state() -> None:
    runner = FakeProcessRunner()
    runner.script(("id", "-un"), stdout="dev\n")
    runner.script(("scutil", "--get", "LocalHostName"), stdout="mac\n")
    _tailnet(runner)
    runner.script(
        ("pmset", "-g", "assertions"),
        stdout='pid 1038(Caffeine): PreventUserIdleSystemSleep named: "Caffeine is Active"\n',
    )
    service = RemoteService(runner=runner)

    status = service.status()
    assert status.caffeine.summary == "active · preventing sleep"
    assert status.tailnet_ip == "100.64.0.1"
    assert status.private_site_url is None


def test_disconnected_status_falls_back_to_hostname() -> None:
    runner = FakeProcessRunner()
    runner.script(("tailscale", "status"), exit_code=1)
    runner.script(("hostname", "-s"), stdout="fallback\n")
    service = RemoteService(runner=runner)
    assert service.status().tailscale_connected is False
    assert service.status().host == "fallback"


def test_tailscale_down_failure_is_visible() -> None:
    runner = FakeProcessRunner()
    runner.script(("tailscale", "down"), exit_code=1, stderr="denied")
    step = RemoteService(runner=runner).tailscale_down(dry_run=False)
    assert step.level == "error"
    assert "denied" in step.message


def test_remote_status_probes_are_bounded():
    runner = FakeProcessRunner()
    RemoteService(runner=runner).status()
    assert runner.timeouts
    assert all(timeout == 10 for timeout in runner.timeouts)
