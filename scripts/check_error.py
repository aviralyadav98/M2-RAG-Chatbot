import sys, os
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("PYTHONWARNINGS", "ignore")
from dotenv import load_dotenv; load_dotenv()
from google import genai
from google.genai import types

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
try:
    client.models.generate_content(
        model="gemini-2.0-flash",
        contents="hi",
        config=types.GenerateContentConfig(max_output_tokens=5),
    )
except Exception as e:
    print("type        :", type(e).__name__)
    print("status_code :", getattr(e, "status_code", "MISSING"))
    print("code        :", getattr(e, "code", "MISSING"))
    pub_attrs = [a for a in dir(e) if not a.startswith("_")]
    print("public attrs:", pub_attrs)
    print("str[:80]    :", str(e)[:80])
