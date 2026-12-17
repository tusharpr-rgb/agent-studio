"""OpenAI-compatible providers, backup API keys, fallback chains and vision detection."""
import asyncio
import base64
import io
import json
import os
import time
from urllib.parse import urlparse

import httpx

from .guard import redact

GATEWAY = {"id": "gateway", "name": "Local AI Gateway", "base_url": "http://127.0.0.1:4000/v1"}
SERVICE = "AgentStudio"
LOCAL = ("127.0.0.1", "localhost", "::1")
NEXT_KEY = (401, 402, 403, 429)  # these can succeed with a different key
RETRY = (0, 408, 429, 500, 502, 503, 504)  # 0 = could not connect or timed out
COOLDOWN = 60


class GatewayError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class NoVision(GatewayError):
    pass


def is_local(url):
    return urlparse(url).hostname in LOCAL


class Keys:
    """API keys live in Windows Credential Manager via keyring; never returned to the UI."""

    def __init__(self):
        self.fallback = {}

    def list(self, pid):
        raw = None
        try:
            import keyring
            raw = keyring.get_password(SERVICE, pid)
        except Exception:
            pass
        raw = raw or self.fallback.get(pid)
        if not raw:
            return []
        try:
            value = json.loads(raw)
            return value if isinstance(value, list) else [raw]
        except ValueError:
            return [raw]

    def add(self, pid, key):
        keys = self.list(pid)
        if key not in keys:
            keys.append(key)
        raw = json.dumps(keys)
        try:
            import keyring
            keyring.set_password(SERVICE, pid, raw)
        except Exception:
            self.fallback[pid] = raw  # memory only; never written to disk

    def delete(self, pid):
        self.fallback.pop(pid, None)
        try:
            import keyring
            keyring.delete_password(SERVICE, pid)
        except Exception:
            pass


