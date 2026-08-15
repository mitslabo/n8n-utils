"""A multipart/form-data parser using python-multipart's low-level MultipartParser.

n8n sends the actual payload inside one field named "form-data", but that
field's Content-Type only says multipart/form-data and does not include the
nested boundary. Therefore, detect the boundary from the payload prefix and
parse it; all other outer fields are ignored. Inner parts are classified as
text or binary based on Content-Type rather than filename presence.
"""
from __future__ import annotations
import json
from tempfile import SpooledTemporaryFile
from fastapi import HTTPException, Request
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.datastructures import FormData, Headers, UploadFile
_TEXT_TYPES = (None, b"", b"application/json", b"application/xml", b"application/x-www-form-urlencoded")


def _is_text(main_type: bytes | None) -> bool:
    return main_type in _TEXT_TYPES or (main_type is not None and main_type.startswith(b"text/"))
def _decode(value: bytes, charset: str) -> str:
    try:
        return value.decode(charset)
    except (UnicodeDecodeError, LookupError):
        return value.decode("latin-1")
def _sniff_boundary(body: bytes) -> bytes:
    """Extract the boundary from the first multipart delimiter line."""
    candidate = body.lstrip(b"\xef\xbb\xbf\r\n \t")
    if not candidate.startswith(b"--"):
        raise HTTPException(400, 'Could not detect the boundary inside the "form-data" field')
    line_end = candidate.find(b"\n")
    boundary = candidate[2:line_end].rstrip(b"\r") if line_end >= 0 else b""
    if not boundary or b"\r" in boundary or b"\n" in boundary:
        raise HTTPException(400, 'Could not detect the boundary inside the "form-data" field')
    return boundary


def _outer_boundary(body: bytes) -> bytes:
    """Read the actual outer delimiter instead of trusting a mismatched header."""
    return _sniff_boundary(body)


def _extract_form_data_field(boundary: bytes) -> tuple[MultipartParser, bytearray]:
    """Extract the raw data for the field named "form-data"."""
    hname, hvalue, part_headers = bytearray(), bytearray(), {}
    state, data = {"is_target": False}, bytearray()

    def on_headers_finished() -> None:
        _, options = parse_options_header(part_headers.get(b"content-disposition"))
        state["is_target"] = options.get(b"name") == b"form-data"

    parser = MultipartParser(boundary, callbacks={
        "on_part_begin": lambda: (part_headers.clear(), state.update(is_target=False)),
        "on_header_field": lambda d, s, e: hname.extend(d[s:e]),
        "on_header_value": lambda d, s, e: hvalue.extend(d[s:e]),
        "on_header_end": lambda: (part_headers.update({bytes(hname).lower(): bytes(hvalue)}), hname.clear(), hvalue.clear()),
        "on_headers_finished": on_headers_finished,
        "on_part_data": lambda d, s, e: data.extend(d[s:e]) if state["is_target"] else None,
        "on_end": lambda: None,
    })
    return parser, data


async def parse_multipart(request: Request) -> FormData:
    """Parse the "form-data" field using the boundary embedded in its payload."""
    content_type, params = parse_options_header(request.headers.get("Content-Type"))
    if content_type != b"multipart/form-data" or b"boundary" not in params:
        raise HTTPException(400, "Content-Type must be multipart/form-data with a boundary")

    raw_body = await request.body()
    outer_parser, form_data_bytes = _extract_form_data_field(_outer_boundary(raw_body))
    outer_parser.write(raw_body)
    outer_parser.finalize()
    if not form_data_bytes:
        raise HTTPException(400, 'multipart/form-data must contain a "form-data" field')

    body = bytes(form_data_bytes).lstrip(b"\xef\xbb\xbf\r\n \t")
    boundary = _sniff_boundary(body)
    items: list[tuple[str, object]] = []
    hname, hvalue, part_headers = bytearray(), bytearray(), {}
    data, part, pending = bytearray(), {}, []

    def on_headers_finished() -> None:
        _, options = parse_options_header(part_headers.get(b"content-disposition"))
        try:
            part["name"] = _decode(options[b"name"], "utf-8")
        except KeyError:
            raise HTTPException(400, 'Content-Disposition must have a "name"')
        main_type = parse_options_header(part_headers.get(b"content-type"))[0] or None
        part["main_type"] = main_type
        if b"filename" in options or not _is_text(main_type):
            filename = _decode(options[b"filename"], "utf-8") if b"filename" in options else part["name"]
            file = SpooledTemporaryFile(max_size=1024 * 1024)
            part["file"] = UploadFile(file=file, size=0, filename=filename, headers=Headers(raw=list(part_headers.items())))
    def on_part_data(d: bytes, s: int, e: int) -> None:
        if part.get("file") is None:
            data.extend(d[s:e])
        else:
            pending.append((part["file"], bytes(d[s:e])))
    def on_part_end() -> None:
        if part.get("file") is not None:
            items.append((part["name"], part["file"]))
            return
        text = _decode(bytes(data), "utf-8")
        if part.get("main_type") == b"application/json":
            try:
                text = json.loads(text)
            except ValueError:
                pass
        items.append((part["name"], text))

    parser = MultipartParser(boundary, callbacks={
        "on_part_begin": lambda: (part_headers.clear(), data.clear(), part.clear()),
        "on_header_field": lambda d, s, e: hname.extend(d[s:e]),
        "on_header_value": lambda d, s, e: hvalue.extend(d[s:e]),
        "on_header_end": lambda: (part_headers.update({bytes(hname).lower(): bytes(hvalue)}), hname.clear(), hvalue.clear()),
        "on_headers_finished": on_headers_finished,
        "on_part_data": on_part_data,
        "on_part_end": on_part_end,
        "on_end": lambda: None,
    })
    parser.write(body)
    parser.finalize()
    for file, chunk in pending:
        await file.write(chunk)
    for _, value in items:
        if isinstance(value, UploadFile):
            await value.seek(0)
    return FormData(items)

