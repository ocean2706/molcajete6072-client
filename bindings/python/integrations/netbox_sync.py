"""Draft NetBox interconnector: syncs NetBox sites -> datacenters and devices/VMs -> connections."""

import os
from typing import Any


class NetBoxConnector:
    def __init__(self, url: str | None = None, token: str | None = None):
        self.url = (url or os.getenv("NETBOX_URL", "")).rstrip("/")
        self.token = token or os.getenv("NETBOX_TOKEN", "")

    def fetch_devices(self, site: str | None = None) -> list[dict[str, Any]]:
        """Draft: GET {self.url}/api/dcim/devices/ with Authorization: Token {self.token}."""
        return []

    def fetch_vms(self, site: str | None = None) -> list[dict[str, Any]]:
        """Draft: GET {self.url}/api/virtualization/virtual-machines/."""
        return []

    def map_to_connection(self, device: dict[str, Any], datacenter_id: int = 1) -> dict[str, Any]:
        return {
            "name": device.get("name", "unknown"),
            "protocol": "ssh",
            "host": (device.get("primary_ip") or {}).get("address", "").split("/")[0],
            "port": 22,
            "datacenter_id": datacenter_id,
        }
