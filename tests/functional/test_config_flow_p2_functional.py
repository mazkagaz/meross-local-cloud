"""Functional checks for the P2 config-flow hardening."""
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.meross_local_cloud.common import (
    CONF_HTTP_ENDPOINT,
    DOMAIN,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


async def test_yaml_import_is_rejected_explicitly(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_IMPORT},
        data={CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "yaml_import_removed"
