import os
from pathlib import Path
from dotenv import load_dotenv

# On Vercel there is no .env file; values come from the Environment Variables settings.
load_dotenv(Path(__file__).resolve().parent / ".env")


class Settings:
    api_key = os.getenv("GEMINI_API_KEY")
    model_name = os.getenv("MODEL_NAME", "gemini-3.6-flash")
    embed_model = os.getenv("EMBED_MODEL", "gemini-embedding-001")
    embed_dim = int(os.getenv("EMBED_DIM", "768"))
    collection_name = os.getenv("COLLECTION_NAME", "medictn_hospitals")
    info_collection = os.getenv("INFO_COLLECTION", "medictn_info")
    guide_collection = os.getenv("GUIDE_COLLECTION", "medictn_guide")
    top_k = int(os.getenv("TOP_K", "4"))
    qdrant_url = os.getenv("QDRANT_URL", "").strip()
    qdrant_api_key = os.getenv("QDRANT_API_KEY", "").strip()


sett = Settings()
