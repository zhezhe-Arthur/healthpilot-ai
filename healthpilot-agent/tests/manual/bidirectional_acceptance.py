"""仅本机验收。使用独立 Java/FastAPI 进程、测试库、临时密钥和一次性 Redis 前缀。

从 healthpilot-agent 执行，--target 指向隔离 mvn test 的 target。
默认只替换安全模型响应。--live 执行六次画像等请求。
--plans 单独验收候选计划，默认替换模型响应，搭配 --live 仅发送一次真实聊天。
"""
import argparse
import base64
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import select
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from uuid import uuid4, UUID

import httpx
import jwt
import redis
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
HOST = "127.0.0.1"
PROFILE = "/internal/api/v1/health-profile"
GOALS = "/internal/api/v1/health-goals"
CHAT = "/api/v1/agent/chat"
QUERY = "查看我的健康画像"
ENV = os.environ
logging.disable(logging.CRITICAL)


def check(value):
    if not value:
        raise AssertionError("unexpected result")


def agent_worker(port, live, events, plans=False):
    """仅向证据文件写入调用类型、次数和结果类别。"""
    check(ENV["CACHE_KEY_PREFIX"].startswith("healthpilot:test:"))
    check(ENV["JAVA_SERVER_URL"].startswith("http://127.0.0.1:"))
    check(Path(ENV["OUTBOUND_SERVICE_JWT_PRIVATE_KEY_PATH"]).parent == events.parent)
    from app.guardrails import llm_guard
    from app.infrastructure.chat_model import LimitedChatOpenAI
    from app.intent import classifier
    from app.config import settings
    from app.main import app
    import uvicorn

    def record(item):
        with events.open("a", encoding="ascii") as log:
            print(item, file=log)

    guard = llm_guard._call_guard
    from tests.manual.model_budget import ModelBudget
    budget = ModelBudget(16 if plans and live else (None if live else 0))
    classify = classifier._call_intent_model
    generate = LimitedChatOpenAI._generate
    check(settings.cache_key_prefix == ENV["CACHE_KEY_PREFIX"])
    check(settings.java_server_url == ENV["JAVA_SERVER_URL"])
    if live:
        check(bool(settings.deepseek_api_key))

    def counted_intent(*args, **kwargs):
        record("intent")
        return classify(*args, **kwargs)

    if plans:
        from deepagents.backends.filesystem import FilesystemBackend
        from langchain_core.messages import AIMessage, HumanMessage
        from langchain_core.outputs import ChatGeneration, ChatResult
        from tests.shared.plan_fixtures import plan_data
        read = FilesystemBackend.read

        def counted_read(self, file_path, *args, **kwargs):
            result = read(self, file_path, *args, **kwargs)
            if not result.error:
                if str(file_path).endswith("weekly-planning/SKILL.md"):
                    record("weekly_skill")
                else:
                    record("skill_file")
            return result

        FilesystemBackend.read = counted_read

    def counted_generation(self, messages, *args, **kwargs):
        if plans and not live:
            payload = json.loads(next(m.content for m in messages if isinstance(m, HumanMessage)))
            check(payload["mode"] == "MANUAL" and payload["operation"] == "GENERATE")
            check(len(payload["healthGoals"]) == 1)
            record("mock_weekly")
            data = plan_data(payload["weekStartDate"])
            data["items"][0]["title"] = (payload["confirmedProfile"]["sleepSchedule"]
                                         + payload["healthGoals"][0]["title"])
            result = AIMessage(content="", tool_calls=[dict(name="WeeklyPlan", args=data, id="plan")])
            return ChatResult(generations=[ChatGeneration(message=result)])
        if not live:
            raise RuntimeError("offline")
        budget.generation()
        record("model_generate")
        try:
            return generate(self, messages, *args, **kwargs)
        except Exception as exc:
            record("model_error_" + type(exc).__name__)
            raise

    def checked(*args, **kwargs):
        direction = kwargs["direction"]
        if not live:
            record("mock_" + direction)
            return llm_guard.GuardResult(decision="PASS", safety="Safe", categories=[])
        try:
            result = guard(*args, **kwargs)
            record("guard_" + direction + "_" + result.decision)
            return result
        except Exception:
            record("guard_" + direction + "_error")
            raise

    llm_guard._call_guard = checked
    classifier._call_intent_model = counted_intent
    LimitedChatOpenAI._generate = counted_generation
    budget.install(record, {PROFILE: "profile", GOALS: "goals"})
    uvicorn.run(app, host=HOST, port=port, log_config=None, access_log=False)


