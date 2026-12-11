"""FastAPI app: serves the UI and the analysis API."""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import analyze
from app.youtube import download_audio, temp_workdir, validate_url

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_DIR = os.path.join(tempfile.gettempdir(), "music-transcription-jobs")
os.makedirs(JOBS_DIR, exist_ok=True)

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
ALLOWED_EXT = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac"}

app = FastAPI(title="Music Transcription Tool", version="0.1.0")


class AnalyzeRequest(BaseModel):
    url: str


def _result_payload(result: analyze.AnalysisResult, job_id: str) -> dict:
    return {
        "job_id": job_id,
        "genre": result.genre,
        "key": result.key,
        "key_confidence": result.key_confidence,
        "bpm": result.bpm,
        "bpm_note": result.bpm_note,
        "chords": result.chords,
        "piano_notes": result.piano_notes[:2000],
        "piano_note_count": len(result.piano_notes),
        "piano_method": result.piano_method,
        "duration": result.duration,
        "truncated": result.truncated,
        "midi_url": f"/api/midi/{job_id}",
    }


def _save_midi(result: analyze.AnalysisResult, job_id: str) -> None:
    data = analyze.notes_to_midi_bytes(result.piano_notes, result.duration)
    with open(os.path.join(JOBS_DIR, f"{job_id}.mid"), "wb") as f:
        f.write(data)


def _run_analysis(wav_path: str) -> analyze.AnalysisResult:
    y, sr = analyze.load_audio(wav_path)
    return analyze.analyze_audio(y, sr, wav_path=wav_path)


@app.get("/api/health")
def health():
    return {"ok": True, "version": "0.1.0"}


@app.post("/api/analyze")
def analyze_url(req: AnalyzeRequest):
    try:
        validate_url(req.url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    workdir = temp_workdir()
    try:
        try:
            wav = download_audio(req.url, workdir.name)
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e))
        result = _run_analysis(wav)
    finally:
        workdir.cleanup()
    job_id = uuid.uuid4().hex[:12]
    _save_midi(result, job_id)
    return _result_payload(result, job_id)


@app.post("/api/analyze-file")
async def analyze_file(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"不支援的格式 {ext}，請用 wav / mp3 / flac / ogg / m4a")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "檔案太大，上限 50 MB")
    tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
    try:
        tmp.write(data)
        tmp.close()
        result = _run_analysis(tmp.name)
    finally:
        os.unlink(tmp.name)
    job_id = uuid.uuid4().hex[:12]
    _save_midi(result, job_id)
    return _result_payload(result, job_id)


@app.get("/api/midi/{job_id}")
def get_midi(job_id: str):
    path = os.path.join(JOBS_DIR, f"{job_id}.mid")
    if not os.path.isfile(path) or ".." in job_id:
        raise HTTPException(404, "找不到這個 MIDI")
    return FileResponse(path, media_type="audio/midi",
                        filename=f"piano-{job_id}.mid")


# Static UI (must be mounted last so /api/* wins)
app.mount("/", StaticFiles(directory=os.path.join(BASE, "static"), html=True),
          name="static")


@app.exception_handler(Exception)
async def _unhandled(request, exc):  # noqa: ARG001
    return JSONResponse({"detail": f"分析失敗：{exc}"}, status_code=500)
