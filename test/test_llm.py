# Description: Tests inference settings for complete tutor explanations.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - Uncommitted: Added answer completeness tuning coverage.

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

from components.llm import ANSWER_MAX_TOKENS, LLM


class LLMAnswerTuningTests(unittest.IsolatedAsyncioTestCase):
    async def test_answer_budget_and_prompt_allow_complete_explanations(self):
        llm = LLM.__new__(LLM)
        llm.ask_json = AsyncMock(return_value={'answer': 'Complete answer.', 'confident': True})

        await llm.answer(
            'Explain each step and include an example.',
            'Use clear language.',
            [],
        )

        args, kwargs = llm.ask_json.await_args
        self.assertEqual(kwargs['max_tokens'], ANSWER_MAX_TOKENS)
        self.assertIn('every requested question, subpart, step, and example', args[0])


if __name__ == '__main__':
    unittest.main()
