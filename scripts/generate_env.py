"""Create .env from .env.example with freshly generated secrets (never overwrites an existing .env)."""
import base64
import os
import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
target = root / ".env"
if target.exists() and "--force" not in sys.argv:
    sys.exit(".env already exists; pass --force to regenerate (this invalidates encrypted data).")

values = {
    "SECRET_KEY": secrets.token_urlsafe(48),
    "ENCRYPTION_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
    "FINGERPRINT_KEY": secrets.token_urlsafe(48),
    "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
}
model = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--model=")), None)
lines = []
for line in (root / ".env.example").read_text().splitlines():
    key = line.split("=", 1)[0]
    if key in values:
        line = f"{key}={values[key]}"
    elif key == "DEFAULT_LLM_MODEL" and model:
        line = f"{key}={model}"
    lines.append(line)
target.write_text("\n".join(lines) + "\n")
print(f"wrote {target}")
