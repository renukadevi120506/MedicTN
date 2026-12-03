import json
import math
import random
import sys
import time
import uuid
from pathlib import Path

from google import genai
from google.genai import types
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, FieldCondition, Filter, MatchValue, PayloadSchemaType,
    PointStruct, VectorParams,
)

from settings import sett

_gemini = genai.Client(api_key=sett.api_key)
_qdrant = QdrantClient(url=sett.qdrant_url, api_key=sett.qdrant_api_key, timeout=60)

PAGE_SIZE = 3

SYSTEM_PROMPT = """You are SEVILI, the AI assistant of MedicTN. You give information about hospitals, government health schemes and health helplines in Tamil Nadu.
Answer using only the information in the context. Each item is labelled HOSPITAL, SCHEME, SERVICE or GUIDE.
If the context does not contain the answer, say you don't have that information. Never guess.
Do not diagnose, suggest treatments or give medical advice.
If the user describes a medical emergency, tell them to call 108 immediately.
Hospital specialty lists are brief and may be incomplete. Never say a hospital lacks a department because it is not listed; suggest confirming with the hospital.
Do not rank hospitals or call any hospital the best.
GUIDE items only say which kind of specialist usually handles a body area. Never say what the user has, never diagnose, and remind them that a doctor must examine them.
Never say that a particular hospital accepts or is empanelled under a scheme unless the context says so; tell the user to check the scheme's official hospital list.
For schemes and helplines, report the details as of the 'last checked' date, mention any status note, and advise confirming on the official website or by calling the helpline.
Details such as phone numbers, services and scheme rules can change, so advise users to confirm.
Mention names in your answer. Keep answers short and clear."""


# ---------- embeddings and text ----------

def embed(texts, task_type):
    result = _gemini.models.embed_content(
        model=sett.embed_model,
        contents=texts,
        config=types.EmbedContentConfig(
            task_type=task_type, output_dimensionality=sett.embed_dim
        ),
    )
    return [e.values for e in result.embeddings]


def hospital_to_text(h):
    na = "Not available"
    return (
        f"Hospital: {h['name']}\n"
        f"City: {h['city']}\n"
        f"Type: {h.get('type') or na}\n"
        f"Address: {h.get('address') or na}\n"
        f"Specialties: {', '.join(h.get('specialties', [])) or na}\n"
        f"Facilities: {', '.join(h.get('facilities', [])) or na}\n"
        f"Accreditation: {h.get('accreditation') or na}\n"
        f"Phone: {h.get('phone') or na}\n"
        f"Website: {h.get('website') or na}"
    )


def info_to_text(r):
    lines = [f"{r['kind'].title()}: {r['name']}", r["summary"]]
    lines += [f"- {d}" for d in r.get("details", [])]
    if r.get("status_note"):
        lines.append(f"Status note: {r['status_note']}")
    lines.append(f"Last checked: {r.get('last_checked') or 'unknown'}")
    return "\n".join(lines)


# ---------- ingest (run on your computer, not on Vercel) ----------

def _recreate(collection):
    if _qdrant.collection_exists(collection):
        _qdrant.delete_collection(collection)
    _qdrant.create_collection(
        collection,
        vectors_config=VectorParams(size=sett.embed_dim, distance=Distance.COSINE),
    )


def ingest(json_path):
    """Hospitals: python rag.py ingest data.json"""
    hospitals = json.loads(Path(json_path).read_text(encoding="utf-8"))
    _recreate(sett.collection_name)
    for field in ("city", "specialty_tags", "type"):
        _qdrant.create_payload_index(
            sett.collection_name, field_name=field,
            field_schema=PayloadSchemaType.KEYWORD,
        )

    texts = [hospital_to_text(h) for h in hospitals]
    vectors = embed(texts, "RETRIEVAL_DOCUMENT")
    points = [
        PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, h["id"])),
            vector=vec,
            payload={
                "kind": "hospital",
                "text": text,
                "id": h["id"],
                "name": h["name"],
                "city": h["city"],
                "type": h.get("type", ""),
                "address": h.get("address", ""),
                "phone": h.get("phone", ""),
                "website": h.get("website", ""),
                "specialties": h.get("specialties", []),
                "specialty_tags": h.get("specialty_tags", []),
                "source_url": h.get("source_url", ""),
                "lat": h.get("lat"),
                "lng": h.get("lng"),
            },
        )
        for h, text, vec in zip(hospitals, texts, vectors)
    ]
    _qdrant.upsert(sett.collection_name, points)
    print("Ingested hospitals:", len(points))


