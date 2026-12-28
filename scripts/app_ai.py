import ctypes
import http.client
import importlib.metadata
import json
import os
import queue
import re
import secrets
import socket
import threading
import time
from urllib.parse import urlsplit

from app_workspace import Problem
from extras import install, need
from storage import Drawer, lock_up, unlock

# The AI behind the chat: Claude, with the person's own key, or a free model that runs on this
# computer with Ollama. Both work the same way for app_chat.py: they get the instructions, the
# tools and what was said so far, and answer with text or with tools they want to use.

ANTHROPIC = "https://api.anthropic.com"
OLLAMA = "http://127.0.0.1:11434"
MAX_ANSWER = 16_000

# Prices are dollars for a million tokens: read for the first time, kept for later, read again, written.
CLAUDE_MODELS = {
    "claude-opus-5-6": {"name": "Claude Opus 5.6", "what": "The best answers. Roughly 10 cents a question.", "prices": (4, 5, 0.2, 20)},
    "claude-sonnet-5-6": {"name": "Claude Sonnet 5.6", "what": "Nearly as good, for about half the price.", "prices": (2, 2.5, 0.1, 10)},
    "claude-haiku-5-5": {"name": "Claude Haiku 5.5", "what": "Quick and simple. Less than a cent a question.", "prices": (0.1, 0.125, 0.01, 0.5)},
}
# The size of the download, and how much memory a computer should have for it, in GB.
LOCAL_MODELS = {"qwen3.5:2b": (2.7, 0), "qwen3.5:4b": (3.4, 12), "qwen3.5:9b": (6.6, 28)}
LOCAL_CONTEXT = 16_384
KEEP_LOADED = 15  # minutes after the last question
LOCAL_MODEL_NAME = re.compile(r"[\w.-]+(?:/[\w.-]+)*(?::[\w.-]+)?")


class Stopped(Exception):
    """The person pressed Stop."""


class AskAgain(Exception):
    """The answer can't be used, but the same question can work the next time."""


class AiProblem(Problem):
    """What went wrong, and what helps: "again", "connect" or "new"."""

    def __init__(self, text, way_out="again"):
        super().__init__(text)
        self.way_out = way_out


def while_waiting(work, stopped):
    """Passes on what a generator yields, which runs in a thread of its own. So Stop works at once,
    although an AI can be silent for minutes, above all while a model is being loaded. work gets a
    function that says whether somebody still listens."""
    parts, is_done, is_over = queue.Queue(), object(), threading.Event()

    def run():
        try:
            for part in work(is_over.is_set):
                parts.put((part, None))
            parts.put((None, is_done))
        except Exception as e:
            parts.put((None, e))

    threading.Thread(target=run, daemon=True).start()
    try:
        while True:
            try:
                part, end = parts.get(timeout=0.2)
            except queue.Empty:
                part, end = None, None
            if stopped():
                raise Stopped
            if end is is_done:
                return
            if end is not None:
                raise end
            if part is not None:
                yield part
    finally:
        is_over.set()


# ---------------------------------------------------------------- Claude


def _package_is_there():
    try:
        return int(importlib.metadata.version("anthropic").split(".")[0]) == 2
    except (importlib.metadata.PackageNotFoundError, ValueError):
        return False


def load_package():
    """Anthropic's official package. It is installed when somebody connects Claude, so nobody else
    has to have it."""
    if not _package_is_there():
        try:
            install("anthropic")
        except ValueError as e:
            raise Problem(str(e)) from e
    return need("anthropic")


