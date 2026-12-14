"""Domain models for private site access."""

from pydantic import BaseModel, ConfigDict


class CaffeineStatus(BaseModel):
    """Effective Caffeine sleep-prevention assertion."""

    model_config = ConfigDict(frozen=True)

    available: bool
    active: bool = False

    @property
    def summary(self) -> str:
        if not self.available:
            return "unavailable"
        if not self.active:
            return "inactive"
        return "active · preventing sleep"


class RemoteStatus(BaseModel):
    """Snapshot of the Mac's phone-access state."""

    model_config = ConfigDict(frozen=True)

    tailscale_connected: bool
    tailnet_ip: str | None
    host: str
    user: str
    private_site_url: str | None = None
    caffeine: CaffeineStatus = CaffeineStatus(available=False)
