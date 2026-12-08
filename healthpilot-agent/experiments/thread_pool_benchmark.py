
import asyncio
import time
import threading

import httpx

from anyio import to_thread
from fastapi import FastAPI
from contextlib import asynccontextmanager


# ==========================================
# 1. 实验参数
# ==========================================

# 同时发起的请求总数
TOTAL_REQUESTS = 100

# 模拟每次模型请求的等待时间（秒）
REQUEST_DURATION = 2


# ==========================================
# 2. 创建独立的实验应用
# ==========================================

def create_benchmark_app(tokens: int):

    # 当前正在执行的请求数量
    active_requests = 0

    # 实际达到的最大并发数量
    peak_requests = 0

    # 线程锁
    # 防止多个线程同时修改统计变量
    counter_lock = threading.Lock()

    # ======================================
    # FastAPI 生命周期
    # ======================================

    @asynccontextmanager
    async def lifespan(app: FastAPI):

        # 获取 AnyIO 默认线程池容量限制器
        limiter = (
            to_thread.current_default_thread_limiter()
        )

        # 保存原始线程池容量
        original_tokens = limiter.total_tokens

        # 设置本次实验的线程池容量
        limiter.total_tokens = tokens

        try:

            yield

        finally:

            # 实验结束后恢复原始容量
            limiter.total_tokens = original_tokens

    # 创建独立的 FastAPI 实例
    app = FastAPI(
        lifespan=lifespan
    )

    # ======================================
    # 模拟同步业务接口
    # ======================================

    @app.get("/simulate")
    def simulate():

        nonlocal active_requests
        nonlocal peak_requests

        # 请求进入工作线程
        with counter_lock:

            active_requests += 1

            # 更新历史最大并发数量
            peak_requests = max(
                peak_requests,
                active_requests,
            )

        try:

            # 模拟等待 DeepSeek 等远程模型返回
            # 当前工作线程会被占用2秒
            time.sleep(REQUEST_DURATION)

            return {
                "status": "ok"
            }

        finally:

            # 请求结束，释放当前执行名额
            with counter_lock:

                active_requests -= 1

    # ======================================
    # 获取并发统计数据
    # ======================================

    @app.get("/statistics")
    async def statistics():

        with counter_lock:

            return {
                "peak_requests": peak_requests,
                "active_requests": active_requests,
            }

    return app


# ==========================================
# 3. 执行单次并发实验
# ==========================================

async def benchmark(tokens: int):

    # 创建指定线程池容量的实验应用
    app = create_benchmark_app(tokens)

    # ASGITransport 不会自动执行生命周期
    # 因此需要手动进入 lifespan
    async with app.router.lifespan_context(app):

        # 在进程内部直接访问 FastAPI
        # 不需要启动真实 HTTP 服务器
        transport = httpx.ASGITransport(
            app=app
        )

        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://benchmark",
        ) as client:

            # 记录实验开始时间
            start = time.perf_counter()

            # ==============================
            # 同时发起100个请求
            # ==============================

            responses = await asyncio.gather(
                *[
                    client.get("/simulate")
                    for _ in range(TOTAL_REQUESTS)
                ]
            )

            # 计算所有请求完成的总耗时
            elapsed = (
                time.perf_counter() - start
            )

            # 统计成功请求数量
            success = sum(
                response.status_code == 200
                for response in responses
            )

            # 获取服务端实际并发统计
            statistics = (
                await client.get("/statistics")
            ).json()

            # ==============================
            # 输出实验结果
            # ==============================

            print("\n" + "=" * 50)

            print(f"配置线程池容量：{tokens}")

            print(f"总请求数量：{TOTAL_REQUESTS}")

            print(f"成功请求数量：{success}")

            print(
                f"失败请求数量："
                f"{TOTAL_REQUESTS - success}"
            )

            print(
                f"实际最大并发："
                f"{statistics['peak_requests']}"
            )

            print(
                f"剩余执行请求："
                f"{statistics['active_requests']}"
            )

            print(f"总耗时：{elapsed:.2f}s")

            print(
                f"平均吞吐量："
                f"{success / elapsed:.2f} req/s"
            )

            print("=" * 50)


# ==========================================
# 4. 对比不同线程池容量
# ==========================================

async def main():

    print("FastAPI 线程池并发基准实验")

    # 分别测试三种线程池容量
    for tokens in [20, 40, 100]:

        await benchmark(tokens)


# ==========================================
# 5. 程序入口
# ==========================================

if __name__ == "__main__":

    asyncio.run(main())
