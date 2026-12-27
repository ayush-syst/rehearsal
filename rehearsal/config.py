import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name, default):
    return field(default_factory=lambda: os.environ.get(name, default))


@dataclass
class Config:
    pg_host: str = _env("REHEARSAL_PG_HOST", "127.0.0.1")
    pg_port: str = _env("REHEARSAL_PG_PORT", "5544")
    pg_admin: str = _env("REHEARSAL_PG_ADMIN", "rehearsal")
    # Owns the shop's tables, and nothing else. Released changes run as this role.
    pg_role: str = _env("REHEARSAL_PG_ROLE", "shop_app")
    database: str = _env("REHEARSAL_DATABASE", "shop")
    snapshot: str = _env("REHEARSAL_SNAPSHOT", "shop_snapshot")
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("REHEARSAL_DATA", "data")).resolve()
    )

    requests_per_second: int = 60
    connections: int = 50
    warm_up: float = 2.0
    cool_down: float = 1.5
    report_seconds: float = 6.0
    change_limit: float = 120.0
    longest_ok_wait: float = 1.0

    @property
    def practice_role(self):
        """Changes run on a copy as this role. It may alter the shop's tables, but it is not
        the shop's role, whose settings are shared with the real database."""
        return f"{self.database}_rehearsal"

    def dsn(self, database, user=None, app="rehearsal"):
        return (
            f"host={self.pg_host} port={self.pg_port} dbname={database} "
            f"user={user or self.pg_admin} application_name={app}"
        )