class Relay(socketserver.ThreadingTCPServer):
    """故障期间仅断开从本测试代理进入的连接，不控制目标服务。"""
    daemon_threads = True

    def __init__(self, port):
        self.blocked = threading.Event()

        class Handler(socketserver.BaseRequestHandler):
            def handle(handler):
                if self.blocked.is_set():
                    return
                with socket.create_connection((HOST, port), timeout=3) as backend:
                    pair = [handler.request, backend]
                    while not self.blocked.is_set():
                        for stream in select.select(pair, [], [], .05)[0]:
                            data = stream.recv(65536)
                            if not data:
                                return
                            (backend if stream is handler.request else handler.request).sendall(data)

        super().__init__((HOST, 0), Handler)
        self.port = self.server_address[1]

    def handle_error(self, request, client_address):
        pass  # 测试主动断开连接

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *args):
        self.blocked.set()
        self.shutdown()
        self.server_close()

    @contextmanager
    def fault(self):
        self.blocked.set()
        try:
            time.sleep(.3)
            yield
        finally:
            self.blocked.clear()


def unused_port():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def new_pair(root, name):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv, pub = root / (name + ".pem"), root / (name + ".pub")
    priv.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    pub.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return key, str(priv), str(pub)


@contextmanager
def process(cmd, env, cwd, url):
    proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        with httpx.Client(trust_env=False, timeout=1) as client:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("worker exited")
                try:
                    if client.get(url).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.35)
            else:
                raise TimeoutError("startup")
        yield
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def java_command(root, target, prefix):
    xml = next((target / "surefire-reports").glob("TEST-*.xml"))
    cp = ET.parse(xml).find(".//property[@name='java.class.path']").attrib["value"]
    classes = target / "classes"
    check((classes / "com/healthpilot/server/HealthPilotServerApplication.class").is_file())
    # 只放入业务类和依赖，排除测试类路径上的 Spring Initializer。
    paths = [str(classes)] + [p for p in cp.split(os.pathsep) if p.lower().endswith(".jar")]
    args = root / "java.args"
    args.write_text('-cp "' + os.pathsep.join(paths).replace("\\", "/") + '"\n', encoding="utf-8")
    return [str(Path(ENV["JAVA_HOME"]) / "bin/java"), "@" + str(args),
            "com.healthpilot.server.HealthPilotServerApplication",
            "--server.address=127.0.0.1", "--service-replay.key-prefix=" + prefix + ":java",
            "--spring.datasource.hikari.connection-timeout=2500",
            "--spring.datasource.hikari.validation-timeout=1000",
            "--spring.datasource.hikari.minimum-idle=1",
            "--spring.data.redis.timeout=2s", "--spring.data.redis.connect-timeout=2s"]


