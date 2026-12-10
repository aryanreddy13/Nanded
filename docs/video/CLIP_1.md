# CLIP 1 — Citizen Voice Intake (40 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 1
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**URL:** `http://127.0.0.1:5173/citizen`

## Voiceover (2–3 sentences)
> A citizen in Nanded speaks in Marathi about a pothole in Loha taluka, watching the live transcript appear as they talk. Within a second, Nyaya Setu structures the complaint into a verified Marathi draft, speaks back an audio confirmation, and routes the case to the Public Works Department. Clicking "Why this routing?" shows the exact historical precedents and expected resolution window—all labelled as a recommendation.

## Click Script & Timing (40 s total)

| Step | Time | URL / Target | Action (Click / Type / Say) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:04 (4 s) | `http://127.0.0.1:5173/citizen` | Click language pill **मराठी** (`mr`). Pause 1.5 s. | Header switches to Marathi (`न्याय सेतू: तक्रार नोंदवा`). | `Speak in Marathi` |
| 2 | 0:04 – 0:11 (7 s) | Mic button **🎤 बोला** | Click **🎤 बोला** and say: *"लोहा तालुक्यात मुख्य रस्त्यावर मोठा खड्डा पडला आहे"*. Pause 1.5 s so live transcript is readable. | Amber listening banner displays live Marathi transcript while speaking. | `Live transcript` |
| 3 | 0:11 – 0:18 (7 s) | Stop button **थांबवा** | Click **थांबवा** (auto-sends on stop). Wait ~1–1.5 s for typing timer and Marathi draft card. | Typing timer (`< 1.5 s`) resolves into Marathi draft card: Category *Potholes* (`सूचना (recommendation)`), Place *Loha*, Urgency *उच्च*, nothing missing. | `Structured draft in 1 s` |
| 4 | 0:18 – 0:23 (5 s) | Voice reply player | Let Marathi voice reply play (or click Play) for ~2 s. Pause 1.5 s. | Audio player plays Marathi confirmation in assistant bubble. | `Structured draft in 1 s` |
| 5 | 0:23 – 0:30 (7 s) | Confirm button **पुष्टी करा आणि सादर करा** | Click **पुष्टी करा आणि सादर करा**. Pause 1.5 s. | Green ticket card appears: `NS-000073`, status `अधिकारी नियुक्त`, `Department: Public Works Department`, and `ETA range`. | `Citizen confirms` |
| 6 | 0:30 – 0:40 (10 s) | **Why this routing?** button | Click **Why this routing?**. Pause 2 s for viewer to read precedents & badge. | `Why this routing?` card expands with `RECOMMENDATION` badge, routing explanation (`SLA 5d, taluka Loha`), `Estimated window`, and 3 similar historical cases (`HIST-...`). | `Why this department?` |

## Fallback (if live mic / Web Speech API is unreliable during recording)
1. Click the **📎 WAV** button next to **🎤 बोला** (or trigger the hidden voice-file input).
2. Select [`docs/video/assets/clip1_marathi_pothole.wav`](assets/clip1_marathi_pothole.wav) (`16 kHz` mono Marathi WAV: *"लोहा तालुक्यात मुख्य रस्त्यावर मोठा खड्डा पडला आहे"*).
3. It uploads directly to `POST /api/intake/draft`, runs `GroqWhisperSTT` (`whisper-large-v3-turbo`), displays the transcribed Marathi bubble `🎤 ...`, and populates the exact same Marathi draft card and audio reply.

## Deliverables
- Screenshots: `docs/video/shots/clip1_1_portal_mr.png`, `docs/video/shots/clip1_2_transcript.png`, `docs/video/shots/clip1_3_draft_mr.png`, `docs/video/shots/clip1_4_ticket_pwd.png`, `docs/video/shots/clip1_5_why_card.png`
- Fallback WAV: `docs/video/assets/clip1_marathi_pothole.wav`
- Recording: `docs/video/rec/clip1.webm`
