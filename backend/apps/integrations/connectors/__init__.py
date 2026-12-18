from .aws import AwsConnector
from .base import BaseConnector, ConnectorError, TransientConnectorError
from .cloud import CloudProviderConnector
from .device import DeviceAgentConnector
from .google_workspace import GoogleWorkspaceConnector
from .identity import IdentityProviderConnector
from .microsoft365 import Microsoft365Connector

# Live connectors by Integration.type (Phase 7). The sample connectors stay for run_checks and the demo.
LIVE_CONNECTORS = {
    'google_workspace': GoogleWorkspaceConnector,
    'microsoft365': Microsoft365Connector,
    'aws': AwsConnector,
}


def get_connector(integration, **kwargs):
    try:
        return LIVE_CONNECTORS[integration.type](integration, **kwargs)
    except KeyError:
        raise ConnectorError(f'No live connector for {integration.type}.') from None


__all__ = [
    'AwsConnector', 'BaseConnector', 'CloudProviderConnector', 'ConnectorError', 'DeviceAgentConnector',
    'GoogleWorkspaceConnector', 'IdentityProviderConnector', 'LIVE_CONNECTORS', 'Microsoft365Connector',
    'TransientConnectorError', 'get_connector',
]
