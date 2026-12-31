"""Stands in for Anthropic (under /v1) and for Ollama (under /api), so that the chat can be tested
without a key, without a model and without the internet. It is as strict as the real ones where a
mistake would only show up with them: a history that was changed afterwards, a tool without a result,
or a description of a tool that isn't allowed."""
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "sk-ant-api03-only-for-tests-0000"
MODELS = {"claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"}
FIELDS = {"model", "max_tokens", "messages", "system", "tools", "tool_choice", "output_config", "cache_control", "fallbacks", "stream"}
SCHEMA_WORDS = {"type", "properties", "required", "additionalProperties", "items", "description", "enum"}


class Refuse(Exception):
    def __init__(self, status, kind, message):
        super().__init__(message)
        self.status, self.kind = status, kind


def check_schema(schema):
    if set(schema) - SCHEMA_WORDS or schema["type"] == "object" and schema.get("additionalProperties") is not False:
        raise Refuse(400, "invalid_request_error", f"tools: the schema {schema} isn't allowed")
    for part in [*schema.get("properties", {}).values(), *([schema["items"]] if "items" in schema else [])]:
        check_schema(part)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def answer(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def start_stream(self, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def do_GET(self):
        self.handle_it({})

    def do_POST(self):
        self.handle_it(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

    def handle_it(self, body):
        path = self.path.split("?")[0]
        try:
            if path.startswith("/v1/"):
                if self.headers.get("Authorization") != f"Bearer {KEY}":
                    raise Refuse(401, "authentication_error", "invalid x-api-key")
                if path.startswith("/v1/models/"):
                    return self.answer({"type": "model", "id": path.split("/")[-1], "display_name": "Claude", "created_at": "2026-01-01T00:00:00Z"})
                return self.claude(body)
            if path == "/api/tags":
                return self.answer({"models": [{"name": name, "size": size} for name, (size, _can) in self.server.local.items()]})
            if path == "/api/show":
                return self.answer({"capabilities": self.server.local[body["model"]][1]})
            if path == "/api/pull":
                return self.pull(body)
            return self.ollama(body)
        except Refuse as e:
            self.answer({"type": "error", "error": {"type": e.kind, "message": str(e)}} if path.startswith("/v1/") else {"error": str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.server.hung_up.set()

    def next_turn(self, body):
        self.server.requests.append(json.loads(json.dumps(body)))
        turn = self.server.script.pop(0) if self.server.script else "I have nothing more to say."
        turn = turn(body) if callable(turn) else turn
        if isinstance(turn, Refuse):
            raise turn
        return turn if isinstance(turn, dict) else {"text": turn} if isinstance(turn, str) else {"tools": turn}

    def wait_if_late(self, turn):
        """The real ones say nothing at all while they load a model or have too much to do."""
        while turn.get("late") and self.server.hold.is_set():
            time.sleep(0.02)
        return turn

    # ------------------------------------------------------------ Anthropic

    def claude(self, body):
        if set(body) - FIELDS or body["model"] not in MODELS or "server-side-fallback-2026-07-01" not in self.headers.get("anthropic-beta", ""):
            raise Refuse(400, "invalid_request_error", f"unknown: {set(body) - FIELDS} {body['model']}")
        for tool in body["tools"]:
            assert tool["strict"] and set(tool) == {"name", "description", "input_schema", "strict"}
            check_schema(tool["input_schema"])
        self.check_history(body)
        turn, usage = self.wait_if_late(self.next_turn(body)), {"input_tokens": 100, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000, "output_tokens": 1}
        self.start_stream("text/event-stream")
        self.event("message_start", message={"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage})
        blocks = [{"type": "thinking", "thinking": "", "signature": self.server.sign(body)}]
        blocks += [{"type": "text", "text": turn["text"]}] if turn.get("text") else []
        blocks += [{"type": "tool_use", "id": f"toolu_{len(self.server.requests)}_{i}", "name": name, "input": given} for i, (name, given) in enumerate(turn.get("tools", []))]
        for i, block in enumerate(blocks):
            empty = {"text": {"text": ""}, "tool_use": {"input": {}}, "thinking": {"signature": ""}}[block["type"]]
            self.event("content_block_start", index=i, content_block={**block, **empty})
            if block["type"] == "text":
                for part in self.pieces(block["text"]):
                    self.event("content_block_delta", index=i, delta={"type": "text_delta", "text": part})
                if turn.get("break_off"):
                    return
            elif block["type"] == "tool_use":
                self.event("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": json.dumps(block["input"])})
            else:
                self.event("content_block_delta", index=i, delta={"type": "signature_delta", "signature": block["signature"]})
            self.event("content_block_stop", index=i)
        why = turn.get("stop_reason") or ("tool_use" if turn.get("tools") else "end_turn")
        self.event("message_delta", delta={"stop_reason": why, "stop_sequence": None}, usage={"output_tokens": 200})
        self.event("message_stop")

    def event(self, kind, **data):
        self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode())
        self.wfile.flush()

    def pieces(self, text):
        words = text.split(" ")
        for i, word in enumerate(words):
            while self.server.hold.is_set():  # a test wants to do something in the middle of the answer
                time.sleep(0.02)
                self.event("ping") if self.path.startswith("/v1") else self.wfile.write(b"\n")
                self.wfile.flush()
            time.sleep(self.server.pause)
            yield word if i == 0 else f" {word}"

    def check_history(self, body):
        waiting = set()
        for i, message in enumerate(body["messages"]):
            content = message["content"]
            if message["role"] == "assistant":
                assert not waiting, "an assistant's message in place of results"
                waiting = {b["id"] for b in content if b["type"] == "tool_use"}
                for j, block in enumerate(content):
                    if block["type"] == "thinking" and block["signature"] != self.server.sign({**body, "messages": body["messages"][:i]}):
                        raise Refuse(400, "invalid_request_error", f"messages.{i}.content.{j}: Invalid `signature` in `thinking` block. The block is bound to a different conversation.")
            else:
                results = [b["tool_use_id"] for b in content if b["type"] == "tool_result"]
                if set(results) != waiting or [b["type"] for b in content[:len(results)]].count("tool_result") != len(results):
                    raise Refuse(400, "invalid_request_error", f"messages.{i}: `tool_use` ids were found without `tool_result` blocks: {waiting}")
                waiting = set()
        if body["messages"][-1]["role"] != "user":
            raise Refuse(400, "invalid_request_error", "This model does not support assistant message prefill.")

    # ------------------------------------------------------------ Ollama

    def ollama(self, body):
        if body["model"] not in self.server.local:
            raise Refuse(404, "", f"model '{body['model']}' not found")
        assert body["options"]["num_ctx"] > 4096 and all(m["role"] in ("system", "user", "assistant", "tool") and isinstance(m["content"], str) for m in body["messages"])
        turn = self.wait_if_late(self.next_turn(body))
        self.start_stream("application/x-ndjson")
        for part in self.pieces(turn.get("text", "")):
            self.line({"message": {"role": "assistant", "content": part}, "done": False})
        for name, given in turn.get("tools", []):
            self.line({"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": given}}]}, "done": False})
        self.line({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": turn.get("stop_reason", "stop"), "prompt_eval_count": 3000, "eval_count": 50})

    def pull(self, body):
        self.server.pulling.set()
        self.start_stream("application/x-ndjson")
        self.line({"status": "pulling manifest"})
        for done in range(0, 101, 25):
            list(self.pieces("x"))
            self.line({"status": "pulling abc", "digest": "abc", "total": 5_000_000_000, "completed": done * 50_000_000})
        self.server.local[body["model"]] = (5_000_000_000, ["completion", "tools"])
        self.line({"status": "success"})

    def line(self, value):
        self.wfile.write(json.dumps(value).encode() + b"\n")
        self.wfile.flush()


class FakeAI(ThreadingHTTPServer):
    """script holds what the AI does next: a text, a list of (tool, input), a dict with "text", "tools",
    "stop_reason" and "late", a Refuse, or a function that gets the request and returns one of these.
    While hold is set, answers get stuck in the middle, or before they begin if they are late."""
    daemon_threads = True

    def __init__(self, port=0, pause=0.0):
        super().__init__(("127.0.0.1", port), Handler)
        self.script, self.requests, self.pause = [], [], pause
        self.local = {"qwen3.5:4b": (3_400_000_000, ["completion", "tools", "thinking"]), "poet:1b": (900_000_000, ["completion"])}
        self.hold, self.hung_up, self.pulling = threading.Event(), threading.Event(), threading.Event()
        self.address = f"http://127.0.0.1:{self.server_address[1]}"

    @staticmethod
    def sign(body):
        """Like the real signature, it belongs to everything that was sent before it."""
        messages = [{**m, "content": [{k: v for k, v in b.items() if k != "cache_control"} for b in m["content"]]} for m in body["messages"]]
        system = "".join(b["text"] for b in body["system"])
        return hashlib.sha256(json.dumps([system, body["tools"], messages], sort_keys=True).encode()).hexdigest()
