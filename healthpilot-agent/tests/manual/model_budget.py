"""只供独立联调进程使用。同步模型生成和实际发送（含重试）分别设上限。"""
from threading import Lock

import httpx

try:
    import httpx2
except ImportError:
    httpx2 = None


class ModelBudget:
    def __init__(self, limit: int | None):
        self.limit = limit
        self._lock = Lock()
        self._generations = 0
        self._requests = 0

    def generation(self):
        with self._lock:
            if self.limit is not None and self._generations >= self.limit:
                raise RuntimeError("model generation budget")
            self._generations += 1

    def install(self, record, paths):
        def count(send):
            def counted(client, request, *args, **kwargs):
                if request.url.host == "api.deepseek.com":
                    with self._lock:
                        if self.limit is not None and self._requests >= self.limit:
                            raise RuntimeError("model request budget")
                        self._requests += 1
                    record("deepseek")
                elif request.url.path in paths:
                    record(paths[request.url.path])
                return send(client, request, *args, **kwargs)
            return counted

        clients = {httpx.Client}
        if httpx2 is not None:
            clients.add(httpx2.Client)
        for client in clients:
            client.send = count(client.send)
