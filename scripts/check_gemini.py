"""LOCAL-ONLY: confirm your GEMINI_API_KEY works and that the configured model is available to it.
Lists models (no content generation, no prompt data sent). The key is read from the environment / .env only.

Usage: .venv/bin/python scripts/check_gemini.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import get_settings  # noqa: E402


def main():
    s = get_settings()
    if not s.gemini_api_key:
        sys.exit("GEMINI_API_KEY is not set (add it to clinsure-ai/.env, which is git-ignored). Nothing was sent.")
    from google import genai
    from google.genai import errors, types
    client = genai.Client(api_key=s.gemini_api_key, http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)))
    try:
        names = sorted(m.name.removeprefix("models/") for m in client.models.list()
                       if "generateContent" in (m.supported_actions or []))
    except errors.APIError as e:
        sys.exit(f"Gemini rejected the request (HTTP {e.code} {e.status}). Check that the key is valid and the API is enabled.")
    flash = [n for n in names if "flash" in n]
    print("Flash models available to this key:", ", ".join(flash) or "(none)")
    ok = s.gemini_model in names
    print(f"Configured GEMINI_MODEL={s.gemini_model}: {'AVAILABLE' if ok else 'NOT AVAILABLE - set GEMINI_MODEL to one of the names above'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
