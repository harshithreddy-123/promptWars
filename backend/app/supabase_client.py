import logging
from typing import Any
from urllib.parse import quote

import httpx

from .config import SUPABASE_ANON_KEY, SUPABASE_STORAGE_ENABLED, SUPABASE_URL

logger = logging.getLogger(__name__)


class SupabaseError(Exception):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


class SupabaseAuth:
    @property
    def configured(self) -> bool:
        return bool(SUPABASE_URL and SUPABASE_ANON_KEY)

    def _headers(self, token: str | None = None) -> dict[str, str]:
        if not self.configured:
            raise SupabaseError("Supabase authentication is not configured")
        headers = {"apikey": SUPABASE_ANON_KEY, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    @staticmethod
    def _response_json(response: httpx.Response) -> dict[str, Any]:
        try:
            result = response.json()
        except ValueError as exc:
            raise SupabaseError("Supabase authentication service returned an invalid response") from exc
        if not isinstance(result, dict):
            raise SupabaseError("Supabase authentication service returned an invalid response")
        return result

    async def sign_up(self, email: str, password: str) -> dict[str, Any]:
        return await self._post("/auth/v1/signup", {"email": email, "password": password})

    async def sign_in(self, email: str, password: str) -> dict[str, Any]:
        return await self._post(
            "/auth/v1/token?grant_type=password",
            {"email": email, "password": password},
        )

    async def sign_in_with_id_token(self, provider: str, id_token: str) -> dict[str, Any]:
        if provider != "google":
            raise SupabaseError("Unsupported identity provider", 400)
        return await self._post(
            "/auth/v1/token?grant_type=id_token",
            {"provider": provider, "id_token": id_token},
        )

    async def refresh(self, refresh_token: str) -> dict[str, Any]:
        return await self._post(
            "/auth/v1/token?grant_type=refresh_token",
            {"refresh_token": refresh_token},
        )

    async def sign_out(self, access_token: str) -> None:
        if not self.configured:
            raise SupabaseError("Supabase authentication is not configured")
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    f"{SUPABASE_URL.rstrip('/')}/auth/v1/logout",
                    headers=self._headers(access_token),
                )
            if response.status_code not in (200, 204):
                raise SupabaseError("Supabase sign-out failed", 503)
        except httpx.HTTPError as exc:
            logger.exception("Supabase sign-out request failed")
            raise SupabaseError("Supabase authentication service is unavailable") from exc

    async def user(self, access_token: str) -> dict[str, Any]:
        if not self.configured:
            raise SupabaseError("Supabase authentication is not configured")
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(
                    f"{SUPABASE_URL.rstrip('/')}/auth/v1/user",
                    headers=self._headers(access_token),
                )
            if response.status_code != 200:
                status_code = 429 if response.status_code == 429 else 401 if response.status_code in (401, 403) else 503
                raise SupabaseError("Supabase access token is invalid or expired", status_code)
            return self._response_json(response)
        except httpx.HTTPError as exc:
            logger.exception("Supabase user verification failed")
            raise SupabaseError("Supabase authentication service is unavailable") from exc

    async def _post(self, path: str, payload: dict[str, str]) -> dict[str, Any]:
        if not self.configured:
            raise SupabaseError("Supabase authentication is not configured")
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.post(
                    f"{SUPABASE_URL.rstrip('/')}{path}",
                    headers=self._headers(),
                    json=payload,
                )
            if response.status_code >= 400:
                logger.warning("Supabase Auth rejected a request with status %s", response.status_code)
                if response.status_code == 429:
                    status_code = 429
                elif response.status_code >= 500:
                    status_code = 503
                elif path.startswith("/auth/v1/token"):
                    status_code = 401
                else:
                    status_code = 400
                if status_code == 401 and "grant_type=id_token" in path:
                    message = "Google identity token is invalid or expired"
                else:
                    message = "Email or password is incorrect" if status_code == 401 else "Supabase authentication request failed"
                raise SupabaseError(message, status_code)
            return self._response_json(response)
        except httpx.HTTPError as exc:
            logger.exception("Supabase Auth request failed")
            raise SupabaseError("Supabase authentication service is unavailable") from exc


class SupabaseStorage:
    def __init__(self) -> None:
        self.bucket = "item-photos"

    @property
    def configured(self) -> bool:
        return bool(SUPABASE_URL and SUPABASE_ANON_KEY and SUPABASE_STORAGE_ENABLED)

    async def upload_private(
        self,
        access_token: str,
        owner_id: str,
        item_id: str,
        filename: str,
        content_type: str,
        data: bytes,
    ) -> str | None:
        if not self.configured:
            return None
        path = f"{owner_id}/{item_id}/{quote(filename, safe='')}"
        url = f"{SUPABASE_URL.rstrip('/')}/storage/v1/object/{self.bucket}/{path}"
        headers = {
            "apikey": SUPABASE_ANON_KEY,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": content_type,
            "x-upsert": "true",
        }
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(url, headers=headers, content=data)
            if response.status_code not in (200, 201):
                logger.warning("Supabase Storage rejected upload with status %s", response.status_code)
                raise SupabaseError("Private image storage rejected the upload")
            return path
        except httpx.HTTPError as exc:
            logger.exception("Supabase Storage upload failed")
            raise SupabaseError("Private image storage is unavailable") from exc

    async def delete_private(self, access_token: str, path: str) -> None:
        if not self.configured:
            return
        url = f"{SUPABASE_URL.rstrip('/')}/storage/v1/object/{self.bucket}/{path}"
        headers = {"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {access_token}"}
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.delete(url, headers=headers)
            if response.status_code not in (200, 204):
                logger.error("Supabase Storage cleanup failed with status %s", response.status_code)
        except httpx.HTTPError:
            logger.exception("Supabase Storage cleanup request failed")