class Gateway:
    def __init__(self, store):
        self.store = store
        self.keys = Keys()
        self.cooling = {}

    # ---- providers
    def _saved(self):
        saved = self.store.get("providers", [])
        if not any(p["id"] == "gateway" for p in saved):
            saved = [GATEWAY, *saved]
        return saved

    def provider(self, pid):
        found = next((p for p in self._saved() if p["id"] == pid), None)
        if not found:
            raise GatewayError(f"Unknown provider: {pid}")
        return found

    def keys_for(self, pid):
        keys = self.keys.list(pid)
        # Same variable the earlier CLI agent used; only ever sent to a gateway on this computer.
        env = os.environ.get("LITELLM_MASTER_KEY")
        if not keys and pid == "gateway" and env and is_local(self.provider(pid)["base_url"]):
            keys = [env]
        return keys

    def providers(self):
        return [{**p, "keys": len(self.keys_for(p["id"]))} for p in self._saved()]

    def save_provider(self, pid, name, base_url, key=None, models=None, headers=None, timeout=None):
        base_url = base_url.strip().rstrip("/")
        url = urlparse(base_url)
        if url.scheme not in ("http", "https") or not url.hostname:
            raise GatewayError("Base URL must start with http:// or https://")
        if url.scheme == "http" and not is_local(base_url) and (key or self.keys.list(pid)):
            raise GatewayError("Use https:// for a remote provider that has an API key.")
        for header in headers or {}:
            if any(w in header.lower() for w in ("authorization", "key", "token", "secret", "cookie")):
                raise GatewayError(f"Put secrets in the API key box, not in the header '{header}'.")
        old = next((p for p in self._saved() if p["id"] == pid), None)
        if old and urlparse(old["base_url"]).netloc != url.netloc:
            self.keys.delete(pid)  # never send a saved key to a different server
        entry = {"id": pid, "name": name.strip() or pid, "base_url": base_url, "models": models or [],
                 "headers": headers or {}, "timeout": int(timeout or 180)}
        others = [p for p in self._saved() if p["id"] != pid]
        self.store.set("providers", [*others, entry])
        if key:
            self.keys.add(pid, key.strip())

    def delete_provider(self, pid):
        if pid != "gateway":
            self.store.set("providers", [p for p in self.store.get("providers", []) if p["id"] != pid])
            self.store.set("fallbacks", [f for f in self.fallbacks() if f["provider"] != pid])
        self.keys.delete(pid)

    def fallbacks(self):
        return self.store.get("fallbacks", [])

    def set_fallbacks(self, items):
        clean = []
        for item in items:
            entry = {"provider": str(item["provider"]), "model": str(item["model"]).strip()}
            self.provider(entry["provider"])
            if entry["model"] and entry not in clean:
                clean.append(entry)
        self.store.set("fallbacks", clean[:10])

    # ---- requests
    async def _request(self, pid, method, url, key=None, **kw):
        provider = self.provider(pid)
        headers = dict(provider.get("headers") or {})
        if key:
            headers["Authorization"] = f"Bearer {key}"
        try:
            async with httpx.AsyncClient(base_url=provider["base_url"] + "/", headers=headers,
                                         timeout=httpx.Timeout(provider.get("timeout", 180), connect=15),
                                         follow_redirects=False, trust_env=not is_local(provider["base_url"])) as client:
                r = await client.request(method, url, **kw)
        except httpx.HTTPError as e:
            raise GatewayError(f"cannot reach {provider['name']} ({type(e).__name__})", 0) from e
        if r.status_code >= 300:
            body = redact(r.text[:600].replace(key, "[key]") if key else r.text[:600])
            raise GatewayError(f"{provider['name']} returned {r.status_code}: {body}", r.status_code)
        try:
            return r.json()
        except ValueError as e:
            raise GatewayError(f"{provider['name']} did not return JSON. Check the base URL.", r.status_code) from e

    async def models(self, pid):
        provider, keys = self.provider(pid), self.keys_for(pid)
        key = keys[0] if keys else None
        cache = self.store.get("vision", {})
        ids, info = list(provider.get("models") or []), {}
        try:
            data = await self._request(pid, "GET", "models", key)
            ids += [m["id"] for m in data.get("data", []) if m["id"] not in ids]
        except GatewayError:
            if not ids:
                raise
        try:  # LiteLLM-style capability metadata, when the gateway offers it
            for item in (await self._request(pid, "GET", "model/info", key)).get("data", []):
                flag = (item.get("model_info") or {}).get("supports_vision")
                if flag is not None:
                    info[item.get("model_name")] = bool(flag)
        except GatewayError:
            pass
        return [{"id": i, "vision": cache.get(f"{pid}/{i}", info.get(i))} for i in ids]

    def set_vision(self, pid, model, value):
        cache = self.store.get("vision", {})
        cache[f"{pid}/{model}"] = value
        self.store.set("vision", cache)

    async def vision(self, pid, model):
        """True/False. Unknown models are probed with a generated image they must actually read."""
        cached = self.store.get("vision", {}).get(f"{pid}/{model}")
        if cached is not None:
            return cached
        for m in await self.models(pid):
            if m["id"] == model and m["vision"] is not None:
                return m["vision"]
        return await self.probe_vision(pid, model)

    async def probe_vision(self, pid, model):
        import secrets
        from PIL import Image, ImageDraw
        code = str(secrets.randbelow(9000) + 1000)
        small = Image.new("RGB", (60, 20), "white")
        ImageDraw.Draw(small).text((15, 4), code, fill="black")
        buf = io.BytesIO()
        small.resize((360, 120), Image.NEAREST).save(buf, "PNG")
        url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        msg = [{"role": "user", "content": [{"type": "text", "text": "Reply with only the number in this image."},
                                            {"type": "image_url", "image_url": {"url": url}}]}]
        keys = self.keys_for(pid)
        try:
            data = await self._completion(pid, keys[0] if keys else None, {"model": model, "messages": msg})
            result = code in (data["choices"][0]["message"].get("content") or "")
        except GatewayError as e:
            if not any(w in str(e).lower() for w in ("image", "vision", "multimodal")):
                raise
            result = False
        self.set_vision(pid, model, result)
        return result

    async def _completion(self, pid, key, body):
        try:
            data = await self._request(pid, "POST", "chat/completions", key, json=body)
        except GatewayError as e:
            if e.status != 400 or "max_tokens" not in str(e) or "max_tokens" not in body:
                raise
            body = {k: v for k, v in body.items() if k != "max_tokens"}
            data = await self._request(pid, "POST", "chat/completions", key, json=body)
        if not data.get("choices"):
            raise GatewayError("The provider returned no choices.", 502)
        return data

    async def _try_target(self, pid, body, notify):
        """Use each API key in turn; retry a temporary failure once."""
        keys = self.keys_for(pid) or [None]
        for index, key in enumerate(keys):
            for attempt in (1, 2):
                try:
                    return await self._completion(pid, key, body)
                except GatewayError as e:
                    if e.status in NEXT_KEY and index + 1 < len(keys):
                        notify(f"API key {index + 1} failed ({e.status}). Trying the next key.")
                        break
                    if e.status in RETRY and attempt == 1:
                        await asyncio.sleep(1.5)
                        continue
                    raise

    async def chat(self, pid, model, build, tools=None, need_vision=False, check_vision=False, notify=lambda t: None):
        """Try the chosen model, then each fallback. build(target, can_see) returns the messages to send."""
        chain = [(pid, model)]
        chain += [(f["provider"], f["model"]) for f in self.fallbacks() if (f["provider"], f["model"]) not in chain]
        now = time.time()
        # recently failed targets go to the back of the queue
        chain.sort(key=lambda t: self.cooling.get(t, 0) > now)
        errors, blind = [], 0
        for target in chain:
            p, m = target
            try:
                can_see = await self.vision(p, m) if (need_vision or check_vision) else False
                if need_vision and not can_see:
                    blind += 1
                    errors.append(f"{m}: cannot read images")
                    continue
                body = {"model": m, "messages": build(f"{p}/{m}", can_see)}
                limit = int(self.store.settings().get("max_tokens") or 0)
                if limit:
                    body["max_tokens"] = limit
                if tools:
                    body.update(tools=tools, tool_choice="auto")
                data = await self._try_target(p, body, notify)
            except GatewayError as e:
                self.cooling[target] = time.time() + COOLDOWN
                errors.append(f"{m}: {e}")
                if target != chain[-1]:
                    notify(f"{m} failed: {str(e)[:200]}. Trying the next fallback.")
                continue
            self.cooling.pop(target, None)
            if target != (pid, model):
                notify(f"Answered by fallback {m} ({self.provider(p)['name']}).")
            usage = data.get("usage") or {}
            self.store.run("INSERT INTO usage(ts,model,prompt,completion) VALUES(?,?,?,?)", time.time(), m,
                           usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
            return {"message": data["choices"][0]["message"], "target": f"{p}/{m}", "vision": can_see}
        if blind == len(chain):
            raise NoVision("No model in your chain can read images.")
        raise GatewayError("All models failed.\n" + "\n".join(errors))
