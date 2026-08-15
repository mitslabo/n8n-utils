"""HTTP endpoints for the form-parser tool.

- Text fields are returned as JSON; application/json fields are parsed and expanded.
- Binary fields are stored on disk and returned with metadata and a download URL.
- Files are deleted after the download response completes.
"""

import uuid
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.datastructures import URL

from tools.form_parser.multipart import parse_multipart

TOOL_NAME = "form-parser"
UPLOAD_DIR = Path("uploads") / TOOL_NAME

router = APIRouter(prefix=f"/{TOOL_NAME}", tags=[TOOL_NAME])

# file_id -> {"path": Path, "filename": str, "content_type": str, "size": int}
_file_registry: dict[str, dict] = {}
_registry_lock = Lock()


def _cleanup_file(file_id: str) -> None:
    with _registry_lock:
        info = _file_registry.pop(file_id, None)
    if info is not None:
        info["path"].unlink(missing_ok=True)


def _download_url(request: Request, file_id: str) -> str:
    url = URL(str(request.url_for("form_parser_download", file_id=file_id)))
    forwarded_host = request.headers.get("x-forwarded-host")
    forwarded_proto = request.headers.get("x-forwarded-proto")
    if forwarded_host:
        url = url.replace(netloc=forwarded_host.split(",", 1)[0].strip())
    if forwarded_proto:
        url = url.replace(scheme=forwarded_proto.split(",", 1)[0].strip())
    return str(url)


@router.post("/upload", name="form_parser_upload")
async def upload(request: Request):
    form = await parse_multipart(request)

    data: dict = {}
    files_data: list[dict] = []

    for key, value in form.multi_items():
        if isinstance(value, StarletteUploadFile):
            file_id = uuid.uuid4().hex
            dest_path = UPLOAD_DIR / file_id
            content = await value.read()
            dest_path.write_bytes(content)

            info = {
                "path": dest_path,
                "filename": value.filename,
                "content_type": value.content_type,
                "size": len(content),
            }
            with _registry_lock:
                _file_registry[file_id] = info

            files_data.append(
                {
                    "field": key,
                    "file_id": file_id,
                    "filename": value.filename,
                    "content_type": value.content_type,
                    "size": info["size"],
                    "download_url": _download_url(request, file_id),
                }
            )
        elif isinstance(value, dict):
            # Expand fields parsed as application/json at the top level.
            data.update(value)
        else:
            data[key] = value

    return {**data, "files": files_data}


@router.get("/download/{file_id}", name="form_parser_download")
async def download(file_id: str, background_tasks: BackgroundTasks):
    with _registry_lock:
        info = _file_registry.get(file_id)

    if info is None or not info["path"].exists():
        raise HTTPException(status_code=404, detail="File not found or already downloaded")

    background_tasks.add_task(_cleanup_file, file_id)

    return FileResponse(
        path=info["path"],
        filename=info["filename"],
        media_type=info["content_type"] or "application/octet-stream",
        background=background_tasks,
    )
