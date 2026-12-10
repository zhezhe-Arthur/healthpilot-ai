"""本机现有进程联调：随机测试账号，凭据只存内存；不重启、不打印JWT。

默认无模型调用。--models 额外执行问候及两轮虚构健康咨询。
"""
import argparse
import json
import secrets
import time
from pathlib import Path
from uuid import uuid4, UUID

import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", action="store_true")
    parser.add_argument("--greeting-only", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = {"environment": "existing local processes; no restart", "cases": []}
    destination = Path(args.output)

    def record(name, response, **extra):
        # 不记录完整响应，避免登录凭据或未知业务内容进入报告。
        item = {"name": name, "http_status": response.status_code, **extra}
        report["cases"].append(item)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(item, ensure_ascii=False), flush=True)

    with httpx.Client(timeout=240, trust_env=False) as client:
        java = "http://127.0.0.1:8080"
        python = "http://127.0.0.1:8000"
        path = "/api/v1/agent/chat"
        for base, name in ((java, "java_no_login"), (python, "python_no_jwt")):
            r = client.post(base + path, json={"message": "你好"})
            record(name, r, expected=401)
        r = client.post(python + path, headers={"Authorization": "Bearer invalid-test-token"}, json={"message": "你好"})
        record("python_invalid_jwt", r, expected=401)
        credentials = []
        for label in ("a", "b"):
            email = f"acceptance-{uuid4().hex}-{label}@example.invalid"
            password = secrets.token_urlsafe(24)
            r = client.post(java + "/api/v1/auth/register", json={"email": email, "password": password})
            record("register_" + label, r, expected=201)
            r = client.post(java + "/api/v1/auth/login", json={"email": email, "password": password})
            record("login_" + label, r, expected=200)
            if r.status_code != 200:
                raise RuntimeError("Dedicated test account login failed")
            credentials.append(r.json()["data"]["accessToken"])

        def chat(index, message, thread=None, name="chat"):
            started = time.perf_counter()
            r = client.post(java + path, headers={"Authorization": "Bearer " + credentials[index]},
                json={"message": message, "threadId": thread})
            payload = r.json().get("data") or {}
            content = r.content.decode("utf-8")
            record(name, r, elapsed_seconds=round(time.perf_counter() - started, 3),
                status=payload.get("status"), intent=payload.get("intent"),
                utf8_clean="\ufffd" not in content, thread_matches=thread is None or payload.get("threadId") == thread,
                data_present=payload.get("data") is not None,
                memory_count=len(payload.get("memoryCandidates") or []),
                messages=payload.get("messages", []))
            return payload

        chat(0, "你好", str(uuid4()), "unknown_thread")
        if args.models or args.greeting_only:
            greeting = chat(0, "你好", name="l1_greeting")
            thread = greeting.get("threadId")
            if thread:
                report["uuid4_session"] = UUID(thread).version == 4
                chat(1, "你好", thread, "other_user_thread")
                if args.models:
                    first = chat(0, "虚构测试资料：我是一名成年人，最近晚上总是拖延入睡。请先阅读睡眠 Skill，给我一条规律作息建议。", thread, "l2_health_chat")
                    if first.get("status") == "READY":
                        chat(0, "请结合我上一条说的习惯，解释刚才那条建议的原因。", thread, "multi_turn_health_chat")
        # 撤销本脚本创建的登录会话；测试账号不删除，不修改健康业务数据。
        for index, token in enumerate(credentials):
            r = client.post(java + "/api/v1/auth/logout", headers={"Authorization": "Bearer " + token})
            record(f"logout_{index}", r)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
