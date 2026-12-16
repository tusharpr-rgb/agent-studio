"""OpenAI-compatible providers (the local AI Gateway by default) and vision detection."""
import base64
import io

import httpx

GATEWAY = {"id": "gateway", "name": "Local AI Gateway", "base_url": "http://127.0.0.1:4000/v1"}
SERVICE = "AgentStudio"


class GatewayError(Exception):
    pass


class Keys:
    """API keys live in Windows Credential Manager via keyring; never returned to the UI."""

    def __init__(self):
        self.fallback = {}

    def set(self, pid, key):
        try:
            import keyring
            keyring.set_password(SERVICE, pid, key)
        except Exception:
            self.fallback[pid] = key  # memory only; never written to disk

    def get(self, pid):
        try:
            import keyring
            return keyring.get_password(SERVICE, pid) or self.fallback.get(pid)
        except Exception:
            return self.fallback.get(pid)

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

    def providers(self):
        saved = self.store.get("providers", [])
        if not any(p["id"] == "gateway" for p in saved):
            saved = [GATEWAY, *saved]
        return [{**p, "has_key": bool(self.keys.get(p["id"]))} for p in saved]

    def save_provider(self, pid, name, base_url, key=None):
        if not base_url.startswith(("http://", "https://")):
            raise GatewayError("Base URL must start with http:// or https://")
        clean = [{k: p[k] for k in ("id", "name", "base_url")} for p in self.providers() if p["id"] != pid]
        clean.append({"id": pid, "name": name, "base_url": base_url.rstrip("/")})
        self.store.set("providers", clean)
        if key:
            self.keys.set(pid, key)

    def delete_provider(self, pid):
        if pid != "gateway":
            self.store.set("providers", [p for p in self.store.get("providers", []) if p["id"] != pid])
        self.keys.delete(pid)

    def _client(self, pid, timeout=300):
        provider = next((p for p in self.providers() if p["id"] == pid), None)
        if not provider:
            raise GatewayError(f"Unknown provider: {pid}")
        key = self.keys.get(pid)
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        return httpx.AsyncClient(base_url=provider["base_url"].rstrip("/") + "/", headers=headers,
                                 timeout=timeout, trust_env=False if "127.0.0.1" in provider["base_url"] else True)

    async def _call(self, pid, method, url, **kw):
        try:
            async with self._client(pid) as client:
                r = await client.request(method, url, **kw)
        except httpx.HTTPError as e:
            raise GatewayError(f"Cannot reach the provider ({type(e).__name__}). Is the AI Gateway running?") from e
        if r.status_code >= 400:
            raise GatewayError(f"Provider returned {r.status_code}: {r.text[:600]}")
        return r.json()

    async def models(self, pid):
        data = await self._call(pid, "GET", "models")
        cache = self.store.get("vision", {})
        info = {}
        try:  # LiteLLM-style capability metadata, when the gateway offers it
            for item in (await self._call(pid, "GET", "model/info")).get("data", []):
                flag = (item.get("model_info") or {}).get("supports_vision")
                if flag is not None:
                    info[item.get("model_name")] = bool(flag)
        except (GatewayError, ValueError):
            pass
        return [{"id": m["id"], "vision": cache.get(f"{pid}/{m['id']}", info.get(m["id"]))}
                for m in data.get("data", [])]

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
        try:
            reply = await self.chat(pid, model, msg)
            result = code in (reply["message"].get("content") or "")
        except GatewayError as e:
            if not any(w in str(e).lower() for w in ("image", "vision", "multimodal")):
                raise
            result = False
        self.set_vision(pid, model, result)
        return result

    async def chat(self, pid, model, messages, tools=None):
        body = {"model": model, "messages": messages}
        if tools:
            body["tools"] = tools
        data = await self._call(pid, "POST", "chat/completions", json=body)
        if not data.get("choices"):
            raise GatewayError("Provider returned no choices.")
        usage = data.get("usage") or {}
        import time
        self.store.run("INSERT INTO usage(ts,model,prompt,completion) VALUES(?,?,?,?)", time.time(), model,
                       usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
        return {"message": data["choices"][0]["message"], "usage": usage}