class Claude:
    kind = "claude"
    room = 12_000  # characters of a result it gets to see

    def __init__(self, key, model, address=ANTHROPIC):
        self.package, self.model = load_package(), model
        self.name = CLAUDE_MODELS[model]["name"]
        # Written out, so that a setting of another program can't send the key somewhere else.
        self.client = self.package.Anthropic(api_key=key, base_url=address)

    def check(self):
        """A free question that shows whether the key works and the model can be used."""
        try:
            self.client.models.retrieve(self.model)
        except self.package.APIError as e:
            raise self._in_words(e) from e

    def ask(self, instructions, tools, history, on_text, on_cost, stopped, use_tools=True):
        """Asks for the next part of the answer, and adds it to the history as it came. Returns the
        tools it wants to use, as (id, name, input)."""
        message = None

        def events(is_over):
            with self.client.beta.messages.stream(
                model=self.model, max_tokens=MAX_ANSWER, messages=history, output_config={"effort": "medium"},
                system=[{"type": "text", "text": instructions, "cache_control": {"type": "ephemeral"}}],
                tools=[{"name": t["name"], "description": t["description"], "input_schema": t["schema"], "strict": True} for t in tools],
                tool_choice={"type": "auto" if use_tools else "none"},
                cache_control={"type": "ephemeral"},
                # If a safety check stops the model, the API lets another one answer.
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            ) as stream:
                for event in stream:
                    if is_over():
                        return  # and hang up
                    if event.type == "text":
                        yield event.text
                yield stream.get_final_message()

        try:
            for part in while_waiting(events, stopped):
                if isinstance(part, str):
                    on_text(part)
                else:
                    message = part
        except self.package.APIError as e:
            raise self._in_words(e) from e
        except ValueError as e:  # what it wanted to give to a tool can't be read
            raise AskAgain from e

        usage = message.usage
        read = (usage.input_tokens, usage.cache_creation_input_tokens or 0, usage.cache_read_input_tokens or 0)
        cost = sum(n * price for n, price in zip((*read, usage.output_tokens), CLAUDE_MODELS[self.model]["prices"])) / 1e6
        if self.model == "claude-haiku-5-5" and sum(read) > 100_000:
            cost *= 5  # a long chat costs more there
        on_cost(cost, sum(read) + usage.output_tokens)

        why = message.stop_reason
        if why is None:
            raise AiProblem("The connection to Claude broke off. Try again.")
        if why == "schema_enforcement_failed":
            raise AskAgain
        if why == "refusal":
            raise AiProblem("Claude doesn't answer this. Ask it in another way.", "refused")
        if why == "max_tokens":
            raise AiProblem("The answer became too long and was cut off. Ask for a little less at once.")
        if why == "model_context_window_exceeded":
            raise AiProblem("This chat has become too long for Claude. Start a new one.", "new")
        # The blocks have to go back exactly as they came, also those that show nothing.
        blocks = [{k: v for k, v in block.to_dict(mode="json").items() if k != "parsed_output"} for block in message.content]
        if any(b["type"] == "text" and b["text"].strip() or b["type"] == "tool_use" for b in blocks):
            history.append({"role": "assistant", "content": blocks})
        return [(b["id"], b["name"], b["input"]) for b in blocks if b["type"] == "tool_use"] if why == "tool_use" else []

    def get_ready(self, instructions, tools):
        """Nothing to do, Claude is always ready."""

    def stop(self):
        """Nothing to do either: ask() looks up all the time."""

    def add_person(self, history, text):
        block = {"type": "text", "text": text}
        if history and history[-1]["role"] == "user":  # the last answer was stopped
            history[-1]["content"].append(block)
        else:
            history.append({"role": "user", "content": [block]})

    def add_results(self, history, results):
        history.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call_id, "content": text, **({"is_error": True} if failed else {})}
            for call_id, _name, text, failed in results]})

    def _in_words(self, e):
        """What a person can do about it."""
        package, kind, text = self.package, getattr(e, "type", None), str(getattr(e, "message", e))
        if isinstance(e, package.APIConnectionError):
            return AiProblem("Claude can't be reached. Check the internet connection and try again.")
        if isinstance(e, package.AuthenticationError):
            return AiProblem("Anthropic doesn't accept this key. Copy it again, or make a new one.", "connect")
        if kind == "billing_error" or "credit balance is too low" in text:
            return AiProblem("There is no credit left on your Anthropic account. Buy some there, then try again.", "credit")
        if getattr(e, "error_code", None) == "enforced_spend_limit_reached" or "usage limits" in text:
            return AiProblem("Your Anthropic account has reached its spending limit. Raise it there, or wait until next month.", "credit")
        if kind == "rate_limit_error":
            return AiProblem("That were too many questions in a short time for your Anthropic account. Wait a minute and try again.")
        if "data retention" in text:
            return AiProblem("Your company has agreed with Anthropic that nothing is stored, and Opus 5.6 can't be used that way. Choose Sonnet 5.6.", "connect")
        if isinstance(e, (package.NotFoundError, package.PermissionDeniedError)):
            return AiProblem(f"Your Anthropic account can't use {self.name}. Choose another model.", "connect")
        if kind == "overloaded_error" or getattr(e, "status_code", 0) >= 500:
            return AiProblem("Claude is overloaded at the moment. Try again in a minute.")
        return AiProblem(f"Claude couldn't answer: {text[:300]}")


