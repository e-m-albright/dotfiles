"""Tailscale Serve proxies one loopback-only site to the tailnet."""

import re
from functools import cached_property

from dotfiles.features.remote.models import CaffeineStatus, RemoteStatus
from dotfiles.ports import ProcessRunner
from dotfiles.result import StepResult

_PRIVATE_SITE_COMMAND = (
    "tailscale",
    "serve",
    "--https=8443",
    "--bg",
    "--yes",
    "http://127.0.0.1:8765",
)
_PRIVATE_SITE_URL = re.compile(r"https://[^\s/]+:8443")


class RemoteService:
    """Manage private site access over Tailscale."""

    def __init__(self, *, runner: ProcessRunner) -> None:
        self._runner = runner

    def _line(self, command: tuple[str, ...]) -> str:
        result = self._runner.run(command, timeout=10)
        return result.stdout.strip() if result.ok else ""

    @cached_property
    def _user(self) -> str:
        return self._line(("id", "-un")) or "user"

    @cached_property
    def _host(self) -> str:
        host = self._line(("scutil", "--get", "LocalHostName"))
        return host or self._line(("hostname", "-s")) or "localhost"

    def tailscale_up(self, *, dry_run: bool) -> StepResult:
        if dry_run:
            return StepResult(level="info", message="DRY RUN: tailscale up")
        result = self._runner.run(("tailscale", "up"))
        if result.ok:
            return StepResult(level="success", message="Tailscale up")
        return StepResult(level="error", message=f"tailscale up failed: {result.stderr.strip()}")

    def tailscale_down(self, *, dry_run: bool) -> StepResult:
        if dry_run:
            return StepResult(level="info", message="DRY RUN: tailscale down")
        result = self._runner.run(("tailscale", "down"))
        if result.ok:
            return StepResult(level="success", message="Tailscale down")
        return StepResult(level="error", message=f"tailscale down failed: {result.stderr.strip()}")

    @cached_property
    def _tailscale(self) -> tuple[bool, str | None]:
        if self._runner.run(("tailscale", "status"), timeout=10).ok:
            ip = self._line(("tailscale", "ip", "-4"))
            return True, (ip or None)
        return False, None

    def tailscale_status(self) -> tuple[bool, str | None]:
        return self._tailscale

    def private_site_enable(self, *, dry_run: bool) -> StepResult:
        if dry_run:
            return StepResult(level="info", message="DRY RUN: enable private site on Tailscale")
        result = self._runner.run(_PRIVATE_SITE_COMMAND)
        if result.ok:
            return StepResult(level="success", message="Private site available on Tailscale")
        return StepResult(level="error", message=f"Tailscale Serve failed: {result.stderr.strip()}")

    def private_site_url(self) -> str | None:
        result = self._runner.run(("tailscale", "serve", "status"), timeout=10)
        if not result.ok or "No serve config" in result.stdout:
            return None
        match = _PRIVATE_SITE_URL.search(result.stdout)
        return match.group(0) if match else None

    def caffeine_status(self) -> CaffeineStatus:
        result = self._runner.run(("pmset", "-g", "assertions"), timeout=10)
        if not result.ok:
            return CaffeineStatus(available=False)
        active = "Caffeine is Active" in result.stdout
        return CaffeineStatus(available=True, active=active)

    def status(self) -> RemoteStatus:
        connected, ip = self._tailscale
        return RemoteStatus(
            tailscale_connected=connected,
            tailnet_ip=ip,
            host=self._host,
            user=self._user,
            private_site_url=self.private_site_url(),
            caffeine=self.caffeine_status(),
        )
