
import base64
import json
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Query

app = FastAPI()

ARCHIVE = "https://archive.org"

MANIFEST = {
    "id": "in.kouzu.archive.lossless",
    "name": "Archive Lossless",
    "version": "1.0.0",
    "description": "Original WAV and FLAC music from Internet Archive",
    "resources": ["search", "stream"],
    "allowDownloads": 0
}


@app.get("/")
@app.get("/manifest.json")
def manifest():
    return MANIFEST


def encode_track(identifier, filename):
    data = json.dumps([identifier, filename]).encode()
    return base64.urlsafe_b64encode(data).decode()


def decode_track(track_id):
    try:
        data = base64.urlsafe_b64decode(track_id.encode())
        return json.loads(data)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid track ID")


async def get_metadata(identifier):
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(
            f"{ARCHIVE}/metadata/{identifier}"
        )
        response.raise_for_status()
        return response.json()


def original_lossless_files(metadata):
    results = []

    if metadata.get("metadata", {}).get(
        "access-restricted-item"
    ) == "true":
        return results

    for file in metadata.get("files", []):
        name = file.get("name", "")
        fmt = file.get("format", "").lower()
        source = file.get("source", "").lower()

        if file.get("private") == "true":
            continue

        if source != "original":
            continue

        if fmt not in ("flac", "wave", "wav"):
            continue

        if not name.lower().endswith((".flac", ".wav")):
            continue

        results.append(file)

    return results


@app.get("/search")
async def search(q: str = Query(...)):
    params = {
        "q": f'mediatype:audio AND subject:music AND "{q}"',
        "fl[]": ["identifier", "title"],
        "rows": 30,
        "output": "json"
    }

    tracks = []

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{ARCHIVE}/advancedsearch.php",
            params=params
        )
        response.raise_for_status()
        items = response.json().get("response", {}).get("docs", [])

    for item in items:
        identifier = item.get("identifier")
        if not identifier:
            continue

        try:
            metadata = await get_metadata(identifier)
            files = original_lossless_files(metadata)

            if not files:
                continue

            audio = files[0]
            info = metadata.get("metadata", {})

            tracks.append({
                "id": encode_track(identifier, audio["name"]),
                "title": info.get("title", item.get("title", "Unknown")),
                "artist": info.get("creator", "Unknown Artist"),
                "album": info.get("album", ""),
                "duration": int(float(audio.get("length", 0))),
                "format": audio["format"].lower(),
                "audioQuality": "LOSSLESS"
            })

        except Exception:
            continue

    return {"tracks": tracks}


@app.get("/stream/{track_id}")
async def stream(track_id: str):
    identifier, filename = decode_track(track_id)

    metadata = await get_metadata(identifier)
    files = original_lossless_files(metadata)

    audio = next(
        (f for f in files if f.get("name") == filename),
        None
    )

    if not audio:
        raise HTTPException(status_code=404, detail="Original audio unavailable")

    url = (
        f"{ARCHIVE}/download/{quote(identifier, safe='')}/"
        f"{quote(filename, safe='')}"
    )

    codec = "flac" if filename.lower().endswith(".flac") else "wav"

    return {
        "url": url,
        "format": codec,
        "quality": "Original Lossless",
        "codec": codec,
        "container": codec,
        "manifest": "none",
        "encrypted": False
    }
  
