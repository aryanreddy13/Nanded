# Nyaya Setu — Team CharCoal (HackFusion 4.0)

**Nyaya Setu** is an agentic, multilingual (`Marathi` / `Hindi` / `English`) civic grievance redressal platform with deterministic policy enforcement, multi-department coordination, field evidence anti-spoofing, and tamper-evident auditing across Web, Expo Go Mobile, WhatsApp, and Sarvam Voice.

## Quick Links

| Resource | Link |
|---|---|
| **Demo Video** | [Watch Demo Video](https://drive.google.com/file/d/1T7b8BBdKQtsrJTZOaX2DjofunIMPblHu/view?usp=drive_link) |
| **Documentation** | [View Project Documentation](https://drive.google.com/file/d/1dYqK1icFdh391oOQEQ4hQtqSSm2hmxtn/view?usp=drive_link) |

---

## USP — Five Features That Help Citizens

| # | Feature | How It Helps Citizens |
|---|---|---|
| **01** | **Government Scheme Matching** | Suggests relevant welfare schemes (e.g., disaster relief, crop insurance) right after complaint classification without storing personal eligibility answers. |
| **02** | **WhatsApp Gateway (OpenWA)** | Register complaints, send photos/voice notes/locations, track tickets, or ask Sevak AI directly from WhatsApp (`1` Register, `2` Track, `3` Sevak, `4` Language). |
| **03** | **Sarvam Voice & Call Me Now** | Speak complaints in Marathi, Hindi, or English via outbound Sarvam AI callbacks or live web/mobile voice sessions, backed by `GroqWhisperSTT` and `GoogleSTT`. |
| **04** | **Adaptive Priority Engine** | Scores grievance urgency (`0–100`) transparently across 8 live signals including SLA risk, severity, distinct affected citizens, recurrence, and dependency delays. |
| **05** | **Dropped-Call & Draft Recovery** | Preserves incomplete voice and spotty-network drafts for 24 hours in Redis with idempotent submission keys so retries never duplicate complaints. |

---

## System Architecture Diagram

![Nyaya Setu System Architecture](02_Documentation/System_Architecture_Diagram.jpg)

---

## Citizen Portal and Officer Dashboard

- **Citizen Portal (Web & Expo Go Mobile):** Multilingual (`mr` / `hi` / `en`) chat & voice intake, Twilio OTP login, `108` / `112` emergency detection, real-time complaint tracking, before/after repair photo inspection, and OTP-verified closure confirmation or dispute reopening.
- **Officer & Supervisor Dashboard:** Role-scoped views (`L1` / `L2` / `Supervisor`) featuring priority queues, interactive **Solar System** multi-department coordination, repair verification review, recurring hotspot inspection approvals, alerts, live policy management, and full audit logs.

---

## Backend Security and Request Processing

- **Critical Principle — AI Proposes, Backend Authorizes:** AI models extract details, score duplicates/priority, and recommend departments; deterministic policy rules (`RULE-1..12`) and authenticated human roles control every state transition.
- **Adversarial & Access Boundaries:** Regex prompt-injection detection flags jailbreak attempts without dropping legitimate citizen complaints; strict server-side RBAC/ABAC enforces department and level permissions on every route.
- **Privacy & Auditability:** Fail-closed PII redaction & Langfuse trace masking strip names, Aadhaar numbers, phones, and exact GPS; every `AI_SYSTEM` and `HUMAN` decision appends to a verifiable SHA-256 hash-chained ledger.

---

## Seven Core Extensions

| # | Extension | Capability |
|---|---|---|
| **01** | **Live policy updates** | Supervisors validate and deploy versioned CSV rules, categories, and dynamic questions atomically with Redis cache invalidation and zero server restarts. |
| **02** | **Adversarial input protection** | Flags prompt-injection instructions inside complaints/OCR while strictly isolating authorization, roles, and Shield Mode sensitive cases in backend code. |
| **03** | **Department coordination** | Decomposes cross-agency issues into a multi-department Task DAG with prerequisite ordering, circular hand-off loop detection, and interactive Solar System visualization. |
| **04** | **Field verification and anti-spoofing** | Checks uploaded before/after repair photos with SHA-256 & perceptual dHash reuse detection and EXIF checks, while citizens retain final approval or dispute authority. |
| **05** | **Silent citizens and poor connectivity** | Retains incomplete drafts for 24 hours in Redis and routes unanswered closure confirmations to reminders and human field verification—silence never auto-closes a case. |
| **06** | **Recurring hotspots and root causes** | Separates single-incident multi-reporter clusters from months-apart recurring infrastructure failures, calculates Blast Radius, and schedules preventive inspections. |
| **07** | **Escalation and reopening** | Automates deterministic L1→L2→L3 SLA escalation and reopens citizen-disputed cases under the original grievance ID with preserved history and an independent rework SLA. |

---

## Package Guide

- Source Code: [`01_Source_Code/`](01_Source_Code) (`Frontend/`, `Backend/`, `Database/`, `Other_Files/`)
- Full Documentation & Diagrams: [`02_Documentation/`](02_Documentation)
- Live Demo Screenshots: [`03_Demo/Screenshots/`](03_Demo/Screenshots)
- Test Cases & Sample Data: [`04_Test_Cases/`](04_Test_Cases)
- Presentation Deck: [`05_Presentation/Project_Presentation.pptx`](05_Presentation/Project_Presentation.pptx)
- Setup & Environment Guide: [`06_Setup_Instructions/Installation_Guide.md`](06_Setup_Instructions/Installation_Guide.md)

**Team CharCoal:** Danish Jain · Aryanreddy Nalload · Abhinav Dubey · Harsh Singh
