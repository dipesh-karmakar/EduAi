# Description: Submits image workflows to ComfyUI and returns generated images.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - 7de329d: Added image prompt guidance and GPU/model handoff support.
# - 3898fb9: Added bounded image-generation polling.
# - f9dc837: Added the initial ComfyUI image-generation component.

import asyncio
import base64
import json
import random
import httpx


class ImageGen:
    def __init__(self, config):
        c = config['components']['imagegen']
        self.url = c['url']
        self.workflow = json.load(open(c['workflow']))
        self.prompt_node, self.seed_node, self.seed_field = c['prompt_node'], c['seed_node'], c['seed_field']
        self.http = httpx.AsyncClient(timeout=600)
        self.minimum_free_vram = c.get('minimum_free_vram_mb', 7168) * 1024 * 1024
        self.memory_release_timeout = c.get('memory_release_timeout_seconds', 60)

    async def generate(self, prompt):
        # Copy the shared template before filling in request-specific prompt and seed values.
        wf = json.loads(json.dumps(self.workflow))
        prompt = 'Illustration only, with no words, text, letters, labels, captions, logos, or watermarks. ' + prompt.strip()
        prompt_inputs = wf[self.prompt_node]['inputs']
        if 'text' in prompt_inputs:
            prompt_inputs['text'] = prompt
        else:
            # Flux workflows may expose separate CLIP-L and T5 prompt inputs.
            if 'clip_l' in prompt_inputs:
                prompt_inputs['clip_l'] = prompt
            if 't5xxl' in prompt_inputs:
                prompt_inputs['t5xxl'] = prompt
        wf[self.seed_node]['inputs'][self.seed_field] = random.randint(0, 2**31)
        r = await self.http.post(self.url + '/prompt', json={'prompt': wf})
        r.raise_for_status()
        pid = r.json()['prompt_id']
        # Bound polling so a stalled ComfyUI job cannot hold the request indefinitely.
        deadline = asyncio.get_running_loop().time() + 300
        while True:
            await asyncio.sleep(1)
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError('ComfyUI image generation timed out')
            history = (await self.http.get(self.url + '/history/' + pid, timeout=30)).json()
            if pid in history:
                break
        image = next(i for node in history[pid]['outputs'].values() for i in node.get('images', []))
        raw = await self.http.get(self.url + '/view', params=image)
        await self._release_gpu_memory()
        return 'data:image/png;base64,' + base64.b64encode(raw.content).decode()

    async def _release_gpu_memory(self):
        response = await self.http.post(
            self.url + '/free',
            json={'unload_models': True, 'free_memory': True},
        )
        response.raise_for_status()

        deadline = asyncio.get_running_loop().time() + self.memory_release_timeout
        while True:
            response = await self.http.get(self.url + '/system_stats')
            response.raise_for_status()
            devices = response.json().get('devices', [])
            if not devices or 'vram_free' not in devices[0]:
                raise RuntimeError('ComfyUI did not report GPU memory availability')
            if devices[0]['vram_free'] >= self.minimum_free_vram:
                return
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError('ComfyUI did not release enough GPU memory for inference')
            await asyncio.sleep(1)

    async def close(self):
        await self.http.aclose()


def build(config, parts):
    return ImageGen(config)
