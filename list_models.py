"""List the Gemini models YOUR API key can use for generateContent.

Google retires model IDs over time, so the names in .env can go stale (you'll
see a 404 "model ... is no longer available"). Run this to see valid names:

    python list_models.py

Then copy a flash/pro name it prints (WITHOUT the "models/" prefix) into your
.env as CHEAP_MODEL / MID_MODEL / STRONG_MODEL.
"""

from __future__ import annotations

from incidentiq.config import settings


def main() -> None:
    key = settings.google_api_key
    if not key:
        print("No GOOGLE_API_KEY found in .env / environment.")
        return
    try:
        from google import genai
    except ImportError:
        print("google-genai not installed. Run: pip install langchain-google-genai")
        return

    client = genai.Client(api_key=key)
    print("Models your key can use for text generation:\n")
    for m in client.models.list():
        name = getattr(m, "name", str(m))
        actions = (getattr(m, "supported_actions", None)
                   or getattr(m, "supported_generation_methods", None) or [])
        if not actions or "generateContent" in actions:
            # Strip the "models/" prefix — that's the id you put in .env.
            print("  " + name.replace("models/", ""))


if __name__ == "__main__":
    main()
