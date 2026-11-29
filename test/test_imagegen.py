# Description: Tests GPU-memory release before inference resumes.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - Uncommitted: Added bounded ComfyUI memory-release checks.

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

from components.imagegen import ImageGen


class FakeResponse:
    def __init__(self, data=None):
        self.data = data or {}

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeHTTPClient:
    def __init__(self, free_vram_values):
        self.free_vram_values = iter(free_vram_values)
        self.get = AsyncMock(side_effect=self._get)
        self.post = AsyncMock(return_value=FakeResponse())

    async def _get(self, url):
        return FakeResponse({'devices': [{'vram_free': next(self.free_vram_values)}]})


class ImageGenerationMemoryTests(unittest.IsolatedAsyncioTestCase):
    def make_imagegen(self, values, timeout=1):
        imagegen = ImageGen.__new__(ImageGen)
        imagegen.http = FakeHTTPClient(values)
        imagegen.url = 'http://comfyui:8188'
        imagegen.minimum_free_vram = 100
        imagegen.memory_release_timeout = timeout
        return imagegen

    async def test_waits_until_minimum_free_vram_is_available(self):
        imagegen = self.make_imagegen([99, 100])
        with patch('components.imagegen.asyncio.sleep', new_callable=AsyncMock) as sleep:
            await imagegen._release_gpu_memory()

        imagegen.http.post.assert_awaited_once()
        self.assertEqual(imagegen.http.get.await_count, 2)
        sleep.assert_awaited_once_with(1)

    async def test_fails_explicitly_when_comfyui_does_not_release_vram(self):
        imagegen = self.make_imagegen([99], timeout=0)

        with self.assertRaisesRegex(TimeoutError, 'did not release enough GPU memory'):
            await imagegen._release_gpu_memory()


if __name__ == '__main__':
    unittest.main()
