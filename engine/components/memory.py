# Description: Retrieves relevant completed conversations from the signed-in user's saved chats.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - Uncommitted: Added per-user saved-chat context retrieval.

import asyncio
from collections import Counter, defaultdict
import json
import logging
import math
from pathlib import Path
import re
import sqlite3

log = logging.getLogger('engine')

_TOKEN = re.compile(r'\w+', re.UNICODE)
_STOP_WORDS = frozenset(
    'a an and are as at be been but by for from had has have he her hers him his i if in '
    'into is it its me my of on or our ours she so that the their them they this to us was '
    'we were what when where which who why will with you your'.split()
)


def _terms(text):
    return [
        term
        for term in _TOKEN.findall(text.casefold())
        if len(term) > 1 and term not in _STOP_WORDS
    ]


def _text_from_value(value):
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return value
        if isinstance(decoded, str):
            return decoded
        return _text_from_value(decoded)
    if isinstance(value, list):
        return '\n'.join(filter(None, (_text_from_value(item) for item in value)))
    if isinstance(value, dict):
        if isinstance(value.get('text'), str):
            return value['text']
        for key in ('content', 'output_text'):
            if key in value:
                text = _text_from_value(value[key])
                if text:
                    return text
    return ''


def _message_text(row):
    content = _text_from_value(row['content'])
    return content or _text_from_value(row['output'])


class SavedChatMemory:
    def __init__(self, config):
        settings = config['components']['memory']
        self.database_path = Path(settings['database_path']).resolve()
        self.max_messages = settings.get('max_messages', 5000)
        self.max_results = settings.get('max_results', 3)
        self.max_context_chars = settings.get('max_context_chars', 3000)

    async def search(self, user_id, current_chat_id, query):
        if not user_id:
            return []
        query_terms = _terms(query)
        if not query_terms:
            return []
        try:
            return await asyncio.to_thread(
                self._search,
                user_id,
                current_chat_id,
                query_terms,
            )
        except sqlite3.Error:
            log.exception('saved-chat memory lookup failed')
            return []

    def _search(self, user_id, current_chat_id, query_terms):
        uri = self.database_path.as_uri() + '?mode=ro'
        with sqlite3.connect(uri, uri=True, timeout=2) as database:
            database.row_factory = sqlite3.Row
            rows = database.execute(
                '''
                SELECT chat_id, role, content, output, created_at
                FROM chat_message
                WHERE user_id = ?
                  AND (? IS NULL OR chat_id != ?)
                  AND role IN ('user', 'assistant')
                  AND done = 1
                  AND length(COALESCE(content, '')) <= 12000
                  AND length(COALESCE(output, '')) <= 12000
                ORDER BY created_at DESC
                LIMIT ?
                ''',
                (user_id, current_chat_id, current_chat_id, self.max_messages),
            ).fetchall()

        messages_by_chat = defaultdict(list)
        for row in rows:
            text = _message_text(row).strip()
            messages_by_chat[row['chat_id']].append({
                'role': row['role'],
                'text': text[:4000],
                'created_at': row['created_at'] or 0,
            })

        documents = []
        for messages in messages_by_chat.values():
            messages.sort(
                key=lambda item: (
                    item['created_at'],
                    0 if item['role'] == 'user' else 1,
                )
            )
            pending_user = None
            for message in messages:
                if message['role'] == 'user':
                    pending_user = message if message['text'] else None
                elif pending_user:
                    if message['text']:
                        combined = pending_user['text'] + '\n' + message['text']
                        documents.append({
                            'user_text': pending_user['text'],
                            'assistant_text': message['text'],
                            'terms': Counter(_terms(combined)),
                            'created_at': pending_user['created_at'],
                        })
                    pending_user = None

        if not documents:
            return []

        document_frequency = Counter(
            term
            for document in documents
            for term in document['terms']
        )
        average_length = sum(sum(doc['terms'].values()) for doc in documents) / len(documents)
        scored = []
        for document in documents:
            length = sum(document['terms'].values())
            score = 0.0
            for term in query_terms:
                frequency = document['terms'].get(term, 0)
                if not frequency:
                    continue
                frequency_in_docs = document_frequency[term]
                inverse_frequency = math.log(
                    1 + (len(documents) - frequency_in_docs + 0.5) / (frequency_in_docs + 0.5)
                )
                denominator = frequency + 1.2 * (0.25 + 0.75 * length / max(average_length, 1))
                score += inverse_frequency * frequency * 2.2 / denominator
            if score:
                scored.append((score, document))

        scored.sort(key=lambda result: (result[0], result[1]['created_at']), reverse=True)
        memories = []
        remaining_chars = self.max_context_chars
        for _, document in scored[:self.max_results]:
            excerpt = (
                'Student: ' + document['user_text'][:1000]
                + '\nTutor: ' + document['assistant_text'][:1200]
            ).strip()
            excerpt = excerpt[:remaining_chars]
            if excerpt:
                memories.append(excerpt)
                remaining_chars -= len(excerpt)
            if remaining_chars <= 0:
                break
        return memories


def build(config, parts):
    return SavedChatMemory(config)