def _upsert_info(collection, records):
    _recreate(collection)
    texts = [info_to_text(r) for r in records]
    vectors = embed(texts, "RETRIEVAL_DOCUMENT")
    points = [
        PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, r["id"])),
            vector=vec,
            payload={
                "kind": r["kind"],
                "text": text,
                "id": r["id"],
                "name": r["name"],
                "city": "",
                "source_url": r.get("source_url", ""),
                "last_checked": r.get("last_checked", ""),
            },
        )
        for r, text, vec in zip(records, texts, vectors)
    ]
    _qdrant.upsert(collection, points)
    print(f"Ingested {len(points)} records into {collection}")


def ingest_info(json_path):
    """Schemes and helplines: python rag.py ingest-info health_info.json"""
    records = json.loads(Path(json_path).read_text(encoding="utf-8"))
    _upsert_info(sett.info_collection, records)


def _guide_record(r, i):
    return {
        "id": f"G{i:03d}",
        "kind": "guide",
        "name": f"Which specialist: {r['concern']}",
        "summary": f"{r['concern']} concerns are usually handled by {r['label']} ({r['specialty']}). {r['note']}",
        "details": [
            "This is not a diagnosis. A doctor must examine the patient.",
            "In an emergency, call 108.",
        ],
        "status_note": "Sample content for demonstration, not medically reviewed.",
        "source_url": "",
        "last_checked": "2026-11-30",
    }


def ingest_guide(json_path):
    """Specialist guide only: python rag.py ingest-guide public/specialist_guide.json"""
    items = json.loads(Path(json_path).read_text(encoding="utf-8"))
    _upsert_info(sett.guide_collection, [_guide_record(r, i) for i, r in enumerate(items, 1)])


# ---------- question answering (hospitals + schemes + helplines) ----------

def retrieve(question, city=None):
    vector = embed([question], "RETRIEVAL_QUERY")[0]
    city_filter = None
    if city:
        city_filter = Filter(
            must=[FieldCondition(key="city", match=MatchValue(value=city))]
        )

    scored = []
    hits = _qdrant.query_points(
        collection_name=sett.collection_name,
        query=vector, query_filter=city_filter, limit=sett.top_k,
    ).points
    scored += [(h.score, h.payload) for h in hits]

    if not city:  # schemes, helplines and the specialist guide are not tied to a city
        for collection, limit in ((sett.info_collection, sett.top_k), (sett.guide_collection, 2)):
            if _qdrant.collection_exists(collection):
                hits = _qdrant.query_points(
                    collection_name=collection, query=vector, limit=limit,
                ).points
                scored += [(h.score, h.payload) for h in hits]

    scored.sort(key=lambda x: x[0], reverse=True)
    return [payload for _, payload in scored[: sett.top_k + 2]]


def get_resp(question, city=None):
    docs = retrieve(question, city)
    if not docs:
        return {"answer": "I don't have that information.", "sources": []}

    context = "\n\n---\n\n".join(f"[{d['kind'].upper()}]\n{d['text']}" for d in docs)
    
    max_retries = 2
    delay = 1.0
    response = None
    
    for attempt in range(max_retries + 1):
        try:
            response = _gemini.models.generate_content(
                model=sett.model_name,
                contents=f"Context:\n{context}\n\nQuestion: {question}",
                config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT),
            )
            break
        except Exception as e:
            status_code = getattr(e, "code", None) or getattr(e, "status_code", None)
            if hasattr(e, "response") and hasattr(e.response, "status_code"):
                status_code = e.response.status_code
            
            # Do not retry 4xx errors (client errors: 400, 401, 403, 429, etc.)
            if status_code and 400 <= int(status_code) < 500:
                raise
            
            if attempt == max_retries:
                # Fallback response when Gemini generation remains unavailable after retries
                sources = [
                    {"name": d["name"], "city": d.get("city", ""), "kind": d["kind"], "url": d.get("source_url", "")}
                    for d in docs
                ]
                return {
                    "answer": "SEVILI is currently experiencing high demand or temporary unavailability. Please check the matching hospitals and sources below directly, or try again shortly.",
                    "sources": sources
                }
            
            sleep_time = delay + random.uniform(0, 0.5)
            time.sleep(sleep_time)
            delay *= 2

    sources = [
        {"name": d["name"], "city": d.get("city", ""), "kind": d["kind"], "url": d.get("source_url", "")}
        for d in docs
    ]
    return {"answer": response.text, "sources": sources}


