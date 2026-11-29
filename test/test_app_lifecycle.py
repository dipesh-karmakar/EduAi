# Description: Tests deferred application setup and asynchronous client cleanup.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - Uncommitted: Added application lifecycle regression coverage.

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

from components import close
from main import create_app


class FakeComponent:
    def __init__(self):
        self.closed = False

    async def close(self):
        self.closed = True


class ApplicationLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_initializes_components_on_startup_and_closes_them_on_shutdown(self):
        component = FakeComponent()
        parts = {'component': component}
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / 'config.yaml'
            config_path.write_text('levels: {}\ncomponents: {}\n', encoding='utf-8')
            app = create_app(config_path)
            with patch('main.load', return_value=parts) as load_components:
                async with app.router.lifespan_context(app):
                    load_components.assert_called_once_with({'levels': {}, 'components': {}})
                    self.assertIs(app.state.parts, parts)
                    self.assertFalse(component.closed)

            self.assertTrue(component.closed)

    async def test_ignores_components_without_asynchronous_resources(self):
        await close({'stateless': object()})


if __name__ == '__main__':
    unittest.main()
