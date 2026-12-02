# MedicTN
SEVILI, the MedicTN AI assistant, answers questions about hospitals, health schemes and helplines in Tamil Nadu.
Flask + Gemini + Qdrant + plain HTML/CSS/JS. Course project with sample data.

## Setup
1. `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and fill in all values (GEMINI_API_KEY, MODEL_NAME, QDRANT_URL, QDRANT_API_KEY, SECRET_KEY, GOOGLE_CLIENT_ID).
3. Google Cloud: OAuth client of type "Web application", with Authorized JavaScript origins `http://localhost` and `http://localhost:5000`.
4. Load the data (run once, and again whenever a file changes):
   - `python rag.py ingest data.json`
   - `python rag.py ingest-info health_info.json`
   - `python rag.py ingest-guide public/specialist_guide.json`
5. `flask --app app run`, then open http://localhost:5000 in Chrome or Edge.

Optional: `pip install geopy` then `python geocode.py` adds missing hospital coordinates.

## Pages
- `/login.html`: separate sign-in page (Google, then create username and password, then confirm).
- `/`: the SEVILI chatbot page. It opens only after sign-in.

## Sign-in
Google sign-in first. On the first visit you create a username and password, then confirm with them. On later visits you sign in with Google and confirm with the same username and password. On Vercel the SQLite file is read-only, so sign-in switches off unless DATABASE_URL points to a hosted database.

## Notes
Data comes from a curated 2026 directory and public pages. It is not a ranking and can go out of date.
SEVILI gives information, not medical advice. The specialist guide is sample content, not medically reviewed.
Never commit `.env`.
