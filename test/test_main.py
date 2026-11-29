# Description: Tests extraction of the current message and recent conversation history.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - Uncommitted: Added follow-up conversation context regression coverage.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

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


if __name__ == '__main__':
    unittest.main()
