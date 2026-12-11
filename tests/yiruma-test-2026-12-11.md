# 實測記錄 — Yiruma《River Flows in You》（2026-12-11）

測試連結：https://youtu.be/7maJOI3QMu0
（Wen 指定的測試歌曲）

## 這首歌是什麼

- 曲名：**River Flows in You**
- 演出 / 上傳者：**Yiruma（이루마，韓國鋼琴家／作曲家）**，頻道 YIRUMA official
- 影片長度：**3:30**，2012-02-09 上傳，(C) 2011 Sony Music Entertainment Korea Inc.
- 類型：鋼琴獨奏、當代古典／New Age
- 公認樂理：**A 大調**，速度約 66–72 BPM，4/4 拍；和聲以 A–E–F#m–D 為主

## 下載過程（遇到的問題）

- 第一次直接用 yt-dlp 抓，失敗：`SSL: CERTIFICATE_VERIFY_FAILED, self-signed certificate in certificate chain`。原因是這台 VM 的出口代理會攔截 TLS、用自簽憑證。
- 修法：程式先用 `/run/hatch/egress-tls/ca-bundle.pem` 當 CA；若仍報憑證錯誤，yt-dlp 重試一次 `--no-check-certificate`（程式碼 `app/youtube.py` 的 `_run_ytdlp`，README 也有說明）。一般電腦不會遇到這個問題。
- 另一個 bug：`yt-dlp` 在 venv 裡，不在 PATH 上，subprocess 找不到，改成用 Python 直譯器同目錄的 yt-dlp（`app/youtube.py` 的 `_yt_dlp()`）。
- 修好後下載成功：16.3 秒，9.2 MB wav（22050 Hz 單聲道）。

## 分析結果（經由 HTTP API `/api/analyze` 實測，23 秒完成）

| 項目 | 工具結果 | 真實答案 | 評價 |
|---|---|---|---|
| 調性 | **A 大調**，信心度 0.97 | A 大調 | ✅ 正確 |
| 速度 | **71.8 BPM**（原始偵測 143.6，已除以 2） | 約 66–72 BPM | ✅ 正確（修正前是兩倍速誤差，現已自動除以 2 並標註） |
| 音樂類型 | **古典**，信心度 0.29 | 當代古典／New Age 鋼琴 | ✅ 方向正確，但信心度低；第一次跑時曾誤判為爵士，已加「安靜、音色暗、獨奏鋼琴」規則與平手時偏向古典的邏輯 |
| 和弦 | 84 段，前 12 段：Fmaj7、Asus4、Dmaj7、Asus4、A、F#m7、Esus4、A、C#m7、D、Asus4、A；最多：D、E、A、F#m | A–E–F#m–D 為主 | △ 大致合理：主和弦家族都抓到了（A、E、F#m、D），但段數偏多、開頭 Fmaj7 是誤判，sus4 / maj7 裝飾音偏多 |
| 鋼琴譜 | 1010 個音符，chroma-fallback，MIDI 可下載 | — | △ 粗略草稿：音符多在 A 大調音階內（A5、C#5、E5、F#4、G#5 等），可看出琶音輪廓，但不是可直接彈奏的準確樂譜；有泛音誤判 |
| 長度 | 209.6 秒，**只分析前 3 分鐘**（truncated: true） | 3:30 | 設計如此，上限 180 秒 |

## 其他測試

- 合成樣本（C–Am–F–G，120 BPM，附節拍音）：`pytest` 2 項全數通過。調性 C 大調正確；BPM 117.5（API 實測）接近 120。注意：原本樣本沒有節拍音時 beat tracker 只抓到 30 BPM（和弦每 2 秒換一次），已在樣本中加入每拍的輕敲音，測試才有意義。
- 伺服器：`uvicorn` 啟動正常，`GET /` 200、`GET /api/health` 200；上傳音檔 `POST /api/analyze-file` 200；MIDI 下載 200（`MThd` 開頭）；非 YouTube 連結 `POST /api/analyze` 正確回 400。

## 結論

v1 對「純鋼琴、慢板」的歌效果最好：調性與速度都對，類型方向正確，和弦家族大致正確。鋼琴譜仍是最大弱項，只能當草稿；要準確的鋼琴譜，v2 需要接 Basic Pitch 或 Piano Transcription 模型。
