import os
import logging
import asyncio
from fastapi import FastAPI
from pydantic import BaseModel
from agent import solve_task

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Tripletex AI Agent")


class FileAttachment(BaseModel):
    filename: str
    content_base64: str
    mime_type: str


class TripletexCredentials(BaseModel):
    base_url: str
    session_token: str


class SolveRequest(BaseModel):
    prompt: str
    files: list[FileAttachment] = []
    tripletex_credentials: TripletexCredentials


class SolveResponse(BaseModel):
    status: str


@app.get("/")
def root():
    return {"service": "tripletex-agent", "status": "ready"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/solve", response_model=SolveResponse)
async def solve(request: SolveRequest):
    logger.info(f"Received task: {request.prompt[:200]}...")
    logger.info(f"Base URL: {request.tripletex_credentials.base_url}")
    logger.info(f"Files attached: {len(request.files)}")
    try:
        await asyncio.to_thread(
            solve_task,
            request.prompt,
            request.files,
            request.tripletex_credentials,
        )
    except Exception as e:
        logger.error(f"Agent error: {e}", exc_info=True)
    return SolveResponse(status="completed")


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)
