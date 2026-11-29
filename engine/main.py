# Description: Serves the OpenAI-compatible tutoring API and streamed responses.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - 7de329d: Added explicit streaming and non-streaming service errors.
# - f9dc837: Added the initial FastAPI engine endpoints.
# - Uncommitted: Preserves recent conversation turns for follow-up questions.
# - Uncommitted: Forwards authenticated user and chat IDs for private saved-chat lookup.

from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
import time
import uuid

import httpx
import yaml

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from components import close, load
from pipeline import run

PREFIX = 'tutor-'
MAX_HISTORY_MESSAGES = 6
MAX_HISTORY_CHARS = 6000
log = logging.getLogger('engine')
log.setLevel(logging.INFO)
if not log.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(levelname)s %(name)s: %(message)s'))
    log.addHandler(handler)
    log.propagate = False


def create_app(config_path=None):
    path = Path(config_path) if config_path else Path(__file__).with_name('config.yaml')

    @asynccontextmanager
    async def lifespan(app):
        with path.open(encoding='utf-8') as config_file:
            config = yaml.safe_load(config_file)
        parts = load(config)
        app.state.config = config
        app.state.parts = parts
        try:
            yield
        finally:
            await close(parts)

    return FastAPI(lifespan=lifespan)


app = create_app()


@app.get('/v1/models')
def models(request: Request):
    config = request.app.state.config
    return {
        'object': 'list',
        'data': [{'id': PREFIX + name, 'object': 'model', 'owned_by': 'local'} for name in config['levels']],
    }


def _text_content(content):
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return '\n'.join(
            part['text']
            for part in content
            if isinstance(part, dict)
            and part.get('type') == 'text'
            and isinstance(part.get('text'), str)
        ).strip()
    return ''


def split_message(messages):
    current = messages[-1]
    content = current.get('content', '')
    text = _text_content(content)
    images = []
    if isinstance(content, list):
        for part in content:
            if (
                isinstance(part, dict)
                and part.get('type') == 'image_url'
                and isinstance(part.get('image_url'), dict)
            ):
                url = part['image_url'].get('url')
                if isinstance(url, str):
                    images.append(url)

    history = []
    remaining_chars = MAX_HISTORY_CHARS
    for message in reversed(messages[:-1][-MAX_HISTORY_MESSAGES:]):
        role = message.get('role')
        if role not in ('user', 'assistant'):
            continue
        previous_text = _text_content(message.get('content', ''))
        if not previous_text:
            continue
        previous_text = previous_text[:remaining_chars]
        speaker = 'Student' if role == 'user' else 'Tutor'
        history.append(f'{speaker}: {previous_text}')
        remaining_chars -= len(previous_text)
        if remaining_chars <= 0:
            break

    return text, images, list(reversed(history))


def chunk(model, delta, finish=None):
    data = {
        'id': 'chatcmpl-' + uuid.uuid4().hex,
        'object': 'chat.completion.chunk',
        'created': int(time.time()),
        'model': model,
        'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}],
    }
    return 'data: ' + json.dumps(data) + '\n\n'


@app.post('/v1/chat/completions')
async def chat(request: Request):
    config = request.app.state.config
    parts = request.app.state.parts
    body = await request.json()
    model = body['model']
    level = model[len(PREFIX):] if model.startswith(PREFIX) else 'class-9-12'
    if level not in config['levels']:
        level = 'class-9-12'
    text, images, history = split_message(body['messages'])
    job = {
        'request_id': uuid.uuid4().hex[:12],
        'text': text,
        'images': images,
        'history': history,
        'user_id': request.headers.get('x-openwebui-user-id'),
        'chat_id': body.get('chat_id') or request.headers.get('x-openwebui-chat-id'),
        'level': level,
    }

    async def stream():
        yield chunk(model, {'role': 'assistant'})
        try:
            async for kind, value in run(job, parts, config):
                yield chunk(model, {'content': ('_' + value + '_\n\n') if kind == 'status' else value})
        except (httpx.HTTPError, TimeoutError):
            # Headers are already sent; report failures as an SSE event and terminate cleanly.
            log.exception('streaming chat completion failed')
            yield 'data: ' + json.dumps({
                'error': {
                    'message': 'A model or image service failed while processing this request.',
                    'type': 'server_error',
                },
            }) + '\n\n'
            yield 'data: [DONE]\n\n'
            return
        yield chunk(model, {}, 'stop')
        yield 'data: [DONE]\n\n'

    if body.get('stream'):
        return StreamingResponse(stream(), media_type='text/event-stream')
    final = ''
    try:
        async for kind, value in run(job, parts, config):
            if kind == 'reply':
                final = value
    except (httpx.HTTPError, TimeoutError):
        log.exception('chat completion failed')
        return JSONResponse({
            'error': {
                'message': 'A model or image service failed while processing this request.',
                'type': 'server_error',
            },
        }, status_code=502)
    return JSONResponse({
        'id': 'chatcmpl-' + uuid.uuid4().hex,
        'object': 'chat.completion',
        'created': int(time.time()),
        'model': model,
        'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': final}, 'finish_reason': 'stop'}],
    })
