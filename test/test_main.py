# Description: Tests extraction of the current message and recent conversation history.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - Uncommitted: Added follow-up conversation context regression coverage.

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

import main
from main import MAX_HISTORY_CHARS, split_message


class MessageSplittingTests(unittest.TestCase):
    def test_preserves_recent_user_and_assistant_turns_and_current_image(self):
        messages = [
            {'role': 'system', 'content': 'Do not include this system message.'},
            {'role': 'user', 'content': 'Who is CR7?'},
            {'role': 'assistant', 'content': 'CR7 is Cristiano Ronaldo.'},
            {
                'role': 'user',
                'content': [
                    {'type': 'text', 'text': 'How many goals did he score?'},
                    {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,abc'}},
                ],
            },
        ]

        text, images, history = split_message(messages)

        self.assertEqual(text, 'How many goals did he score?')
        self.assertEqual(images, ['data:image/png;base64,abc'])
        self.assertEqual(
            history,
            ['Student: Who is CR7?', 'Tutor: CR7 is Cristiano Ronaldo.'],
        )

    def test_caps_history_text_to_limit(self):
        messages = [
            {'role': 'assistant', 'content': 'A' * (MAX_HISTORY_CHARS + 500)},
            {'role': 'user', 'content': 'Follow-up'},
        ]

        _, _, history = split_message(messages)

        self.assertEqual(len(history[0].removeprefix('Tutor: ')), MAX_HISTORY_CHARS)


class ChatIdentityForwardingTests(unittest.IsolatedAsyncioTestCase):
    async def test_passes_authenticated_identity_and_chat_id_to_pipeline(self):
        observed_job = {}

        async def fake_run(job, parts, config):
            observed_job.update(job)
            yield 'reply', 'ok'

        body = {
            'model': 'tutor-class-9-12',
            'messages': [{'role': 'user', 'content': 'Question'}],
        }
        app = SimpleNamespace(state=SimpleNamespace(
            config={'levels': {'class-9-12': 'Use suitable detail.'}},
            parts={},
        ))

        async def receive():
            return {
                'type': 'http.request',
                'body': json.dumps(body).encode(),
                'more_body': False,
            }

        request = Request({
            'type': 'http',
            'method': 'POST',
            'path': '/v1/chat/completions',
            'headers': [
                (b'x-openwebui-user-id', b'user-123'),
                (b'x-openwebui-chat-id', b'chat-123'),
            ],
            'query_string': b'',
            'app': app,
        }, receive)

        with patch.object(main, 'run', fake_run):
            await main.chat(request)

        self.assertEqual(observed_job['user_id'], 'user-123')
        self.assertEqual(observed_job['chat_id'], 'chat-123')


if __name__ == '__main__':
    unittest.main()
