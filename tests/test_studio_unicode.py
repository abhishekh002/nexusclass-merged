import io
from contextlib import redirect_stdout
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from google.adk.events import Event
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.ai import agent


class FixtureRunner:
    app_name = "studio_test"

    def __init__(self):
        self.session_service = InMemorySessionService()
        self.requests = []

    async def run_async(self, *, user_id, session_id, new_message):
        self.requests.append((user_id, session_id, new_message.parts[0].text))
        yield Event(
            author="tutor",
            content=types.Content(role="model", parts=[
                types.Part(text="Hidden reasoning fixture", thought=True),
                types.Part(text="Study tip \U0001f31f"),
            ]),
        )


class StudioUnicodeTests(IsolatedAsyncioTestCase):
    async def test_emoji_reply_survives_legacy_windows_stdout(self):
        runner = FixtureRunner()
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with (
            patch.object(agent, "_get_runner", return_value=runner),
            patch.object(agent, "_compress_tutor_messages", side_effect=lambda messages: messages),
            patch.object(agent, "search_study_context", return_value=""),
            redirect_stdout(stdout),
        ):
            reply = await agent.ask_nexusclass_ai_async("Explain \U0001f31f")
            await agent.ask_nexusclass_ai_async("Explain the next example.")

        self.assertEqual(reply, "Study tip \U0001f31f")
        self.assertEqual(stdout.buffer.getvalue(), b"")
        self.assertNotEqual(runner.requests[0][1], runner.requests[1][1])
        for user_id, session_id, _ in runner.requests:
            self.assertIsNone(await runner.session_service.get_session(
                app_name=runner.app_name, user_id=user_id, session_id=session_id,
            ))
