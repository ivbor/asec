import pytest

from asec.tools.plugins import ToolPluginDescriptor


def test_plugin_descriptor_requires_portable_contract():
    descriptor = ToolPluginDescriptor("local_linter", "1.0", {"type": "object"}, {"type": "object"})
    assert descriptor.validate() is descriptor


@pytest.mark.parametrize("name", ["", "Not valid", "slash/name"])
def test_plugin_descriptor_rejects_unsafe_names(name):
    with pytest.raises(ValueError):
        ToolPluginDescriptor(name, "1.0", {}, {}).validate()
