import os
import json
import math
from dotenv import load_dotenv
load_dotenv()
KEY=os.getenv("GEMINI_API_KEY","").strip()
MODEL=os.getenv("GEMINI_MODEL","gemini-2.0-flash")
EMBED_MODEL=os.getenv("GEMINI_EMBED_MODEL","text-embedding-004")
GOOGLE_MAPS_API_KEY=os.getenv("GOOGLE_MAPS_API_KEY","").strip()
OPENCLIP_MODEL=os.getenv("OPENCLIP_MODEL","ViT-B-32")
OPENCLIP_PRETRAINED=os.getenv("OPENCLIP_PRETRAINED","openai")
DB_URL=os.getenv("DATABASE_URL","sqlite:///./lost_found.db")
DEMO_MODE_ENABLED=os.getenv(
    "DEMO_MODE_ENABLED",
    "true" if DB_URL.startswith("sqlite") else "false",
).strip().lower()=="true"
ORIGINS=[x.strip() for x in os.getenv("CORS_ORIGINS","http://localhost:5173").split(",")]
SMTP_HOST=os.getenv("SMTP_HOST","").strip()
SMTP_PORT=int(os.getenv("SMTP_PORT","587"))
SMTP_USERNAME=os.getenv("SMTP_USERNAME","").strip()
SMTP_PASSWORD=os.getenv("SMTP_PASSWORD","").strip()
SMTP_FROM=os.getenv("SMTP_FROM","").strip()
SUPABASE_URL=os.getenv("SUPABASE_URL","").strip().rstrip("/")
SUPABASE_ANON_KEY=os.getenv("SUPABASE_ANON_KEY","").strip()
SUPABASE_RLS_ENABLED=os.getenv("SUPABASE_RLS_ENABLED","true").strip().lower()=="true"
SUPABASE_STORAGE_ENABLED=os.getenv("SUPABASE_STORAGE_ENABLED","true").strip().lower()=="true"
REDIS_URL=os.getenv("REDIS_URL","").strip()
SENTENCE_TRANSFORMER_MODEL=os.getenv("SENTENCE_TRANSFORMER_MODEL","sentence-transformers/all-MiniLM-L6-v2").strip()
LOCATION_RADIUS_KM=float(os.getenv("LOCATION_RADIUS_KM","25"))
AMBIGUOUS_SCORE_MARGIN=float(os.getenv("AMBIGUOUS_SCORE_MARGIN","5"))
MATCH_WEIGHTS={
    "visual":0.40,
    "description":0.30,
    "location":0.15,
    "time":0.10,
    "category":0.05,
}
_weights=os.getenv("MATCH_WEIGHTS","").strip()
if _weights:
    parsed=json.loads(_weights)
    if not isinstance(parsed, dict) or set(parsed) != set(MATCH_WEIGHTS):
        raise ValueError("MATCH_WEIGHTS must define non-negative visual, description, location, time, and category weights")
    try:
        values={key:float(value) for key,value in parsed.items()}
    except (TypeError, ValueError) as exc:
        raise ValueError("MATCH_WEIGHTS values must be finite non-negative numbers") from exc
    if any(not math.isfinite(value) or value<0 for value in values.values()):
        raise ValueError("MATCH_WEIGHTS values must be finite non-negative numbers")
    total=sum(values.values())
    if total <= 0:
        raise ValueError("MATCH_WEIGHTS must have a positive sum")
    MATCH_WEIGHTS={key:value/total for key,value in values.items()}
if LOCATION_RADIUS_KM <= 0 or not math.isfinite(LOCATION_RADIUS_KM):
    raise ValueError("LOCATION_RADIUS_KM must be a positive finite number")
if AMBIGUOUS_SCORE_MARGIN < 0 or not math.isfinite(AMBIGUOUS_SCORE_MARGIN):
    raise ValueError("AMBIGUOUS_SCORE_MARGIN must be a non-negative finite number")
