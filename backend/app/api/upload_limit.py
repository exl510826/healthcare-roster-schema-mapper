from fastapi import HTTPException
from fastapi.responses import JSONResponse


def limit_upload_body(app, max_bytes: int):
    """Functional ASGI middleware bounds multipart overhead and streamed request bodies."""

    async def limited(scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != "/api/files":
            return await app(scope, receive, send)
        limit = max_bytes + 65536
        headers = dict(scope["headers"])
        try:
            declared = int(headers.get(b"content-length", b"0"))
        except ValueError:
            declared = 0
        if declared > limit:
            return await JSONResponse(
                status_code=413,
                content={
                    "detail": "File exceeds the configured upload size limit. Use a smaller file."
                },
            )(scope, receive, send)
        consumed = 0

        async def bounded_receive():
            nonlocal consumed
            message = await receive()
            consumed += len(message.get("body", b""))
            if consumed > limit:
                raise HTTPException(413, "Upload exceeds the configured size limit.")
            return message

        await app(scope, bounded_receive, send)

    return limited
