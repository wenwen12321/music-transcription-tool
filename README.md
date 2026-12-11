# Music Transcription Tool — YouTube 音樂分析工具

貼上 YouTube 連結（或上傳音檔），分析音樂類型、調性、速度（BPM）、和弦進行，並轉寫成鋼琴音符 / 鋼琴譜（MIDI + 鋼琴捲軸 + 五線譜）。

> **誠實聲明（請先讀）**：這是 v1 工具，結果都是「估計」，不是樂譜出版等級的正確答案。
> - 調性 / BPM / 和弦：用 chroma（色度）分析推估，錄音品質好、樂器單純時較準。
> - 音樂類型：用速度、音色、和弦複雜度等特徵做的啟發式推估，只供參考。
> - 鋼琴轉譜：v1 預設使用 **chroma-based fallback**（見下方），不是 Basic Piano Transcription 模型。有人聲、多樂器、混音複雜的歌，轉出來的音符會比較亂，只能當練習參考。
> - Basic Pitch 是可選的：如果環境有安裝 `basic-pitch`，程式會優先用它轉譜；沒有安裝時自動用 fallback，不會假裝用了模型。

## 功能

- YouTube 連結分析（yt-dlp 下載音訊）
- 音檔上傳分析（wav / mp3 / flac / ogg / m4a）
- 音樂類型估計、調性（大調 / 小調）、BPM、和弦時間軸
- 鋼琴轉譜：MIDI 下載、鋼琴捲軸（piano roll）、五線譜（VexFlow，需連網載入 CDN；離線時仍有鋼琴捲軸）
- 全部中文介面

## 限制

- **YouTube / 版權**：請只分析你有權利使用的音樂（自己的作品、已授權、或公開授權的音樂）。下載 YouTube 音訊受 YouTube 服務條款與版權法限制，本工具不提供規避版權的方法，不儲存下載的音訊，分析完即刪除。影片長度上限 10 分鐘，分析時最多取前 3 分鐘。
- **鋼琴譜準確度**：v1 的 fallback 是從 chroma 與頻譜峰值推估音高，無法分離人聲與多種樂器，也無法正確判斷八度與和聲層次。純鋼琴、單旋律的錄音效果最好；流行歌、搖滾、電子樂的效果會明顯變差。
- **和弦**：只辨識大 / 小 / 屬七 / 大七 / 小七 / sus4 / 減和弦，轉位與複雜爵士和弦可能被簡化。
- **類型**：啟發式估計，不是分類模型，信心度低時會直接說「不確定」。

## 安裝

需求：Python 3.10+、ffmpeg（yt-dlp 轉檔用）。

```bash
git clone https://github.com/wenwen12321/music-transcription-tool.git
cd music-transcription-tool
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> Basic Pitch（可選，較重，需要 TensorFlow）：`pip install basic-pitch`
> 安裝後程式會自動偵測並優先使用；不裝也不影響啟動。

## 執行

```bash
source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

瀏覽器打開 http://127.0.0.1:8000 ，貼上 YouTube 連結或上傳音檔即可。

## 實測（2026-12-11）

詳見 `tests/yiruma-test-2026-12-11.md`。用 Yiruma《River Flows in You》（https://youtu.be/7maJOI3QMu0）實測：
調性 **A 大調**（正確）、速度 **71.8 BPM**（正確，原始偵測兩倍速已自動修正）、類型 **古典**（方向正確、信心度低 0.29）、和弦大致抓到 A–E–F#m–D 家族但段數偏多、鋼琴譜 1010 音為粗略草稿。
另有合成樣本測試（`pytest` 2 項通過）。

## 測試

```bash
source .venv/bin/activate
python scripts/generate_sample.py   # 產生 sample/sample.wav（C–Am–F–G，120 BPM 合成鋼琴音）
python -m pytest tests/ -v
```

測試會對合成樣本跑完整分析，並檢查：調性為 C 大調、和弦包含 C / Am / F / G、BPM 接近 120。

## 專案結構

```
app/
  main.py        FastAPI 入口、靜態檔案、API 路由
  analyze.py     核心分析：調性、BPM、和弦、類型、鋼琴轉譜、MIDI
  youtube.py     yt-dlp 下載（只接受 YouTube 網域、長度上限）
static/
  index.html     中文單頁介面
  app.js         前端邏輯、鋼琴捲軸、VexFlow 五線譜
  style.css
scripts/
  generate_sample.py   產生測試用合成音檔
tests/
  test_analysis.py     合成樣本分析測試
sample/
  sample.wav     （測試產生，非 repo 內建）
```

## API

- `GET /` — 網頁介面；`GET /api/health` — 健康檢查
- `POST /api/analyze` — JSON `{"url": "https://www.youtube.com/watch?v=..."}`，回傳分析結果 + `job_id`
- `POST /api/analyze-file` — multipart `file` 上傳
- `GET /api/midi/{job_id}` — 下載該次分析的 MIDI

分析結果 JSON 欄位：`genre`（含 confidence 與 note）、`key`（如 `C 大調`）、`bpm`、`chords`（`[{start, end, chord}]`）、`piano_notes`（`[{start, end, midi, note, velocity}]`）、`piano_method`（`basic-pitch` 或 `chroma-fallback`）、`duration`、`truncated`。

## 未來可做（v2）

- 接入 Basic Pitch / Piano Transcription 模型做真正的鋼琴轉譜
- 用訓練好的分類模型做音樂類型
- 支援整首歌分段分析、和弦轉位、左右手分離
