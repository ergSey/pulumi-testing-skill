"""Server group settings from stack config, validated before any resource exists."""

from dataclasses import dataclass, fields

ERROR_PREFIX = "server group"


@dataclass(frozen=True)
class ServerGroupConfig:
    name: str
    image: str
    count: int = 1
    instance_type: str = "t3.micro"
    disk_gb: int = 0
    subnet_id: str = ""


def parse_config(raw):
    """Build a ServerGroupConfig from a config mapping or raise ValueError."""
    name = raw.get("name", "?")
    known = {field.name for field in fields(ServerGroupConfig)}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ValueError(f"{ERROR_PREFIX} '{name}': unknown fields: {', '.join(unknown)}")
    missing = [key for key in ("name", "image") if not raw.get(key)]
    if missing:
        raise ValueError(f"{ERROR_PREFIX} '{name}': required fields are empty: {', '.join(missing)}")
    for key, minimum in (("count", 1), ("disk_gb", 0)):
        value = raw.get(key, minimum)
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            raise ValueError(f"{ERROR_PREFIX} '{name}': {key} must be an integer >= {minimum}, got {value!r}")
    return ServerGroupConfig(**raw)