# ---------------------------------------------------------------- a model on this computer


class Ollama:
    """The program that runs free models. It answers on this computer only."""

    def __init__(self, address=OLLAMA):
        self.address = urlsplit(address)
        self.connection = self.sock = None

    def send(self, method, path, message=None, patience=30):
        """Returns the open answer. Raises AiProblem if nobody is there or the answer is a refusal."""
        connection = http.client.HTTPConnection(self.address.hostname, self.address.port, timeout=5)
        try:
            connection.connect()
            connection.sock.settimeout(patience)
            self.connection, self.sock = connection, connection.sock
            connection.request(method, path, json.dumps(message) if message is not None else None, {"Content-Type": "application/json"})
            answer = connection.getresponse()
        except (OSError, http.client.HTTPException) as e:
            connection.close()
            raise AiProblem("Ollama isn't running on this computer. Start it and try again.") from e
        if answer.status >= 400:
            why = _error_in(answer.read())
            connection.close()
            raise _refused(why)
        return answer

    def get(self, method, path, message=None):
        answer = self.send(method, path, message)
        try:
            return json.loads(answer.read())
        except (OSError, ValueError) as e:
            raise AiProblem("Ollama gave no answer that makes sense. Start it again and try once more.") from e
        finally:
            self.connection.close()

    def lines(self, path, message, stopped):
        """The parts of a long answer, as they come."""
        def read(is_over):
            answer = self.send("POST", path, message, patience=1200)
            try:
                for line in answer:
                    if is_over():
                        return
                    if line.strip():
                        yield json.loads(line)
            except (OSError, ValueError, http.client.HTTPException) as e:
                raise AiProblem("The connection to Ollama broke off. Try again.") from e
            finally:
                answer.close()
                self.connection.close()

        for part in while_waiting(read, stopped):
            if part.get("error"):
                raise _refused(part["error"])
            yield part

    def stop(self):
        """Hanging up is what makes Ollama stop."""
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def models(self):
        """The models that are there and can use tools."""
        found = []
        for model in self.get("GET", "/api/tags").get("models") or []:
            if "tools" in (self.get("POST", "/api/show", {"model": model["name"]}).get("capabilities") or []):
                found.append({"id": model["name"], "size": round(model.get("size", 0) / 1e9, 1)})
        return found


def _error_in(body):
    try:
        return str(json.loads(body)["error"])
    except (ValueError, KeyError, TypeError):
        return body.decode("utf-8", "replace")


def _refused(text):
    if "system memory" in text:
        return AiProblem("This model needs more memory than the computer has free. Close other programs, or choose a smaller model.", "connect")
    if "not found" in text:
        return AiProblem("The model isn't on this computer any more. Download it again, or choose another one.", "connect")
    if "does not support tools" in text:
        return AiProblem("This model can only talk, it can't work with your files. Choose another one.", "connect")
    return AiProblem(f"Ollama couldn't answer: {text[:300]}")


CALL_AS_TEXT = re.compile(r"\s*(?:\{|\[|<tool|```)")


def _calls_in(text, names):
    """Tools that a model has written into its answer, such as {"name": "calculate", "arguments": {...}}."""
    calls, position = [], 0
    while (position := text.find("{", position)) >= 0:
        try:
            value, position = json.JSONDecoder().raw_decode(text, position)
        except ValueError:
            position += 1
            continue
        given = value.get("arguments", value.get("parameters"))
        if value.get("name") in names and isinstance(given, dict):
            calls.append({"function": {"name": value["name"], "arguments": given}})
    return calls


