"""Secret-file protection, path sandboxing, output redaction and command risk rules."""
import os
import re
from pathlib import Path

SKIP_DIRS = {".agent-backups", ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", "release"}
EXAMPLE_ENV = re.compile(r"\.env\.(example|sample|template)$", re.I)
SECRET_NAME = re.compile(
    r"^(\.env(\..*)?|.*\.env|.*\.(pem|key|pfx|p12|ppk|kdbx|keystore|jks)|id_(rsa|dsa|ecdsa|ed25519).*|"
    r"credentials(\.json)?|secrets?\.(json|ya?ml|toml)|\.netrc|\.pgpass|\.npmrc|\.pypirc|"
    r"service[-_]account.*\.json|login data|cookies|key4\.db|logins\.json)$", re.I)
SECRET_DIRS = {".ssh", ".aws", ".azure", ".gnupg", ".kube"}

REDACTIONS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "[REDACTED PRIVATE KEY]"),
    (re.compile(r"\b(sk-[A-Za-z0-9_\-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,})"), "[REDACTED KEY]"),
    (re.compile(r"(\b[a-z][a-z0-9+.\-]*://[^\s:/@]+:)[^\s@/]+(@)", re.I), r"\1[REDACTED]\2"),
    (re.compile(r"""(?i)\b((?:password|passwd|secret|api[_-]?key|access[_-]?token)["']?\s*[:=]\s*["'])[^"'\n]{4,}(["'])"""), r"\1[REDACTED]\2"),
]

# Commands that may never run, whatever the user clicks.
BLOCKED_CMD = [
    r"(^|[\s\"'=/\\<>])\.env(?!\.(example|sample|template))(\b|\.)", r"\bid_(rsa|ed25519|ecdsa)\b", r"\.(pem|pfx|p12|ppk|kdbx)\b",
    r"[/\\]\.(ssh|aws|gnupg|azure)\b", r"login data|key4\.db|logins\.json", r"\bcmdkey\b|\bvaultcmd\b|mimikatz",
    r"(^|[;&|]\s*)(printenv|env|set)\s*($|[;&|])", r"\b(get-childitem|gci|dir|ls)\s+env:",
    r"Set-MpPreference|DisableRealtimeMonitoring|EnableLUA",
]
# Commands that always need a fresh approval ("allow for session" is not offered).
RISKY_CMD = re.compile(
    r"\brm\s+-[a-z]*[rf]|\bdel\b|\brmdir\b|\brd\b|remove-item|\bformat\b|\bshutdown\b|\brestart-computer\b|\bdiskpart\b|"
    r"\breg(\.exe)?\s+(add|delete|import)|\brunas\b|start-process.*runas|set-executionpolicy|\bwinget\b|\bchoco\b|\bscoop\b|"
    r"\bmsiexec\b|\bsc(\.exe)?\s+(create|delete|stop|start|config)|\bnet\s+(user|start|stop|localgroup)|\bschtasks\b|"
    r"(npm|pnpm|yarn)\s+.*(-g\b|--global|global\s+add)|apt(-get)?\s+install|\bsudo\b|\btaskkill\b|\bstop-service\b|"
    r"git\s+(push|reset\s+--hard|clean)|drop\s+(database|table|schema)|truncate\s+table|migrate\s+reset", re.I)


class Denied(Exception):
    pass


def is_secret(path) -> bool:
    p = Path(path)
    if any(part.lower() in SECRET_DIRS for part in p.parts):
        return True
    name = p.name
    if EXAMPLE_ENV.search(name):
        return False
    return bool(SECRET_NAME.match(name))


def safe_path(root, rel) -> Path:
    """Resolve rel inside root. Rejects escapes (including via symlinks) and secret files."""
    if not root:
        raise Denied("Open a project first.")
    root = Path(root).resolve()
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise Denied(f"Path is outside the approved project: {rel}")
    if is_secret(target.relative_to(root)) or is_secret(rel):
        raise Denied(f"Protected secret file, access refused: {rel}")
    return target


def redact(text: str) -> str:
    for pattern, repl in REDACTIONS:
        text = pattern.sub(repl, text)
    return text


def check_command(cmd: str) -> bool:
    """Raise if forbidden; return True if risky."""
    for pattern in BLOCKED_CMD:
        if re.search(pattern, cmd, re.I):
            raise Denied("Command refused: it could expose secrets or weaken Windows security.")
    return bool(RISKY_CMD.search(cmd))


def clean_env() -> dict:
    bad = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AGENT_", re.I)
    env = {k: v for k, v in os.environ.items() if not bad.search(k)}
    if any(k.startswith("GIT_CONFIG_KEY") for k in os.environ):  # drop the whole set, never half of it
        env = {k: v for k, v in env.items() if not k.startswith("GIT_CONFIG_")}
    return env
