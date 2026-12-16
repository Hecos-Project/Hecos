# 📷 Webcam Feed Pro (`v1.5.0`)

Hybrid **AI Plugin + Multi-Camera NVR Widget** for **Hecos Chat Sidebar** and **Control Room**.
Gives Hecos autonomous **voice / natural-language tool control** (`WEBCAM_PRO__*`) and **direct HDCS slash commands**.

*(Looking for a lightweight mirror-only camera widget? Install **`simple_webcam_feed`** instead.)*

## AI Tools (`WEBCAM_PRO__*`)
- `WEBCAM_PRO__camera_power`: Turn cameras on/off, check live status, or switch video devices / RTSP cameras.
- `WEBCAM_PRO__view_control`: Adjust zoom, fit/center, horizontal mirror, contain/cover framing, collapse or resize video & log heights, and switch HUD layout.
- `WEBCAM_PRO__capture_photo`: Capture a live snapshot and attach it directly to Chat.
- `WEBCAM_PRO__recording_control`: Start/stop WebRTC or server NVR MP4 recording, toggle microphone audio & burned-in `HECOS Helping Companion System` date/time OSD.
- `WEBCAM_PRO__playback_control`: Switch Live ↔ Playback mode, play/pause/skip clips, set speed (`0.5x`–`4x`), toggle List/Card drawer, or open recordings folder.
- `WEBCAM_PRO__recordings_library`: List NVR clips, inspect forensic technical specs & SHA-256, export JSON reports, or delete clips.
- `WEBCAM_PRO__hud_and_vision`: Toggle Optical Telemetry HUD overlays (face reticles, YOLOv8 objects, motion meter, logs), speed profile, or Privacy Shutter.
- `WEBCAM_PRO__manage_cameras`: List cameras & auto-assigned IDs (`CAM-01`, `CAM-02`...), rename camera slots (`Camera Ufficio`), or add new multi-cam tiles.

## Direct Slash Commands (HDCS)
- `/cam`, `/camera` — `start | stop | status | list | add | switch <name> | rename <id> <name>`
- `/camzoom`, `/zoomcam` — `<zoom> | in | out | fit | mirror | fill | collapse | logs`
- `/camphoto`, `/scatta` — Capture snapshot from widget & attach to Chat
- `/camrec`, `/rec` — `start | stop | status | audio on|off | osd on|off`
- `/camplay`, `/playback` — `on | live | latest | next | prev | pause | play | speed <x> | clips | cards | list | folder`
- `/camclips`, `/clips` — `list | info [file] | export_report [file] | delete <file>`
- `/camhud`, `/hud` — `on | off | reticles | objects | clear | quiet | balanced | live | shutter open|close`
