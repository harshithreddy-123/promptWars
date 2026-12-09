import time
from collections import defaultdict
from threading import Lock

from fastapi import Request
from fastapi.responses import JSONResponse


class RateLimitMiddleware:
    def __init__(self, app, redis_url: str = ""):
        self.app = app
        self.redis_url = redis_url
        self._redis = None
        self._counts: dict[tuple[str, str, int], int] = defaultdict(int)
        self._lock = Lock()

    @staticmethod
    def limit(path: str, method: str = "GET") -> tuple[int, int]:
        if path.startswith("/api/demo/"):
            return 3, 60
        if path in {"/api/auth/login", "/api/auth/register", "/api/auth/refresh", "/api/auth/google"}:
            return 8, 60
        if path == "/api/items" and method == "POST":
            return 20, 60
        if path.endswith("/image") or path.endswith("/verify") or path.endswith("/verification-answers"):
            return 12, 60
        return 120, 60

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive=receive)
        ip = request.client.host if request.client else "unknown"
        count_limit, period = self.limit(request.url.path, request.method)
        bucket = int(time.time() // period)
        if request.url.path.startswith("/api/demo/"):
            scope_name = f"demo:{request.url.path}"
        elif request.url.path.startswith("/api/auth/"):
            scope_name = "auth"
        elif request.url.path == "/api/items" and request.method == "POST":
            scope_name = "report_creation"
        elif request.url.path.endswith(("/image", "/verify", "/verification-answers")):
            scope_name = "ai"
        else:
            scope_name = "general"
        key = (ip, scope_name, bucket)
        if self.redis_url:
            try:
                from redis.asyncio import Redis

                if self._redis is None:
                    self._redis = Redis.from_url(self.redis_url, decode_responses=True)
                redis_key = f"casefile:rl:{ip}:{scope_name}:{bucket}"
                count = await self._redis.incr(redis_key)
                if count == 1:
                    await self._redis.expire(redis_key, period)
            except Exception:
                response = JSONResponse(
                    status_code=503,
                    content={"detail": "Rate limit service is unavailable"},
                )
                await response(scope, receive, send)
                return
        else:
            with self._lock:
                count = self._counts[key] + 1
                self._counts[key] = count
                if len(self._counts) > 20000:
                    self._counts = defaultdict(
                        int,
                        {entry: value for entry, value in self._counts.items() if entry[2] >= bucket - 1},
                    )
        if count > count_limit:
            response = JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded; try again shortly"},
                headers={"Retry-After": str(period - int(time.time()) % period)},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def register_rate_limit(app, redis_url: str = "") -> None:
    app.add_middleware(RateLimitMiddleware, redis_url=redis_url)
