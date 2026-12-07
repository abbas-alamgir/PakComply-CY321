from typing import Any, Dict, List
from .base import BaseConnector


class DeviceAgentConnector(BaseConnector):
    """
    Layer 1: Device Agent Connector (osquery-based fleet collector).
    Gathers local workstation configuration: disk encryption, OS updates, screen lock timeout.
    Satisfies PDPB s.9(2)(b) (equipment security).
    """

    def collect(self) -> List[Dict[str, Any]]:
        # In production, queries Kolide Fleet / osquery TLS endpoint.
        prefix = self.tenant.name[:3].upper()

        return [
            {
                "raw_type": "workstation_device",
                "id": f"{prefix}-LAPTOP-0101",
                "hostname": f"{prefix}-CORP-MBP-01",
                "serial_number": "C02XYZ123456",
                "os": "macOS",
                "os_version": "15.3.1",
                "disk_encrypted": True,  # FileVault ON
                "screen_lock": True,     # Screen lock password after 5 mins
                "firewall_enabled": True,
                "owner_email": f"tariq.mehmood@{self.tenant.name.lower().replace(' ', '')}.pk",
            },
            {
                "raw_type": "workstation_device",
                "id": f"{prefix}-LAPTOP-0102",
                "hostname": f"{prefix}-DEV-WIN-02",
                "serial_number": "PF2989X7",
                "os": "Windows",
                "os_version": "11 Pro 23H2",
                "disk_encrypted": True,  # BitLocker ON
                "screen_lock": True,
                "firewall_enabled": True,
                "owner_email": f"fatima.noor@{self.tenant.name.lower().replace(' ', '')}.pk",
            },
            {
                "raw_type": "workstation_device",
                "id": f"{prefix}-LAPTOP-0103",
                "hostname": f"{prefix}-FIELD-WIN-03",
                "serial_number": "PF8891A2",
                "os": "Windows",
                "os_version": "10 Pro",
                "disk_encrypted": False,  # intentional defect: BitLocker OFF
                "screen_lock": False,     # intentional defect: Screen lock OFF
                "firewall_enabled": True,
                "owner_email": f"bilal.ahmed@{self.tenant.name.lower().replace(' ', '')}.pk",
            },
        ]
