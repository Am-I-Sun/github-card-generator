"""
main.py — FastAPI backend for the GitHub Dev Card Generator.

Exposes:
  - GET  /health          — Cloud Run health check
  - POST /generate        — runs the ADK Agent (github_card_agent) and returns card details
  - GET  /card/{username} — serves the saved HTML card
"""
from __future__ import annotations

import logging
import os
import pathlib
from dotenv import load_dotenv

# Load environment variables from backend/.env
dotenv_path = pathlib.Path(__file__).parent / ".env"
load_dotenv(dotenv_path=dotenv_path)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.memory import InMemoryMemoryService
from google.genai import types as genai_types
from pydantic import BaseModel, Field

from agent import get_agent_with_tools

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Static Directory
# ---------------------------------------------------------------------------
STATIC_DIR = pathlib.Path(__file__).parent / "static" / "cards"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# FastAPI setup
# ---------------------------------------------------------------------------
app = FastAPI(
    title="GitHub Dev Card Generator API",
    description="Generates themed developer cards via a Google ADK Agent.",
    version="1.0.0",
)

# Enable CORS for all origins so the frontend can query the API easily
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,  # Must be False when allow_origins is ["*"]
    allow_methods=["*"],
    allow_headers=["*"],
)

# Schemas
# ---------------------------------------------------------------------------
class GenerateRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=39, description="GitHub username")

class GenerateResponse(BaseModel):
    card_url: str = Field(..., description="Relative URL to view the card")
    html: str = Field(..., description="The complete generated card HTML content")

#-------------------------------------------------------------------

# ---------------------------------------------------------------------------
# ADK Services & Runner
# ---------------------------------------------------------------------------
session_service = InMemorySessionService()
memory_service = InMemoryMemoryService()

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health", tags=["ops"])
async def health_check():
    """Liveness probe for Cloud Run."""
    return {"status": "ok", "service": "github-dev-card-api"}


@app.post("/generate", response_model=GenerateResponse, tags=["card"])
async def generate_card(request: GenerateRequest):
    agent = get_agent_with_tools()
    runner = Runner(
        agent=agent,
        app_name="github_dev_card",
        session_service=session_service,
        memory_service=memory_service,
    )

    username = request.username.strip()
    logger.info("Generate requested for: %s", username)

    # 1. Clean the username for a safe identifier
    safe_name = "".join(c for c in username if c.isalnum() or c in "-_")
    if not safe_name:
        raise HTTPException(status_code=400, detail="Invalid username character set.")

    session_id = f"session-{safe_name}"
    user_id = "web-user"

    # 2. Create or reuse the session
    existing_session = await session_service.get_session(
        app_name="github_dev_card",
        user_id=user_id,
        session_id=session_id,
    )
    if not existing_session:
        logger.info("Creating new session for: %s", username)
        await session_service.create_session(
            app_name="github_dev_card",
            user_id=user_id,
            session_id=session_id,
        )
    else:
        logger.info("Reusing existing session for: %s", username)

    # 3. Build user message
    user_message = genai_types.Content(
        role="user",
        parts=[
            genai_types.Part(
                text=f"Generate a dev card for {username}"
            )
        ],
    )

    # 4. Stream events and execute pipeline
    logger.info("Executing Agent runner stream for: %s", username)
    try:
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=user_message,
        ):
            # Print/log the events in real time to satisfy streaming requirement
            logger.info("Agent Event type: %s", type(event).__name__)
            # Log tool calls so we can see what's happening
            if hasattr(event, 'content') and event.content:
                for part in event.content.parts:
                    if hasattr(part, 'function_call') and part.function_call:
                        logger.info("Tool called: %s", part.function_call.name)
                    if hasattr(part, 'function_response') and part.function_response:
                        logger.info("Tool response: %s", part.function_response.name)
    except Exception as exc:
        logger.exception("ADK Agent run failed for %s", username)
        raise HTTPException(status_code=500, detail=f"Agent failed: {exc}") from exc

    # 5. Read the generated HTML from the file saved by save_card
    card_file = STATIC_DIR / f"{safe_name}.html"
    logger.info("Looking for card at: %s", card_file)
    logger.info("Files in static/cards: %s", list(STATIC_DIR.iterdir()))
    logger.info("Agent events completed")
    
    if not card_file.exists():
        logger.error("Expected saved card file not found: %s", card_file)
        raise HTTPException(
            status_code=500,
            detail="Agent finished executing but the card HTML was not found. Check if the profile is private/valid.",
        )

    try:
        html_content = card_file.read_text(encoding="utf-8")
    except Exception as exc:
        logger.exception("Failed to read saved HTML card for: %s", safe_name)
        raise HTTPException(status_code=500, detail="Failed to read the generated card.") from exc

    card_url = f"/card/{safe_name}"
    logger.info("Card successfully generated and saved for %s!", safe_name)

    return GenerateResponse(card_url=card_url, html=html_content)


@app.get("/card/{username}", response_class=HTMLResponse, tags=["card"])
async def serve_card(username: str):
    """Serve a saved developer card HTML directly."""
    safe_name = "".join(c for c in username if c.isalnum() or c in "-_")
    card_file = STATIC_DIR / f"{safe_name}.html"
    
    if not card_file.exists():
        raise HTTPException(status_code=404, detail="Developer card not found. Try generating it first!")

    try:
        html_content = card_file.read_text(encoding="utf-8")
    except Exception as exc:
        logger.exception("Error reading card file for %s", safe_name)
        raise HTTPException(status_code=500, detail="Could not read the developer card file.") from exc

    return HTMLResponse(content=html_content)

# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8080")),
        reload=os.getenv("ENV", "production") == "development",
    )