class Local:
    kind = "local"
    room = 3_500  # reading is slow without a graphics card

    def __init__(self, model, address=OLLAMA):
        self.model, self.name, self.ollama = model, model, Ollama(address)
        self.warm, self.warming = float("-inf"), None

    def check(self):
        if self.model not in [m["id"] for m in self.ollama.models()]:
            raise Problem(f"{self.model} isn't on this computer, or it can't work with tools. Choose another model.")

    def _message(self, instructions, tools, history):
        return {
            "model": self.model, "messages": [{"role": "system", "content": instructions}, *history], "think": False, "keep_alive": f"{KEEP_LOADED}m",
            "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in tools],
            "options": {"num_ctx": LOCAL_CONTEXT, "temperature": 0.2},
        }

    def get_ready(self, instructions, tools):
        """Loads the model and lets it read the instructions. That is most of the waiting before the
        first answer, and can just as well happen while the person is still typing."""
        if time.monotonic() - self.warm < KEEP_LOADED * 30 or self.warming and self.warming.is_alive():
            return
        message = self._message(instructions, tools, [{"role": "user", "content": "Hello"}])
        message["options"]["num_predict"] = 1

        def warm_up():
            try:
                for _part in Ollama(self.ollama.address.geturl()).lines("/api/chat", message, lambda: False):
                    self.warm = time.monotonic()
            except (Problem, Stopped):
                pass  # the first question will say what is wrong

        self.warming = threading.Thread(target=warm_up, daemon=True)
        self.warming.start()

    def ask(self, instructions, tools, history, on_text, on_cost, stopped, use_tools=True):
        message = self._message(instructions, tools if use_tools else [], self._recent(history, len(instructions) + len(json.dumps(tools))))
        while self.warming and self.warming.is_alive():  # two at once would both be slow
            if stopped():
                raise Stopped
            self.warming.join(0.2)
        text, told, wanted, last = "", 0, [], {}
        for last in self.ollama.lines("/api/chat", message, stopped):
            part = last.get("message") or {}
            text += part.get("content") or ""
            wanted += part.get("tool_calls") or []
            if text[told:].strip() and not CALL_AS_TEXT.match(text):
                on_text(text[told:])
                told = len(text)
        self.warm = time.monotonic()
        on_cost(0.0, last.get("prompt_eval_count", 0) + last.get("eval_count", 0))
        if last.get("done_reason") == "length":
            raise AiProblem("The answer became too long and was cut off. Ask for a little less at once.")
        if not told and text.strip():  # a small model sometimes writes down the tool instead of using it
            wanted = wanted or _calls_in(text, [t["name"] for t in tools])
            if wanted:
                text = ""
            else:
                on_text(text)
        if text.strip() or wanted:
            history.append({"role": "assistant", "content": text, **({"tool_calls": wanted} if wanted else {})})
        functions = [call.get("function") or {} for call in wanted]
        return [(secrets.token_hex(4), str(f.get("name")), f.get("arguments")) for f in functions]

    def stop(self):
        self.ollama.stop()

    @staticmethod
    def _recent(history, used):
        """What fits into its memory: the newest questions with everything that belongs to them. A
        token is about three characters, and the answer needs room too."""
        left = LOCAL_CONTEXT * 3 - used - 6_000
        starts = [i for i, message in enumerate(history) if message["role"] == "user"]
        for start in starts:
            if len(json.dumps(history[start:], ensure_ascii=False)) <= left:
                return history[start:]
        return history[starts[-1]:] if starts else history

    def add_person(self, history, text):
        if history and history[-1]["role"] == "user":
            history[-1]["content"] += f"\n\n{text}"
        else:
            history.append({"role": "user", "content": text})

    def add_results(self, history, results):
        history += [{"role": "tool", "tool_name": name, "content": text} for _call_id, name, text, _failed in results]


# ---------------------------------------------------------------- the choice


def computer_memory():
    """In GB, or None if it can't be found out."""
    try:
        if os.name == "nt":
            status = (ctypes.c_uint64 * 8)()  # a size, a percentage, then the total memory in bytes
            ctypes.cast(status, ctypes.POINTER(ctypes.c_uint32))[0] = ctypes.sizeof(status)
            return status[1] / 1e9 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except (OSError, ValueError, AttributeError):
        return None


