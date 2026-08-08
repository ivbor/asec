from __future__ import annotations

from asec.runtime.config import Config
from asec.code_intelligence.ctags import SymbolProvider
from asec.code_intelligence.ctags import symbol_provider_from_config as ctags_symbol_provider_from_config
from asec.code_intelligence.lsp import lsp_symbol_provider_from_config


def symbol_provider_from_config(config: Config) -> SymbolProvider | None:
    providers = [
        provider
        for provider in [
            ctags_symbol_provider_from_config(config),
            lsp_symbol_provider_from_config(config),
        ]
        if provider is not None
    ]
    if len(providers) > 1:
        raise ValueError("only one optional symbol provider can be enabled at a time")
    return providers[0] if providers else None
