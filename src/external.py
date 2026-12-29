"""Single-flight stdio clients for Codex app-server and Gemini ACP."""

import asyncio
import json
import os
import shutil
import signal


class ExternalAgent:
    def __init__(self, name, approve, notify):
        if name not in ("codex", "gemini"):
            raise ValueError("Choose codex or gemini")
        self.name = name
        self.codex = name == "codex"
        self.approve = approve
        self.notify = notify
        self.proc = None
        self.seq = 0
        self.session = self.previous = self.turn = None
        self.login = None
        self.account = None
        self.methods = []
        self.models = {}
        self.tokens = None
        self.quota = None
        self.model_override = None
        self.delta = None
        self.complete = None
        self.authenticated = False

    async def send(self, **msg):
        if not self.codex:
            msg["jsonrpc"] = "2.0"
        self.proc.stdin.write(json.dumps(msg).encode() + b"\n")
        await self.proc.stdin.drain()

    async def receive(self):
        raw = await asyncio.wait_for(self.proc.stdout.readline(), 120)
        if not raw:
            raise ConnectionError(f"{self.name} disconnected")
        msg = json.loads(raw)
        method = msg.get("method")
        if not method:
            return msg
        data = msg.get("params") or {}
        if "id" in msg:
            await self.permission(msg["id"], method, data)
        elif method == "account/login/completed" and data.get("loginId") == self.login:
            if not data.get("success"):
                raise PermissionError("Login failed or expired")
            self.authenticated = True
        elif method == "session/update" and data.get("sessionId") == self.session:
            update = data["update"]
            if update["sessionUpdate"] == "agent_message_chunk" and self.delta:
                self.delta(update["content"].get("text", ""))
            elif update["sessionUpdate"] in ("tool_call", "tool_call_update"):
                self.notify(
                    "Tool", update.get("title") or update.get("status", "running")
                )
        elif self.session and data.get("threadId") == self.session:
            if method == "thread/tokenUsage/updated":
                self.tokens = data["tokenUsage"]["total"]["totalTokens"]
            elif method == "item/agentMessage/delta" and self.delta:
                self.delta(data["delta"])
            elif method == "turn/completed":
                self.complete = data["turn"]
            elif method in ("item/started", "item/completed"):
                item = data["item"]
                if item["type"] in ("commandExecution", "fileChange"):
                    self.notify(item["type"], item.get("status", method))

    async def permission(self, ident, method, data):
        if method in (
            "item/commandExecution/requestApproval",
            "item/fileChange/requestApproval",
        ):
            allowed = (
                data.get("threadId") == self.session
                and self.session
                and await self.approve(method, data)
            )
            result = {"decision": "accept" if allowed else "decline"}
        elif method == "item/permissions/requestApproval":
            result = {"permissions": {}, "scope": "turn"}
        elif method == "session/request_permission":
            outcome = {"outcome": "cancelled"}
            once = next((o for o in data["options"] if o["kind"] == "allow_once"), None)
            if (
                once
                and self.session
                and data.get("sessionId") == self.session
                and await self.approve(method, data["toolCall"])
            ):
                outcome = {"outcome": "selected", "optionId": once["optionId"]}
            result = {"outcome": outcome}
        else:
            await self.send(
                id=ident, error={"code": -32601, "message": "Unsupported operation"}
            )
            return
        await self.send(id=ident, result=result)

    async def request(self, method, **params):
        self.seq += 1
        await self.send(id=self.seq, method=method, params=params)
        while True:
            response = await self.receive()
            if response and response.get("id") == self.seq:
                if "error" in response:
                    raise RuntimeError(
                        f"{method} failed ({response['error'].get('code')})"
                    )
                return response.get("result") or {}

    async def connect(self, auth=None):
        exe = shutil.which(self.name)
        if not exe:
            raise FileNotFoundError(f"Install {self.name} CLI and add it to PATH")
        args = ["app-server", "--listen", "stdio://"] if self.codex else ["--acp"]
        env = {
            k: os.environ[k]
            for k in (
                "PATH",
                "HOME",
                "LANG",
                "TERM",
                "XDG_CONFIG_HOME",
                "CODEX_HOME",
                "TMPDIR",
                "SystemRoot",
            )
            if k in os.environ
        }
        self.proc = await asyncio.create_subprocess_exec(
            exe,
            *args,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=8 * 1024 * 1024,
            start_new_session=os.name == "posix",
        )
        info = {"name": "frea", "version": "0.2.0"}
        if self.codex:
            await self.request("initialize", clientInfo=info)
            await self.send(method="initialized")
            self.account = (await self.request("account/read")).get("account")
            if not self.account:
                response = await self.request(
                    "account/login/start",
                    type="chatgptDeviceCode" if auth == "device" else "chatgpt",
                )
                self.login = response["loginId"]
                self.notify(
                    "Login",
                    response.get("authUrl")
                    or response["verificationUrl"] + "  " + response["userCode"],
                )
                while not self.authenticated:
                    await self.receive()
                self.account = (await self.request("account/read")).get("account")
                if not self.account:
                    raise PermissionError("No active Codex account")
        else:
            init = await self.request(
                "initialize", protocolVersion=1, clientCapabilities={}, clientInfo=info
            )
            if init["protocolVersion"] != 1:
                raise RuntimeError("Unsupported ACP version")
            self.methods = init.get("authMethods", [])
            self.can_load = init.get("agentCapabilities", {}).get("loadSession", False)
            if auth:
                if auth not in [m["id"] for m in self.methods]:
                    raise ValueError("Unsupported authentication method")
                await self.request("authenticate", methodId=auth)
        await self.new()

    async def new(self, resume=False):
        if resume and not self.previous:
            raise ValueError("No previous session on this connection")
        if self.codex:
            if (await self.request("account/read")).get("account") != self.account:
                raise PermissionError("Account changed. Reconnect.")
            opts = {"threadId": self.previous} if resume else {}
            result = await self.request(
                "thread/resume" if resume else "thread/start",
                cwd=os.getcwd(),
                sandbox="workspace-write",
                approvalPolicy="on-request",
                **opts,
            )
            sid = result["thread"]["id"]
            self.model = result.get("model", "default")
        else:
            if resume and not self.can_load:
                raise ValueError("This agent cannot load sessions")
            opts = {"sessionId": self.previous} if resume else {}
            result = await self.request(
                "session/load" if resume else "session/new",
                cwd=os.getcwd(),
                mcpServers=[],
                **opts,
            )
            sid = self.previous if resume else result["sessionId"]
            models = result.get("models") or {}
            self.model = models.get("currentModelId", "default")
            self.models = {
                m["modelId"]: m["name"] for m in models.get("availableModels", [])
            }
        self.tokens = None
        self.model_override = None
        self.previous, self.session = self.session, sid

    async def list_models(self):
        if self.codex:
            page = await self.request("model/list", limit=100)
            self.models = {
                m["model"]: m["displayName"]
                for m in page["data"]
                if not m.get("hidden")
            }
        return self.models

    async def choose(self, model):
        if model not in self.models:
            raise ValueError("Select an available model with /model")
        if self.codex:
            self.model_override = model
        else:
            await self.request(
                "session/set_model", sessionId=self.session, modelId=model
            )
        self.model = model

    async def status(self):
        if self.proc.returncode is not None:
            return "Disconnected · use /connect"
        auth = "CLI"
        if self.codex:
            auth = self.account.get("type", "CLI")
            if auth == "chatgpt":
                try:
                    limits = await self.request("account/rateLimits/read")
                    window = limits["rateLimits"].get("primary")
                    if window:
                        self.quota = str(window["usedPercent"]) + "% used"
                except RuntimeError:
                    self.quota = None
        tokens = self.tokens if self.tokens is not None else "unavailable"
        return (
            f"{self.name}/{self.model} · connected via {auth}\n"
            f"{os.getcwd()} · tools managed by CLI\n"
            f"Tokens: {tokens} · Quota: {self.quota or 'unavailable'}"
        )

    async def run(self, prompt, delta):
        self.delta = delta
        self.complete = None
        block = {"type": "text", "text": prompt}
        try:
            if self.codex:
                if (await self.request("account/read")).get("account") != self.account:
                    raise PermissionError("Account changed. Reconnect.")
                opts = {"model": self.model_override} if self.model_override else {}
                result = await self.request(
                    "turn/start", threadId=self.session, input=[block], **opts
                )
                self.turn = result["turn"]["id"]
                while not self.complete or self.complete["id"] != self.turn:
                    await self.receive()
                if self.complete["status"] != "completed":
                    raise RuntimeError("Turn " + self.complete["status"])
            else:
                result = await self.request(
                    "session/prompt", sessionId=self.session, prompt=[block]
                )
                if result["stopReason"] != "end_turn":
                    raise RuntimeError("Turn ended: " + result["stopReason"])
        finally:
            self.delta = None

    async def close(self):
        if not self.proc or self.proc.returncode is not None:
            return
        try:
            if self.turn and not self.complete:
                await self.send(
                    id=self.seq + 1,
                    method="turn/interrupt",
                    params={"threadId": self.session, "turnId": self.turn},
                )
            elif self.login and not self.authenticated:
                await self.send(
                    id=self.seq + 1,
                    method="account/login/cancel",
                    params={"loginId": self.login},
                )
            elif not self.codex and self.session:
                await self.send(
                    method="session/cancel", params={"sessionId": self.session}
                )
            self.proc.stdin.close()
            await asyncio.wait_for(self.proc.wait(), 1)
        except (TimeoutError, OSError):
            if self.proc.returncode is None:
                if os.name == "posix":
                    os.killpg(self.proc.pid, signal.SIGKILL)
                else:
                    self.proc.kill()
                await self.proc.wait()