def base_env():
    return {k: v for k, v in ENV.items() if not k.upper().startswith(
        ("SPRING_", "DB_", "TEST_DB_", "SERVICE_JWT_", "DELEGATION_", "INBOUND_", "REDIS_", "JWT_",
         "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "LANGSMITH_", "LANGCHAIN_", "DEEPSEEK_", "AGENT_"))}


class Run:
    def __init__(self, output, live, plans=False):
        self.plans = plans
        self.output = output
        self.live = live
        self.records = []
        self.top = 0
        self.current = "bootstrap"
        self.start = time.monotonic()

    def mark(self, name, **fields):
        self.records.append(dict(case=name, **fields))
        self.save()

    def save(self):
        self.output.write_text(json.dumps({
            "mode": "live" if self.live else "http-mock-guard",
            "topLevelChats": self.top,
            "elapsed": round(time.monotonic() - self.start, 3),
            "records": self.records,
        }, indent=2), encoding="utf-8")

    def run(self, target, web):
        with ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=ROOT / ".pytest_cache")))
            self.events = root / "events.log"
            self.events.touch()
            self.mysql = stack.enter_context(Relay(3306))
            self.redis = stack.enter_context(Relay(6379))
            backend, agent = unused_port(), unused_port()
            check(backend != agent)
            origin, python = f"http://{HOST}:{backend}", f"http://{HOST}:{agent}"
            self.java_key, priv, pub = new_pair(root, "java")
            self.agent_key, pypriv, pypub = new_pair(root, "python")
            self.secret = secrets.token_bytes(64)
            prefix = "healthpilot:test:" + uuid4().hex
            redis_url = f"redis://{HOST}:6379/0"
            db = f"jdbc:mysql://{HOST}:{self.mysql.port}/healthpilot_test_db"
            rc = redis.Redis.from_url(redis_url, socket_timeout=3)
            stack.callback(rc.close)

            def cleanup():
                for key in rc.scan_iter(match=prefix + ":*", count=50):
                    if key.startswith((prefix + ":").encode()):
                        rc.delete(key)
            stack.callback(cleanup)
            check(rc.ping())
            java_env = dict(base_env(), SERVER_PORT=str(backend), DB_URL=db,
                            SPRING_DATASOURCE_URL=db, DB_PASSWORD=ENV["TEST_DB_PASSWORD"],
                            DB_USERNAME=ENV.get("DB_USERNAME", "healthpilot_app"),
                            JWT_SECRET_BASE64=base64.b64encode(self.secret).decode(),
                            LOGIN_GUARD_KEY_BASE64=base64.b64encode(secrets.token_bytes(64)).decode(),
                            REDIS_URL=f"redis://{HOST}:{self.redis.port}/0",
                            SERVICE_JWT_PRIVATE_KEY_PATH=priv, DELEGATION_JWT_PUBLIC_KEY_PATH=pub,
                            INBOUND_SERVICE_JWT_PUBLIC_KEY_PATH=pypub, AGENT_BASE_URL=python)
            self.current = "isolated-java"
            stack.enter_context(process(java_command(root, target, prefix), java_env, root,
                                        origin + "/api/v1/health"))
            py_env = dict(base_env(), SERVICE_JWT_PUBLIC_KEY_PATH=pub,
                          OUTBOUND_SERVICE_JWT_PRIVATE_KEY_PATH=pypriv, CACHE_KEY_PREFIX=prefix,
                          JAVA_SERVER_URL=origin, REDIS_URL=redis_url, PYTHONUTF8="1",
                          GUARD_BASE_URL="http://127.0.0.1:11434", INTENT_BASE_URL="http://127.0.0.1:11434",
                          LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false", LANGCHAIN_TRACING="false")
            if not self.live:
                py_env["DEEPSEEK_API_KEY"] = "disabled-for-tests"
            self.current = "isolated-python"
            cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", str(agent), "--events", str(self.events)]
            if self.plans:
                cmd.append("--plans")
            stack.enter_context(process(cmd + (["--live"] if self.live else []), py_env, ROOT, python + "/health"))
            self.internal_http = stack.enter_context(httpx.Client(base_url=origin, timeout=30, trust_env=False))
            if web:
                self.current = "isolated-vite"
                work = ROOT.parent / "healthpilot-web"
                port = unused_port()
                app_url = f"http://{HOST}:{port}"
                node = shutil.which("node")
                check(node and (work / "dist/index.html").is_file())
                stack.enter_context(process(
                    [node, "node_modules/vite/bin/vite.js", "preview", "--host", HOST,
                     "--port", str(port), "--strictPort"],
                    dict(base_env(), JAVA_PROXY_TARGET=origin), work, app_url + "/"))
                origin = app_url
            self.http = stack.enter_context(httpx.Client(base_url=origin, timeout=200, trust_env=False))
            check(self.http.get("/api/v1/health").status_code == 200)
            self.mark("E01" if not self.live else "health", java=200, agent=200, redis=True, vite=web)
            if not self.live:
                self.current = "validation-redaction"
                now = int(time.time())
                token = jwt.encode(dict(iss="healthpilot-java", aud=["healthpilot-agent"], sub="10086",
                                        iat=now, exp=now+30, jti=str(uuid4()), token_type="service"),
                                   self.java_key, algorithm="RS256")
                with httpx.Client(trust_env=False) as client:
                    response = client.post(python + CHAT, headers={"Authorization": "Bearer " + token},
                                           json={"message": QUERY, "delegation_token": "synthetic-private"})
                check(response.status_code == 422 and "synthetic-private" not in response.text)
                self.mark(self.current, http=422, redacted=True)
            if self.plans:
                self.plan_scenarios()
            else:
                self.scenarios()

    def api(self, method, path, status=200, user=None, **fields):
        headers = {} if user is None else {"Authorization": "Bearer " + user}
        response = self.http.request(method, "/api/v1/" + path, headers=headers, json=fields or None)
        check(response.status_code == status)
        if status == 204:
            return
        body = response.json()
        check(body["code"] == 0)
        return body["data"]

    def register(self, label):
        self.current = label
        account = dict(email="profile-" + uuid4().hex + "@example.invalid", password=secrets.token_urlsafe(20))
        self.api("POST", "auth/register", 201, **account)
        token = self.api("POST", "auth/login", **account)["accessToken"]
        if not self.live:
            self.mark(label, register=201, login=200)
        return token

    def grant(self, token, scope="health-profile:read", *, expired=False):
        identity = jwt.decode(token, self.secret, algorithms=["HS256"], issuer="healthpilot-ai")
        now = int(time.time()) - (240 if expired else 0)
        return jwt.encode(dict(iss="healthpilot-java", aud=["healthpilot-java-delegation"],
                               sub=identity["sub"], sid=identity["sid"], iat=now, exp=now+180,
                               token_type="delegation", delegate="healthpilot-agent",
                               scope=scope, jti=str(uuid4())), self.java_key, algorithm="RS256")

    def service(self, grant, offset=0):
        now = int(time.time()) + offset
        return jwt.encode(dict(iss="healthpilot-agent", aud="healthpilot-java-internal",
                               sub="healthpilot-agent", token_type="service", iat=now, exp=now+30,
                               jti=str(uuid4()), delegation_sha256=hashlib.sha256(grant.encode()).hexdigest()),
                          self.agent_key, algorithm="RS256")

    def internal(self, service, grant, path=PROFILE):
        return self.internal_http.get(path, headers={"Authorization": "Bearer " + service, "X-User-Delegation": grant})

    def expect(self, case, status, grant, service=None, notes=None):
        self.current = case
        response = self.internal(service or self.service(grant), grant)
        entry = {"http": response.status_code}
        check(response.status_code == status)
        if status == 200:
            from app.schemas.health_profile import HealthProfileResponse
            body = response.json()
            data = body["data"]
            check(body["code"] == 0 and "no-store" in response.headers["cache-control"])
            check(type(data["heightCm"]) in (float, int) and "T" in data["createdAt"])
            profile = HealthProfileResponse.model_validate(data)
            check(profile.health_notes == notes and profile.height_cm == 175.5)
            entry.update(dto=True, noStore=True, heightType=type(data["heightCm"]).__name__,
                         localTime=profile.created_at.tzinfo is None)
        else:
            check(response.json().get("data") is None and grant not in response.text)
        self.mark(case, **entry)

    def chat(self, user, message=QUERY, thread=None):
        response = self.http.post(CHAT, headers={"Authorization": "Bearer " + user},
                                  json={"message": message, "threadId": thread})
        check(response.status_code == 200)
        envelope = response.json()
        check(envelope["code"] == 0)
        result = envelope["data"]
        check(UUID(result["threadId"]).version == 4)
        check(thread is None or thread == result["threadId"])
        check("delegation_token" not in response.text and "Bearer " not in response.text)
        if result["status"] != "READY":
            check(result.get("data") is None and not result.get("memoryCandidates"))
        return result

    @staticmethod
    def valid(response, marker):
        return (response["status"] == "READY" and response["intent"] == "QUERY_PROFILE"
                and isinstance(response["data"], str) and marker in response["data"])

    def ask(self, case, user, marker, message=QUERY, thread=None):
        from collections import Counter
        self.current = case
        before = len(self.events.read_text().splitlines())
        self.top += 1
        if self.live:
            check(self.top <= 6)
        start = time.monotonic()
        try:
            result = self.chat(user, message, thread)
            intent = result.get("intent")
            if marker == "missing":
                passed = result["status"] == "REVIEW" and intent == "QUERY_PROFILE" and any(
                    "还没有建立" in text for text in result.get("messages", []))
            elif marker in ("HEALTH_CHAT", "GREETING"):
                passed = result["status"] == "READY" and intent == marker and bool(result["data"])
            else:
                passed = self.valid(result, marker)
            details = dict(http=200, status=result["status"], intent=intent, passed=passed,
                           sameThread=bool(thread and thread == result["threadId"]))
        except Exception as exc:
            result = {}
            details = dict(passed=False, error=type(exc).__name__)
        events = self.events.read_text().splitlines()[before:]
        self.mark(case, **details, calls=dict(Counter(events)), seconds=round(time.monotonic()-start, 3))
        if not self.live:
            check(details["passed"])
        return result.get("threadId")

    def goal_permissions(self, user):
        # 仅针对本脚本创建的测试用户、临时签名密钥和测试端口。
        self.current = "T04"
        profile = self.grant(user)
        goals = self.grant(user, "health-goals:read")
        check(self.internal(self.service(profile), profile, GOALS).status_code == 403)
        check(self.internal(self.service(goals), goals).status_code == 403)
        check(self.internal(user, goals, GOALS).status_code == 401)
        self.mark("T04", wrongScope=[403, 403], accessToken=401)
        other = self.register("other-plan-user")
        self.current = "T05"
        other_grant = self.grant(other,"health-goals:read")
        other_response = self.internal(self.service(other_grant), other_grant, GOALS)
        check(other_response.status_code == 200 and other_response.json()["data"] == [])
        check(self.internal(self.service(goals), other_grant, GOALS).status_code == 401)
        self.mark("T05", isolated=True, mismatched=401)
        self.current = "T06"
        expired = self.grant(user, "health-goals:read", expired=True)
        check(self.internal(self.service(expired), expired, GOALS).status_code == 401)
        self.mark("T06", expiredDelegation=401)
        self.current = "T07"
        service = self.service(goals)
        first = self.internal(service, goals, GOALS)
        check(first.status_code == 200 and len(first.json()["data"]) == 1)
        check("no-store" in first.headers.get("cache-control",""))
        check(self.internal(service, goals, GOALS).status_code == 401)
        self.mark("T07", first=200, replay=401, noStore=True)

    def plan_scenarios(self):
        from collections import Counter
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        user = self.register("register-plan")
        self.current = "empty-plans"
        check(self.api("GET", "health-plans", user=user) == [])
        thread = None

        def ask_plan(case, message, missing=None, expected_title=None):
            nonlocal thread
            self.current = case
            start = time.monotonic()
            before = len(self.events.read_text().splitlines())
            self.top += 1
            check(not self.live or self.top == 1)
            today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
            expected = (today + timedelta(days=7 - today.weekday())).isoformat()
            try:
                result = self.chat(user, message, thread)
            finally:
                calls = Counter(self.events.read_text().splitlines()[before:])
                self.mark(case + "-trace", calls=dict(calls), seconds=round(time.monotonic()-start, 3))
            thread = result["threadId"]
            self.mark(case, status=result["status"], intent=result["intent"], http=200)
            check(result["intent"] == "GENERATE_PLAN" and calls["profile"] == 1)
            check(calls["goals"] == int(missing != "健康画像"))
            if missing:
                check(result["status"] == "REVIEW" and any(missing in m for m in result["messages"]))
                check(not calls["mock_weekly"])
                return
            check(result["status"] == "READY")
            draft = result["data"]
            check(set(draft) == {"weekStartDate", "items"} and draft["weekStartDate"] == expected)
            items = draft["items"]
            check(0 < len(items) <= 40 and len({item["sortOrder"] for item in items}) == len(items))
            check({d for item in items for d in item["scheduledWeekdays"].split(",")} == set("1234567"))
            check(all(i["category"] in {"BODY","DIET","SLEEP","MENTAL","GOAL"}
                      and i["title"].strip() and i["targetQuantity"] > 0 and i["targetUnit"].strip()
                      for i in items))
            if self.live:
                check(0 < calls["model_generate"] <= calls["deepseek"] <= 16
                      and calls["weekly_skill"] > 0 and calls["guard_input_PASS"] == 2
                      and calls["guard_output_PASS"] == 1)
            else:
                check(calls["mock_weekly"] == 1 and calls["mock_input"] == 2 and calls["mock_output"] == 1)
                check(items[0]["title"] == expected_title)
            self.mark(case + "-draft", count=len(items), categories=sorted({i["category"] for i in items}),
                      start=expected, verified=True)

        if not self.live:
            ask_plan("T02", "规划健康计划", "健康画像")
        self.current = "create-profile"
        self.api("POST", "health-profile", 201, user, birthYear=1990, heightCm=175.5, activityLevel="LIGHT",
                 timezone="Asia/Shanghai", sleepSchedule="作息规律", healthNotes="日常习惯是饭后轻松散步，无已知活动限制")
        if not self.live:
            ask_plan("T03", "帮我制定健康计划", "健康目标")
        self.current = "create-goal"
        goal = self.api("POST", "health-goals", 201, user, category="SLEEP", title="保持规律作息")
        check(goal["status"] == "ACTIVE")
        if not self.live:
            self.goal_permissions(user)
        try:
            ask_plan("T01", "规划健康计划", expected_title="作息规律保持规律作息")
            if not self.live:
                self.api("PATCH", "health-profile", user=user, version=0, sleepSchedule="早睡早起")
                ask_plan("T10", "帮我制定下周的健康计划", expected_title="早睡早起保持规律作息")
                self.api("PATCH", "health-goals/" + str(goal["id"]), user=user,
                         version=goal["version"], title="保持起床时间")
                ask_plan("T11-T19", "规划健康计划", expected_title="早睡早起保持起床时间")
        finally:
            check(self.api("GET", "health-plans", user=user) == [])
            self.mark("T20", before=0, after=0)

    def scenarios(self):
        a, b, empty = self.register("E02"), self.register("E03"), self.register("setup-empty")
        first, second, updated = "虚构甲组", "虚构乙组", "虚构更新组"
        for user, label, note in ((a, "E04", first), (b, "E05", second)):
            self.current = label
            data = self.api("POST", "health-profile", 201, user, birthYear=1990, heightCm=175.5,
                            activityLevel="LIGHT", timezone="Asia/Shanghai", healthNotes=note)
            check(data["healthNotes"] == note)
            if not self.live:
                self.mark(label, http=201)
        thread = self.ask("M01" if self.live else "E06", a, first)
        self.ask("M02" if self.live else "E07", b, second)
        self.ask("M03" if self.live else "E24", empty, "missing")
        if self.live:
            chat_thread = self.ask("M04", a, "HEALTH_CHAT", "工作久坐，怎样安排日常散步比较合适？")
        else:
            self.ask("E25", a, "GREETING", "你好")
        self.current = "update"
        changed = self.api("PATCH", "health-profile", user=a, version=0, healthNotes=updated)
        check(changed["version"] > 0)
        self.ask("M05" if self.live else "E23", a, updated)
        if self.live:
            if chat_thread or thread:
                self.ask("M06", a, updated, thread=chat_thread or thread)
            return

        self.current = "E22"
        gate = threading.Barrier(2)
        def parallel(user):
            gate.wait(5)
            return self.chat(user)
        self.top += 2
        with ThreadPoolExecutor(2) as pool:
            x, y = pool.map(parallel, [a, b])
        check(self.valid(x, updated) and self.valid(y, second))
        check(second not in x["data"] and updated not in y["data"])
        self.mark("E22", http=[200, 200], isolated=True)
        self.current = "identity"
        ga, gb = self.grant(a), self.grant(b)
        service = self.service(ga)
        self.expect("E08", 401, ga, a)
        self.expect("E09", 200, ga, service, updated)
        self.expect("E10", 401, ga, service)
        self.expect("E11", 200, ga, notes=updated)
        self.expect("E12", 401, gb, self.service(ga))
        index = service.rindex(".") + 1
        altered = service[:index] + ("A" if service[index] != "A" else "B") + service[index+1:]
        self.expect("E13", 401, ga, altered)
        self.expect("E14", 401, ga, self.service(ga, -90))
        self.current = "E15"
        self.api("POST", "auth/logout", user=a)
        self.mark("E15", http=200)
        self.expect("E16", 401, ga)
        self.ask("E17", b, second)
        self.current = "E21"
        one = self.service(gb)
        gate = threading.Barrier(10)
        def race(_):
            gate.wait(5)
            return self.internal(one, gb).status_code
        with ThreadPoolExecutor(10) as pool:
            codes = list(pool.map(race, range(10)))
        check(codes.count(200) == 1 and codes.count(401) == 9)
        self.mark("E21", accepted=1, rejected=9)
        with self.redis.fault():
            self.expect("E18", 503, gb)
        with self.mysql.fault():
            self.expect("E19", 503, gb)
        time.sleep(3)
        self.expect("E20", 200, gb, notes=second)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--plans", action="store_true", help="只验收候选计划，搭配 --live 允许一次真实聊天")
    parser.add_argument("--web", action="store_true", help="通过独立的 Vite preview 代理公开接口")
    parser.add_argument("--worker", type=int)
    parser.add_argument("--events", type=Path)
    args = parser.parse_args()
    if args.worker:
        agent_worker(args.worker, args.live, args.events, args.plans)
    else:
        run = Run(args.output, args.live, args.plans)
        try:
            run.run(args.target.resolve(), args.web)
        except Exception as exc:
            run.mark(run.current, passed=False, error=type(exc).__name__,
                     line=__import__("traceback").extract_tb(exc.__traceback__)[-2].lineno)
            raise SystemExit(1)
        run.save()
        if any(item.get("passed") is False for item in run.records):
            raise SystemExit(1)
