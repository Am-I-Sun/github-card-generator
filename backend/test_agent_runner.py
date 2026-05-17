import asyncio
from dotenv import load_dotenv
import pathlib

# Load dotenv
dotenv_path = pathlib.Path(__file__).parent / ".env"
load_dotenv(dotenv_path=dotenv_path)

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.memory import InMemoryMemoryService
from google.genai import types as genai_types
from agent import github_card_agent

async def main():
    session_service = InMemorySessionService()
    memory_service = InMemoryMemoryService()
    runner = Runner(
        agent=github_card_agent,
        app_name="github_dev_card",
        session_service=session_service,
        memory_service=memory_service,
    )
    
    await session_service.create_session(
        app_name="github_dev_card",
        user_id="web-user",
        session_id="test-session",
    )
    
    user_message = genai_types.Content(
        role="user",
        parts=[
            genai_types.Part(
                text="Generate a dev card for torvalds"
            )
        ],
    )
    
    try:
        async for event in runner.run_async(
            user_id="web-user",
            session_id="test-session",
            new_message=user_message,
        ):
            print(f"Event: {event}")
    except Exception as e:
        print(f"Exception: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
