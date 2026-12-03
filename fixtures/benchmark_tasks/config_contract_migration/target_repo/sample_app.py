from config_service import load_legacy_endpoint


def endpoint_for(path):
    return load_legacy_endpoint(path)
