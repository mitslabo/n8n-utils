"""Entry point for the n8n-utils API server.

Implement each tool as an APIRouter in tools/<tool_name>/router.py and
register it here with include_router.
Naming rules:
- Use snake_case for directories and modules, and kebab-case for URL prefixes
    (for example, tools/form_parser -> /form-parser).
- Use the "<tool_name>_<action>" format for route names to avoid collisions.
- Isolate each tool's temporary files under uploads/<tool-name>/.
"""

import shutil
from contextlib import asynccontextmanager

from fastapi import FastAPI

from tools.form_parser.router import UPLOAD_DIR as FORM_PARSER_UPLOAD_DIR
from tools.form_parser.router import router as form_parser_router

# Upload directories to create at startup and remove at shutdown.
_TOOL_UPLOAD_DIRS = [FORM_PARSER_UPLOAD_DIR]


@asynccontextmanager
async def lifespan(app: FastAPI):
    for upload_dir in _TOOL_UPLOAD_DIRS:
        upload_dir.mkdir(parents=True, exist_ok=True)
    yield
    # Remove files that were not downloaded during the server lifetime.
    for upload_dir in _TOOL_UPLOAD_DIRS:
        shutil.rmtree(upload_dir, ignore_errors=True)


app = FastAPI(title="n8n-utils", lifespan=lifespan)

app.include_router(form_parser_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)

