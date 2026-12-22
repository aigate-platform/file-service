import httpx


class OCRServiceError(Exception):
    pass


class OCRTimeoutError(OCRServiceError):
    pass


class OCRClient:
    """HTTP client for POST /internal/v1/ocr/recognize (M06)."""

    def __init__(self, base_url: str, token: str, timeout: float = 30.0, transport=None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.transport = transport

    async def recognize(
        self,
        image_bytes: bytes,
        filename: str,
        content_type: str = "image/png",
        trace_id: str | None = None,
    ) -> str:
        headers = {"Authorization": f"Bearer {self.token}"}
        if trace_id:
            headers["X-Trace-Id"] = trace_id

        files = {"file": (filename, image_bytes, content_type)}

        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=self.transport,
                follow_redirects=False,
            ) as client:
                response = await client.post(
                    "/internal/v1/ocr/recognize",
                    headers=headers,
                    files=files,
                )
        except httpx.TimeoutException as exc:
            raise OCRTimeoutError(f"OCR timeout for {filename}") from exc
        except httpx.HTTPError as exc:
            raise OCRServiceError(f"OCR network error for {filename}") from exc

        if response.status_code != 200:
            raise OCRServiceError(f"OCR HTTP {response.status_code} for {filename}")

        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("text"), str):
            raise OCRServiceError(f"Invalid OCR payload for {filename}")

        return data["text"]
