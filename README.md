# n8n-utils Multipart/Form-Data Parser

A small FastAPI utility server for parsing multipart/form-data sent by n8n.

## Feature List

- **n8n multipart/form-data parsing**
	- Supports n8n's nested binary data format
	- Expands `application/json` fields as JSON
	- Stores binary fields temporarily and issues download URLs
	- Deletes files after download completion
- Extensible tool-based endpoint and storage structure

## Requirements

- Docker / Docker Compose

For local execution, Python 3.13 or later and [uv](https://docs.astral.sh/uv/) are required.

## Quick Start

```sh
DOWNLOAD_BASE_URL=https://api.example.com docker compose up --build
```

`DOWNLOAD_BASE_URL` is required. The server does not infer the URL from request or proxy headers.

Open the API documentation at <http://localhost:8000/docs>.

To stop the service:

```sh
docker compose down
```

To also remove the Docker volume containing uploaded files:

```sh
docker compose down -v
```

## API

### `POST /form-parser/upload`

Receives multipart/form-data sent by an n8n HTTP Request node.
n8n uses an outer field named `form-data` whose value contains the nested multipart payload. Each inner part is classified by `Content-Type`.

- `application/json`, `text/*`, and similar types: expanded as JSON or text in the response
- `audio/wav` and similar types: stored as files and added to `files` with download metadata
- Binary data without `filename`: uses the field name as the filename

Example response:

```json
{
	"tenantId": "05033882952",
	"sessionId": 162744946,
	"files": [
		{
			"field": "wav",
			"file_id": "<id>",
			"filename": "wav",
			"content_type": "audio/wav",
			"size": 107165038,
			"download_url": "https://api.example.com/form-parser/download/<id>"
		}
	]
}
```

### `GET /form-parser/download/{file_id}`

Downloads an uploaded file. The file and its registry entry are deleted after the response is sent, so each URL can be used only once. Reuse returns `404 Not Found`.

## Local Development

Install dependencies and start the server:

```sh
uv sync
uv run uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

To run a Python script:

```sh
uv run script.py
```

## Project Structure

```text
main.py                         # FastAPI application entry point
tools/form_parser/router.py     # form-parser HTTP endpoints
tools/form_parser/multipart.py  # python-multipart parsing
Dockerfile                      # Production container image
compose.yml                     # Local Docker Compose configuration
```

Implement new tools in `tools/<tool_name>/router.py` and register them in `main.py` with `include_router`. Use `snake_case` for Python module names and `kebab-case` for URL prefixes.

## Security Notes

This server provides no authentication or authorization. Do not expose it directly to the internet; use it on an authenticated network, behind a reverse proxy, or within the same protected network as n8n.

Any client that knows a download URL can retrieve the file. Configure access control and HTTPS at the reverse proxy when needed.

## License

[MIT License](LICENSE)
