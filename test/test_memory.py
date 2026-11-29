# Description: Tests relevance, bounds, and per-user filtering for saved-chat memory.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - Uncommitted: Added saved-chat memory regression coverage.

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

from components.memory import SavedChatMemory


class SavedChatMemoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / 'webui.db'
        with sqlite3.connect(self.database_path) as database:
            database.execute(
                '''
                CREATE TABLE chat_message (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    user_id TEXT,
                    role TEXT NOT NULL,
                    parent_id TEXT,
                    content TEXT,
                    output TEXT,
                    done BOOLEAN,
                    created_at BIGINT
                )
                '''
            )
        self.memory = SavedChatMemory({
            'components': {
                'memory': {
                    'database_path': str(self.database_path),
                    'max_messages': 100,
                    'max_results': 3,
                    'max_context_chars': 3000,
                },
            },
        })

    async def asyncTearDown(self):
        self.temporary_directory.cleanup()

    def add_turn(self, user_id, chat_id, user_text, assistant_text, created_at):
        with sqlite3.connect(self.database_path) as database:
            database.execute(
                '''
                INSERT INTO chat_message
                    (id, chat_id, user_id, role, parent_id, content, output, done, created_at)
                VALUES (?, ?, ?, 'user', NULL, ?, NULL, 1, ?)
                ''',
                (
                    f'user-{created_at}',
                    chat_id,
                    user_id,
                    json.dumps(user_text),
                    created_at,
                ),
            )
            database.execute(
                '''
                INSERT INTO chat_message
                    (id, chat_id, user_id, role, parent_id, content, output, done, created_at)
                VALUES (?, ?, ?, 'assistant', ?, ?, NULL, 1, ?)
                ''',
                (
                    f'assistant-{created_at}',
                    chat_id,
                    user_id,
                    'unlinked-parent-id',
                    json.dumps(assistant_text),
                    created_at + 1,
                ),
            )

    async def test_returns_relevant_memory_only_for_user_and_other_chats(self):
        self.add_turn('user-a', 'prior-chat', 'Who is CR7?', 'CR7 is Cristiano Ronaldo.', 1)
        self.add_turn('user-a', 'active-chat', 'CR7 current discussion', 'Active answer.', 10)
        self.add_turn('user-b', 'other-user-chat', 'Who is CR7?', 'Private other-user answer.', 20)
        self.add_turn('user-a', 'unrelated-chat', 'Explain photosynthesis.', 'Plants make food.', 30)

        results = await self.memory.search('user-a', 'active-chat', 'Tell me more about CR7')

        self.assertEqual(len(results), 1)
        self.assertIn('Cristiano Ronaldo', results[0])
        self.assertNotIn('Private other-user answer', results[0])
        self.assertNotIn('Active answer', results[0])
        self.assertNotIn('Plants make food', results[0])

    async def test_bounds_result_count_and_context_characters(self):
        self.memory.max_results = 2
        self.memory.max_context_chars = 120
        self.add_turn('user-a', 'chat-1', 'Question about CR7', 'Answer about CR7. ' * 50, 1)
        self.add_turn('user-a', 'chat-2', 'Another CR7 question', 'Another CR7 answer. ' * 50, 3)
        self.add_turn('user-a', 'chat-3', 'More about CR7', 'More CR7 facts. ' * 50, 5)

        results = await self.memory.search('user-a', None, 'Explain CR7')

        self.assertLessEqual(len(results), 2)
        self.assertLessEqual(sum(map(len, results)), 120)

    async def test_skips_lookup_without_authenticated_user(self):
        results = await self.memory.search(None, None, 'CR7')

        self.assertEqual(results, [])

    async def test_skips_oversized_messages(self):
        self.add_turn('user-a', 'large-chat', 'needle ' + ('x' * 12000), 'Oversized turn.', 1)

        results = await self.memory.search('user-a', None, 'needle')

        self.assertEqual(results, [])


if __name__ == '__main__':
    unittest.main()
