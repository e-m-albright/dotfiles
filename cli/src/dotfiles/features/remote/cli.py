"""`dotfiles remote` — Tailscale-direct phone access lifecycle and status."""

import typer

from dotfiles.app.context import app_context
from dotfiles.console import (
    console,
    has_errors,
    print_field,
    print_title,
    render_steps,
)
from dotfiles.features.remote.models import RemoteStatus
from dotfiles.features.remote.service import RemoteService
from dotfiles.result import StepResult

remote_app = typer.Typer(
    help="Manage phone access over the private Tailscale network.",
)


def _service(ctx: typer.Context) -> RemoteService:
    app_ctx = app_context(ctx)
    return RemoteService(runner=app_ctx.runner)


def _tailscale_value(status: RemoteStatus) -> str:
    if status.tailscale_connected:
        return f"connected · {status.tailnet_ip}"
    return "not connected"


@remote_app.command()
def on(
    ctx: typer.Context,
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print actions without changing anything."
    ),
    no_tailscale: bool = typer.Option(False, "--no-tailscale", help="Skip bringing Tailscale up."),
) -> None:
    """Connect Tailscale and enable the tailnet-only private site."""
    service = _service(ctx)
    print_title(console, "Remote", "on")
    steps: list[StepResult] = []
    if not no_tailscale:
        steps.append(service.tailscale_up(dry_run=dry_run))
        if has_errors(steps):
            render_steps(console, steps)
            raise typer.Exit(code=1)
    steps.append(service.private_site_enable(dry_run=dry_run))
    render_steps(console, steps)
    print_field(console, "Private site", service.private_site_url() or "not configured")
    print_field(console, "Caffeine", service.caffeine_status().summary)
    if has_errors(steps):
        raise typer.Exit(code=1)


@remote_app.command()
def off(
    ctx: typer.Context,
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print actions without changing anything."
    ),
) -> None:
    """Disconnect Tailscale on this Mac."""
    service = _service(ctx)
    print_title(console, "Remote", "off")
    steps = [service.tailscale_down(dry_run=dry_run)]
    render_steps(console, steps)
    if has_errors(steps):
        raise typer.Exit(code=1)


@remote_app.command()
def tailscale(
    ctx: typer.Context,
    up: bool = typer.Option(False, "--up", help="Connect this machine to its tailnet."),
    down: bool = typer.Option(False, "--down", help="Disconnect this machine from its tailnet."),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print actions without changing anything."
    ),
) -> None:
    """Manage this machine's Tailscale connectivity."""
    if up and down:
        raise typer.BadParameter("Choose only one of --up or --down")
    service = _service(ctx)
    if up:
        step = service.tailscale_up(dry_run=dry_run)
    elif down:
        step = service.tailscale_down(dry_run=dry_run)
    else:
        connected, ip = service.tailscale_status()
        print_field(console, "Tailscale", f"connected · {ip}" if connected else "not connected")
        return
    render_steps(console, [step])
    if step.level == "error":
        raise typer.Exit(code=1)


@remote_app.command()
def status(ctx: typer.Context) -> None:
    """Show Tailscale, private site and sleep status."""
    service = _service(ctx)
    state = service.status()
    print_title(console, "Remote", "status")
    print_field(console, "Tailscale", _tailscale_value(state))
    print_field(console, "Private site", state.private_site_url or "not configured")
    print_field(console, "Caffeine", state.caffeine.summary)
    print_field(console, "Host", f"{state.user}@{state.host}")