class Connection:
    """Which AI the person has chosen. Whatever leaves this class for the page never holds the key."""

    def __init__(self, home=None):
        self.drawer = Drawer("ai.json", home)
        self.anthropic, self.ollama = ANTHROPIC, OLLAMA
        self.lock = threading.Lock()
        self.made = self.download = self.loader = None

    def _key(self):
        return unlock(self.drawer.read().get("key"))

    def status(self):
        saved = self.drawer.read()
        kind, key = saved.get("kind"), unlock(saved.get("key"))
        model = saved.get(f"{kind}_model")
        kind = kind if model and (kind != "claude" or key) else None
        return {
            "kind": kind, "model": model if kind else None, "name": (CLAUDE_MODELS.get(model) or {"name": model})["name"] if kind else None,
            "key_end": key[-4:] if key else None, "locked": os.name == "nt", "download": self.download,
            "claude_models": [{"id": k, "name": m["name"], "what": m["what"]} for k, m in CLAUDE_MODELS.items()],
        }

    def open(self):
        """The chosen AI, ready to be asked."""
        status = self.status()
        if not status["kind"]:
            raise AiProblem("Choose an AI first.", "connect")
        with self.lock:
            key = self._key()
            chosen = (status["kind"], status["model"], key)
            if self.made is None or self.made[0] != chosen:
                ai = Claude(key, status["model"], self.anthropic) if status["kind"] == "claude" else Local(status["model"], self.ollama)
                self.made = (chosen, ai)
            return self.made[1]

    def connect(self, message):
        """Tries the choice out before it is kept."""
        kind, model = message.get("kind"), str(message.get("model"))
        if kind == "claude" and model in CLAUDE_MODELS:
            key = str(message.get("key") or "").strip() or self._key()
            if not key:
                raise Problem("Paste your key first.")
            if not re.fullmatch(r"[\x21-\x7e]{20,500}", key):
                raise Problem("This doesn't look like a key from Anthropic. It is one long word that starts with sk-ant.")
            Claude(key, model, self.anthropic).check()
            self.drawer.change(kind="claude", claude_model=model, key=lock_up(key))
        elif kind == "local" and LOCAL_MODEL_NAME.fullmatch(model):
            Local(model, self.ollama).check()
            self.drawer.change(kind="local", local_model=model)
        else:
            raise Problem("Choose one of the models.")
        return self.status()

    def disconnect(self):
        """Forgets everything, the key too."""
        self.made = None
        self.drawer.remove()
        return self.status()

    def look_for_local(self):
        """What is on this computer already, and which model would suit it."""
        memory = computer_memory()
        fitting = [name for name, (_size, needed) in LOCAL_MODELS.items() if memory is None or memory >= needed * 0.9]
        best = "qwen3.5:4b" if memory is None else fitting[-1]
        found = {"running": True, "models": [], "offers": [
            {"id": name, "size": size, "best": name == best} for name, (size, _needed) in LOCAL_MODELS.items() if name in fitting]}
        try:
            found["models"] = Ollama(self.ollama).models()
        except AiProblem:
            found["running"] = False
        return found

    def start_download(self, model):
        if model not in LOCAL_MODELS:
            raise Problem("Choose one of the models.")
        with self.lock:
            if self.is_downloading:
                raise Problem("A model is being downloaded already.")
            self.download = {"model": model, "state": "running", "done": 0, "all": round(LOCAL_MODELS[model][0] * 1e9)}
        self.loader = Ollama(self.ollama)
        threading.Thread(target=self._download, args=(model,), daemon=True).start()
        return self.status()

    @property
    def is_downloading(self):
        return bool(self.download) and self.download["state"] == "running"

    def stop_download(self):
        if self.is_downloading:
            self.download["state"] = "stopped"
            self.loader.stop()
        return self.status()

    def _download(self, model):
        """Ollama keeps what it has, so a download that broke off goes on where it was."""
        download, parts = self.download, {}
        try:
            for part in self.loader.lines("/api/pull", {"model": model}, lambda: download["state"] == "stopped"):
                if part.get("total"):
                    parts[part.get("digest")] = (part.get("completed", 0), part["total"])
                    done, everything = (sum(numbers) for numbers in zip(*parts.values()))
                    download.update(done=done, all=max(everything, download["all"]))
            download["state"] = "done"
            self.connect({"kind": "local", "model": model})
        except Stopped:
            pass
        except Problem as e:
            download.update(state="failed", problem=str(e))
