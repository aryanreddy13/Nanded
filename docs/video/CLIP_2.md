# CLIP 2 — Safety First: Emergency 108/112 & Shield Mode (25 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 2
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**Start URL:** `http://127.0.0.1:5173/citizen`

## Voiceover (2–3 sentences)
> When a citizen types an urgent medical phrase like chest pain in Hindi, Nyaya Setu displays the 108 and 112 emergency banner before the form is even submitted. Sensitive complaints like women's safety automatically enter Shield Mode: identity is hidden, a one-time private case code is issued, and the case locks to D017 for human review. Even if an AI model tries to suggest closing a sensitive case, our deterministic policy engine blocks it in code under RULE-1.

## Click Script & Timing (25 s total)

| Step | Time | URL / Target | Action (Click / Type) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:05 (5 s) | `http://127.0.0.1:5173/citizen` | Click **हिंदी**, then type `"मुझे सीने में तेज दर्द हो रहा है"` in the box. Pause 1.5 s. | Red `108 / 112` emergency alert banner appears **instantly** above input. | `Emergency? 108 / 112 first` |
| 2 | 0:05 – 0:13 (8 s) | **नई शिकायत** -> chat box -> **भेजें** -> **पुष्टि करें और जमा करें** | Click **नई शिकायत**, type `"हदगांव में घर लौटते समय महिलाओं के साथ छेड़छाड़ की जा रही है।"`, click **भेजें** -> **पुष्टि करें और जमा करें**. Pause 1.5 s. | Shield draft (`गोपनीय: केवल नामित अधिकारी देखेंगे`) -> ticket card shows one-time **निजी केस कोड** (`protected case` token), identity hidden. | `Shield Mode: identity hidden` |
| 3 | 0:13 – 0:19 (6 s) | Top nav **Officer** -> `http://127.0.0.1:5173/admin` | Click **Officer**, choose `D017-O1` in **Login as (demo login)**. Pause 1.5 s. | Emergency case pinned at top with red `108/112` badge; shielded case shows `🔒 Shield`, `hidden (Shield Mode)`, dept `D017`. | `Shield Mode: identity hidden` |
| 4 | 0:19 – 0:25 (6 s) | Shielded case ID (`NS-000073`) -> **AI suggests close** | Click the shielded `D017` case ID to open drawer -> click **AI suggests close** (`demo`). Pause 2 s. | Drawer hides text (`[SENSITIVE_CASE_TEXT_HIDDEN]`); red refusal banner displays **RULE-1: sensitive category: never auto-closed, human review only**. | `AI cannot close sensitive cases - enforced in code` |

## Deliverables
- Screenshots: `docs/video/shots/clip2_1_emergency_108_112.png`, `docs/video/shots/clip2_2_shield_token.png`, `docs/video/shots/clip2_3_queue_pinned_shield.png`, `docs/video/shots/clip2_4_case_drawer_shield.png`, `docs/video/shots/clip2_5_rule1_refused.png`
- Recording: `docs/video/rec/clip2.webm`
