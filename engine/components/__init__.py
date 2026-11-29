# Description: Loads enabled engine components from configuration.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - f9dc837: Added dynamic component loading.

import asyncio
import importlib


def load(config):
    parts = {}
    # Preserve configuration order so components can receive earlier dependencies.
    for name, cfg in config['components'].items():
        if cfg.get('enabled', False):
            module = importlib.import_module('components.' + name)
            parts[name] = module.build(config, parts)
    return parts


async def close(parts):
    closers = [
        component.close()
        for component in reversed(tuple(parts.values()))
        if callable(getattr(component, 'close', None))
    ]
    if closers:
        await asyncio.gather(*closers)
