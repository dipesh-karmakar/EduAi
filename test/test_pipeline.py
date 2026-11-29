# Description: Tests that the planner's subject is routed to textbook retrieval.
# Author: Dipesh Karmakar <dipesh.karmakar@gmail.com>
# Modifications:
# - 433859a: Added unit tests for the retriever and pipeline.
# - Uncommitted: Added subject-routing and unwanted-image regression coverage.
# - Uncommitted: Added saved-chat context propagation coverage.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

from pipeline import _wants_picture, run


# These fakes isolate subject routing from model and database services.
class FakeLLM:
    async def plan(self, question):
        return {
            'subject': 'physics',
            'wants_picture': False,
            'needs_current_facts': False,
        }

    async def answer(self, question, style, evidence):
        return {'answer': 'Gravity attracts masses.', 'confident': True, 'needs_picture': False}


class FakeRetriever:
    def __init__(self):
        self.args = None

    async def search(self, *args):
        self.args = args
        return []


class FakeMemory:
    def __init__(self):
        self.args = None

    async def search(self, user_id, current_chat_id, query):
        self.args = (user_id, current_chat_id, query)
        return ['Student: Who is CR7?\nTutor: CR7 is Cristiano Ronaldo.']


class FakeContextLLM(FakeLLM):
    def __init__(self):
        self.planning_questions = []
        self.answer_questions = []

    async def plan(self, question):
        self.planning_questions.append(question)
        return await super().plan(question)

    async def answer(self, question, style, evidence):
        self.answer_questions.append(question)
        return await super().answer(question, style, evidence)


class FakeImageQuestionLLM(FakeLLM):
    def __init__(self):
        self.read_request = None
        self.questions = []

    async def read_picture(self, images, text):
        self.read_request = text
        return 'Transcribed text from the image.'

    async def plan(self, question):
        self.questions.append(question)
        return {
            'subject': 'science',
            'wants_picture': True,
            'needs_current_facts': False,
        }

    async def answer(self, question, style, evidence):
        self.questions.append(question)
        return {'answer': 'This picture shows a plant.', 'confident': True, 'needs_picture': True}

    async def with_gpu_released(self, operation):
        return await operation


class FakeBengaliProcessor:
    def __init__(self):
        self.calls = []

    async def enrich(self, images, observations):
        self.calls.append((images, observations))
        return 'Bengali OCR transcript and translation.'


class FakeWebSearch:
    def __init__(self):
        self.calls = []

    async def search(self, question):
        self.calls.append(question)
        return [{'source': 'unrelated', 'text': 'unrelated result'}]


class FakeImageGen:
    def __init__(self):
        self.prompts = []

    async def generate(self, prompt):
        self.prompts.append(prompt)
        return 'generated-image'


class PipelineSubjectRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_passes_planned_subject_to_retriever(self):
        retriever = FakeRetriever()
        parts = {'llm': FakeLLM(), 'retriever': retriever}
        job = {'text': 'Test subject routing for physics', 'images': [], 'level': 'class-9-12'}
        config = {'levels': {'class-9-12': 'Use suitable detail.'}}

        # Run the async pipeline and verify the planner's subject reaches retrieval.
        async for _ in run(job, parts, config):
            pass

        self.assertEqual(
            retriever.args,
            ('Test subject routing for physics', 'class-9-12', 'physics'),
        )

    async def test_passes_recent_history_to_planner_retriever_and_answerer(self):
        llm = FakeContextLLM()
        retriever = FakeRetriever()
        latest_question = 'How many goals did he score?'
        history = ['Student: Who is CR7?', 'Tutor: CR7 is Cristiano Ronaldo.']
        job = {
            'text': latest_question,
            'history': history,
            'images': [],
            'level': 'class-9-12',
        }
        config = {'levels': {'class-9-12': 'Use suitable detail.'}}

        async for _ in run(job, {'llm': llm, 'retriever': retriever}, config):
            pass

        for contextual_question in (
            llm.planning_questions[0],
            retriever.args[0],
            llm.answer_questions[0],
        ):
            self.assertIn('CR7 is Cristiano Ronaldo.', contextual_question)
            self.assertIn(latest_question, contextual_question)

    async def test_includes_private_saved_chat_context_and_excludes_active_chat(self):
        llm = FakeContextLLM()
        retriever = FakeRetriever()
        memory = FakeMemory()
        latest_question = 'How many goals did he score?'
        history = ['Student: Who is CR7?']
        job = {
            'text': latest_question,
            'history': history,
            'images': [],
            'level': 'class-9-12',
            'user_id': 'user-123',
            'chat_id': 'current-chat',
        }
        config = {'levels': {'class-9-12': 'Use suitable detail.'}}

        async for _ in run(job, {'llm': llm, 'retriever': retriever, 'memory': memory}, config):
            pass

        self.assertEqual(memory.args, (
            'user-123',
            'current-chat',
            'Student: Who is CR7?\nHow many goals did he score?',
        ))
        self.assertIn('Related saved-chat context', llm.planning_questions[0])
        self.assertIn('Cristiano Ronaldo', retriever.args[0])


class PipelineUploadedImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_preserves_student_request_with_transcribed_image_content(self):
        llm = FakeImageQuestionLLM()
        request = 'Explain every line of this poem.'
        job = {'text': request, 'images': ['uploaded-image'], 'level': 'class-4-5'}
        config = {'levels': {'class-4-5': 'Use simple words.'}}

        async for _ in run(job, {'llm': llm}, config):
            pass

        self.assertEqual(llm.read_request, request)
        self.assertEqual(len(llm.questions), 2)
        for question in llm.questions:
            self.assertIn(request, question)
            self.assertIn('Transcribed text from the image.', question)

    async def test_runs_bengali_ocr_before_planning_and_answering(self):
        llm = FakeImageQuestionLLM()
        bengali = FakeBengaliProcessor()
        images = ['uploaded-image']
        job = {'text': 'Explain every line.', 'images': images, 'level': 'class-4-5'}
        config = {'levels': {'class-4-5': 'Use simple words.'}}

        async for _ in run(job, {'llm': llm, 'bengali': bengali}, config):
            pass

        self.assertEqual(bengali.calls, [(images, 'Transcribed text from the image.')])
        for question in llm.questions:
            self.assertIn('Bengali OCR transcript and translation.', question)

    async def test_does_not_web_search_uncertain_image_analysis(self):
        websearch = FakeWebSearch()
        llm = FakeImageQuestionLLM()
        llm.answer = async_uncertain_answer
        job = {'text': 'Explain this picture.', 'images': ['uploaded-image'], 'level': 'class-4-5'}
        config = {'levels': {'class-4-5': 'Use simple words.'}}

        events = [event async for event in run(job, {'llm': llm, 'websearch': websearch}, config)]

        self.assertEqual(websearch.calls, [])
        self.assertFalse(any('Searching the web' in value for kind, value in events if kind == 'status'))

    async def test_explaining_uploaded_image_does_not_generate_another_image(self):
        imagegen = FakeImageGen()
        job = {'text': 'Explain this picture', 'images': ['uploaded-image'], 'level': 'class-9-12'}
        parts = {'llm': FakeImageQuestionLLM(), 'imagegen': imagegen}
        config = {'levels': {'class-9-12': 'Use suitable detail.'}}

        events = [event async for event in run(job, parts, config)]

        self.assertEqual(imagegen.prompts, [])
        self.assertFalse(any(value == 'Drawing a picture...' for kind, value in events if kind == 'status'))


async def async_uncertain_answer(question, style, evidence):
    return {'answer': 'I am unsure.', 'confident': False, 'needs_picture': False}


class PictureGenerationDecisionTests(unittest.TestCase):
    def test_uploaded_image_does_not_trigger_a_supplementary_image(self):
        job = {'text': 'Explain this picture', 'images': ['uploaded-image']}

        self.assertFalse(_wants_picture(job))

    def test_explicit_no_image_instruction_overrides_model_flags(self):
        prompts = (
            'Please do not generate any image.',
            "I don't want a picture.",
            'No images, please.',
            'I asked not to generate any image.',
            'Without generating an image, explain the answer.',
        )
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                job = {'text': prompt, 'images': []}
                self.assertFalse(_wants_picture(job))

    def test_uploaded_image_can_still_request_a_new_diagram(self):
        job = {'text': 'Draw a diagram to explain this problem.', 'images': ['uploaded-image']}

        self.assertTrue(_wants_picture(job))

    def test_text_only_model_flags_do_not_trigger_unsolicited_picture(self):
        job = {'text': 'Explain photosynthesis', 'images': []}

        self.assertFalse(_wants_picture(job))

    def test_explicit_text_only_picture_request_triggers_generation(self):
        job = {'text': 'Please draw a diagram of photosynthesis.', 'images': []}

        self.assertTrue(_wants_picture(job))


if __name__ == '__main__':
    unittest.main()
