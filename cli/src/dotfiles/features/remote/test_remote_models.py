from dotfiles.features.remote.models import RemoteStatus
from dotfiles.result import StepResult


def test_step_result_levels() -> None:
    result = StepResult(level="success", message="ok")
    assert result.level == "success"
    assert result.message == "ok"


def test_remote_status_defaults_to_unconfigured_site() -> None:
    status = RemoteStatus(
        tailscale_connected=False,
        tailnet_ip=None,
        host="mac",
        user="dev",
    )
    assert status.private_site_url is None
