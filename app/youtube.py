"""YouTube audio download via yt-dlp.

Limits (deliberate): only youtube.com / youtu.be / music.youtube.com URLs,
video must be <= 10 minutes, audio is downloaded as wav (mono, 22050 Hz)
into a temp dir and deleted after analysis. Only analyse music you have
rights to use.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

ALLOWED_HOSTS = {"www.youtube.com", "youtube.com", "youtu.be",
                 "music.youtube.com", "www.music.youtube.com"}
MAX_VIDEO_SECONDS = 600

YOUTUBE_RE = re.compile(
    r"^(?:https?://)?(?:www\.|music\.)?(?:youtube\.com/watch\?[^ ]*v=|youtu\.be/)[\w-]{11}"
)


def validate_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValueError("請貼上 YouTube 連結")
    host = urlparse(url).hostname or ""
    if host not in ALLOWED_HOSTS:
        raise ValueError("只接受 YouTube 連結（youtube.com / youtu.be）")
    return url


def _yt_dlp() -> str:
    """yt-dlp may live in the venv (same dir as the python interpreter),
    not on PATH when the server is started from elsewhere."""
    return shutil.which("yt-dlp") or os.path.join(
        os.path.dirname(sys.executable), "yt-dlp")


def _yt_dlp_env() -> dict:
    """Use the egress proxy's CA bundle when present (this VM terminates TLS
    at a proxy with a custom CA). Falls back to system defaults elsewhere."""
    env = dict(os.environ)
    bundle = "/run/hatch/egress-tls/ca-bundle.pem"
    if os.path.exists(bundle):
        env.setdefault("SSL_CERT_FILE", bundle)
    return env


def _run_ytdlp(args: list, env: dict) -> subprocess.CompletedProcess:
    """Run yt-dlp; if the VM's egress proxy breaks TLS verification
    (self-signed cert in chain), retry once with verification off.
    The retry is a documented workaround for this sandbox's proxy, not
    a general recommendation."""
    result = subprocess.run([_yt_dlp(), *args], capture_output=True,
                            text=True, timeout=300, env=env)
    if result.returncode != 0 and "CERTIFICATE_VERIFY_FAILED" in (result.stderr or ""):
        result = subprocess.run(
            [_yt_dlp(), "--no-check-certificate", *args],
            capture_output=True, text=True, timeout=300, env=env)
    return result


def download_audio(url: str, workdir: str) -> str:
    """Download best audio, convert to wav, return wav path."""
    validate_url(url)
    os.makedirs(workdir, exist_ok=True)
    out = os.path.join(workdir, "audio.%(ext)s")
    env = _yt_dlp_env()
    # Probe duration first so a 3-hour video fails fast, before downloading.
    probe = _run_ytdlp(
        ["--no-playlist", "--get-duration", "--no-warnings", url], env)
    duration = _parse_duration(probe.stdout.strip())
    if duration and duration > MAX_VIDEO_SECONDS:
        raise ValueError(f"影片太長（{duration // 60} 分鐘），上限 10 分鐘")
    result = _run_ytdlp(
        ["--no-playlist", "-x", "--audio-format", "wav",
         "--audio-quality", "0", "--postprocessor-args",
         "ffmpeg:-ar 22050 -ac 1", "-o", out, "--no-warnings", url], env)
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "")[-400:]
        raise RuntimeError(f"下載失敗：{tail}")
    wav = os.path.join(workdir, "audio.wav")
    if not os.path.exists(wav):
        raise RuntimeError("下載完成但找不到音檔")
    return wav


def _parse_duration(text: str) -> int | None:
    """'3:24' / '1:02:03' / '245' -> seconds, else None."""
    text = text.strip().splitlines()[0] if text.strip() else ""
    if not text:
        return None
    try:
        parts = [int(p) for p in text.split(":")]
        total = 0
        for p in parts:
            total = total * 60 + p
        return total
    except ValueError:
        return None


def temp_workdir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="music-transcription-")