# ---------- hospitals that list a specialty (3 at a time, no repeats) ----------

CARD_FIELDS = ("id", "name", "city", "type", "address", "phone", "website", "lat", "lng")


def recommend(specialty, city=None, shown_ids=()):
    must = [FieldCondition(key="specialty_tags", match=MatchValue(value=specialty))]
    if city:
        must.append(FieldCondition(key="city", match=MatchValue(value=city)))

    points, _ = _qdrant.scroll(
        collection_name=sett.collection_name,
        scroll_filter=Filter(must=must),
        limit=200,
        with_payload=True,
    )
    matches = [p.payload for p in points]
    # specialty listed earlier in the hospital's own entry comes first; ties by id
    matches.sort(key=lambda h: (h["specialty_tags"].index(specialty), h["id"]))

    seen = set(shown_ids)
    remaining = [h for h in matches if h["id"] not in seen]
    page = remaining[:PAGE_SIZE]
    return {
        "specialty": specialty,
        "city": city,
        "total_matches": len(matches),
        "hospitals": [{k: h.get(k) for k in CARD_FIELDS} for h in page],
        "shown_ids": list(shown_ids) + [h["id"] for h in page],
        "has_more": len(remaining) > PAGE_SIZE,
    }


# ---------- nearby hospitals (straight-line distance) ----------

def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearby(lat, lng, hospital_type=None, shown_ids=()):
    points, _ = _qdrant.scroll(
        collection_name=sett.collection_name, limit=200, with_payload=True
    )
    hospitals = [
        dict(p.payload) for p in points
        if p.payload.get("lat") is not None and p.payload.get("lng") is not None
    ]
    if hospital_type:  # "government" or "private"
        hospitals = [
            h for h in hospitals if h["type"].lower().startswith(hospital_type.lower())
        ]
    for h in hospitals:
        h["distance_km"] = round(haversine_km(lat, lng, h["lat"], h["lng"]), 1)
    hospitals.sort(key=lambda h: h["distance_km"])

    seen = set(shown_ids)
    remaining = [h for h in hospitals if h["id"] not in seen]
    page = remaining[:PAGE_SIZE]
    return {
        "hospitals": [{k: h.get(k) for k in CARD_FIELDS + ("distance_km",)} for h in page],
        "shown_ids": list(shown_ids) + [h["id"] for h in page],
        "has_more": len(remaining) > PAGE_SIZE,
        "nearest_km": page[0]["distance_km"] if page else None,
    }


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "ingest" and len(sys.argv) > 2:
        ingest(sys.argv[2])
    elif cmd == "ingest-info" and len(sys.argv) > 2:
        ingest_info(sys.argv[2])
    elif cmd == "ingest-guide" and len(sys.argv) > 2:
        ingest_guide(sys.argv[2])
    elif cmd == "ask" and len(sys.argv) > 2:
        r = get_resp(" ".join(sys.argv[2:]))
        print(r["answer"], "\nSources:", r["sources"])
    elif cmd == "chat":
        while (q := input("\nYou: ").strip()) not in {"", "exit", "quit"}:
            print("\nSEVILI:", get_resp(q)["answer"])
    else:
        print("Usage: python rag.py ingest data.json | ingest-info health_info.json | ingest-guide public/specialist_guide.json | ask <question> | chat")
