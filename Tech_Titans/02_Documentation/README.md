# Nivaran AI: agentic grievance redressal

**HackFusion 4.0, Agentic AI track · Team Tech Titans**

A citizen describes a problem in Marathi, Hindi or English, typed or spoken. Nivaran AI turns it into a confirmed
complaint, finds the official category, applies the district's policy as code, looks up similar past cases and groups
duplicates into one incident. It acts by itself on routine complaints and leaves every sensitive or uncertain one to an
officer. It warns before a deadline is missed, lets the citizen rate and dispute a fix, and records every step in an
audit log and a public trace.

| | |
|---|---|
| Live site | https://nivaranai-grievance-redressal-git-1030925645259.asia-southeast1.run.app |
| Working repository (full history) | https://github.com/goresakshi2005/NivaranAI-Grievance_Redressal |
| How to install | [../06_Setup_Instructions/Installation_Guide.md](../06_Setup_Instructions/Installation_Guide.md) |
| Environment variables | [../06_Setup_Instructions/Environment_Configuration.md](../06_Setup_Instructions/Environment_Configuration.md) |
| Test cases | [../04_Test_Cases/Test_Cases.pdf](../04_Test_Cases/Test_Cases.pdf) |
| Demo video (7 min, with voice-over) | [../03_Demo/Nivaran_AI_Walkthrough.mp4](../03_Demo/Nivaran_AI_Walkthrough.mp4) |
| Demo video on Google Drive (optional) | https://drive.google.com/file/d/1zvGiWhdfLgWwFf_GmxOEuqwYhOSD0hxc/view?usp=sharing |
| Screenshots | [../03_Demo/Screenshots](../03_Demo/Screenshots) |
| Overview (PDF) | [Project_Overview.pdf](Project_Overview.pdf) |
| Presentation | [../05_Presentation/Project_Presentation.pptx](../05_Presentation/Project_Presentation.pptx) |
| Detailed documents | [API](../01_Source_Code/Other_Files/docs/API.md), [design decisions](../01_Source_Code/Other_Files/docs/DECISIONS.md), [user guide](../01_Source_Code/Other_Files/docs/USER_GUIDE.md), [demo script](../01_Source_Code/Other_Files/docs/DEMO_SCRIPT.md) |

## Team Tech Titans

- Sneha Mhatre
- Sneha Yadav
- Akanksha Dhamdhere
- Sakshi Gore

## Contents of this submission

| Folder | Contents |
|---|---|
| `01_Source_Code/` | `Frontend/` (React web app), `Backend/` (FastAPI, agents, tests), `Database/` (schema and the organisers' data), `Other_Files/` (Docker files, scripts, n8n workflows, detailed documents) |
| `02_Documentation/` | This README, `Project_Overview.pdf`, `Architecture_Diagram.png` |
| `03_Demo/` | `Nivaran_AI_Walkthrough.mp4`, a narrated walkthrough of every feature, and `Screenshots/`: 39 screenshots of the running app, in demo order, with an index |
| `04_Test_Cases/` | `Test_Cases.pdf` and `Sample_Test_Data/` |
| `05_Presentation/` | `Project_Presentation.pptx` (15 slides) and the same slides as `Project_Presentation.pdf` |
| `06_Setup_Instructions/` | `Installation_Guide.md`, `Requirements.txt`, `Environment_Configuration.md` |

## Features

**For the citizen**
- File a complaint by chat or voice in Marathi, Hindi or English; the AI asks only for what is missing and the citizen confirms the summary before it is filed.
- A photo taken with the camera, stamped with place and time; a map of the complaint's location.
- A tracker with the status, the file's movement from desk to desk, and a "why" card that explains each decision.
- Confirm or dispute a resolution, with a star rating and a reason. A dispute reopens the same complaint.
- An unfinished report can be continued later, also on another device; a retry after a lost connection gives one complaint and one number.
- Kiosk mode and a simulated WhatsApp chat on the same intake; larger text, light and dark themes.

**For the officer**
- A dashboard with what to decide first, deadlines and today's numbers, and an AI assistant (typed or spoken, three languages) that looks things up and prepares changes for the officer to confirm.
- Review queue, one screen per complaint with the AI's reasons, the rules that applied and similar past cases.
- Incidents: one row per problem, however many people reported it; one action reaches all its complaints.
- Work orders per department, linked tasks with dependencies, an SLA board with an escalation ladder.
- Analytics, a heat grid and map, returning problems with possible root causes, citizens' satisfaction.
- Live policy updates, a policy simulator, a red-team page, a scorecard, the audit log and public traces.

**Safety, enforced in code and not in prompts**
- The AI never rejects or closes a complaint. Sensitive complaints can only be sent to review by the AI.
- Any AI refusal or error sends the complaint to an officer.
- Every AI step writes an audit row. No personal details in audit rows, traces, webhooks or dashboards.
- Policy is read from the organisers' category table at run time; nothing is hard-coded.

## The seven extensions

All seven are built, tested and visible in the app. Each has its own automated test file, a section in
`04_Test_Cases/Test_Cases.pdf` with steps to try it by hand, and screenshots.

| No. | Extension | What was built | Where to see it | Automated tests | Screenshots |
|---|---|---|---|---|---|
| 1 | Live policy and schema changes | The organisers' policy versions V2 to V4 are activated while the system runs. Open complaints get the new department, deadline and extra questions and keep their number and history. An update with a mistake is refused whole | Officer console: Setup, Policy updates | `Backend/tests/test_x1_policy.py` | `Ext1_*` |
| 2 | Adversarial inputs and prompt injection | An instruction hidden in a complaint or in a retrieved past case is treated as text, found by the AI and by fixed patterns in code. The genuine complaint is kept; what the text asked for is blocked and the reason logged | File such a complaint; Review queue; Proof, Red team | `test_x2_injection.py` | `Ext2_*` |
| 3 | Department dependencies and hand-off loops | Linked tasks under one complaint, each with an owner, deadline and status. A task waits for the tasks it depends on. A task passed back and forth is stopped and sent to a person. The complaint stays open until every required task is done | Open a complaint: Tasks | `test_x3_tasks.py` | `Ext3_*` |
| 4 | Field verification and anti-spoofing | A repair photo is compared with the complaint's photo, place and time by rules in code: a reused photo, a cut-out or another location is flagged. The officer sees what matched, what is suspicious and what is uncertain; doubtful evidence goes to a reviewer | Open a complaint: Photos and evidence | `test_x4_evidence.py` | `Ext4_*` |
| 5 | Silent citizens and poor connectivity | Unfinished reports can be resumed. A missing reply is reminded; an urgent case goes to a person. Silence never counts as agreement. A retry gives one complaint and one number | Citizen app; Dashboard: "the citizen is not replying" | `test_x5_silent.py` | `Ext5_*` |
| 6 | Recurring hotspots and possible root causes | Problems that return in one place after repairs are separated from many reports of one event. Each is shown with case numbers, dates and places, what is uncertain, and a proposed preventive inspection for the officer to raise | Insight, Hotspots | `test_x6_root_cause.py` | `Ext6_*` |
| 7 | Reopening and escalating missed deadlines | A dispute reopens the same complaint and raises it one level. A missed deadline raises it one level, each level with its own timer: duty officer, supervisor, senior officer | SLA board; open a complaint | `test_x7_escalation.py` | `Ext7_*` |

Added after the judges' feedback: the citizen's satisfaction rating with a reason, an AI suggestion to the officer on a
disputed resolution (work again, or close with a note; the officer decides with one click), and "one problem, shown once"
across every officer page.

## Technologies

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, APScheduler |
| Agents | LangGraph pipeline; Google Gemini (`gemini-3.5-flash-lite`) through `google-genai`; structured outputs checked in code |
| Search | PostgreSQL 16 with pgvector; multilingual ONNX embedding model on the CPU; vector search fused with keyword search |
| Frontend | React 19, Vite 7, TypeScript, Tailwind CSS 4, Recharts |
| Observability | Langfuse (one public trace per complaint), `audit_log` table |
| Voice | Sarvam speech to text, with the browser's own recognition as a fallback |
| Automation (optional) | n8n workflows for work-order and escalation emails |
| Deployment | Docker Compose locally; one container on Google Cloud Run with a hosted PostgreSQL |
| Tests | pytest (798 backend tests), vitest (191 web tests) |

## Architecture

![Architecture](Architecture_Diagram.png)

One FastAPI process, one PostgreSQL database with pgvector, one React app. No queue, cache or second service.

```
intake (AI) -> classify (AI) -> policy_gate (code) -> case_memory (search + AI) -> dedup (code) -> decide_and_act (code)
                                                                                   routine  -> assign, work order, notify
                                                                                   anything else -> officer queue
```

| Agent | Job | Decides with |
|---|---|---|
| Intake Agent | Turns the citizen's words into a draft that the citizen confirms | AI model |
| Classification Agent | Proposes a category from the category master, with a confidence | AI model; confidence computed in code |
| Policy Gate | Chooses the lane from the category's flags and the confidence threshold | Rules in code, no AI |
| Case Memory Agent | Finds similar past cases and summarises them as evidence | Vector search, then AI model |
| Duplicate and Incident Agent | Groups reports of one problem into an incident | Similarity, place and time in code |
| Action Agent | Sets the priority and does what the lane allows, through tools | Rules in code, no AI |
| Feedback Review Agent | Reads a citizen's reason for a low rating and suggests "work again" or "close with a note" | AI model; the officer decides |
| Officer Assistant | Answers the officer's questions and prepares changes for confirmation | AI model picks a look-up; changes go through the normal action endpoint |

**The AI extracts, classifies, summarises and explains. Code decides the route, status, priority and department.**

### Policy rules

| Rule | When | Effect |
|---|---|---|
| `R0_NO_CATEGORY` | No official category fits | Officer |
| `R1_SENSITIVE` | Category marked sensitive | Officer; the AI may only send it to review |
| `R2_IDENTITY_HIDING` | Category hides identity | Officer; contact details hidden |
| `R3_AUTO_NOT_ALLOWED` | Automatic resolution not allowed | Officer |
| `R4_LOW_CONFIDENCE` | Confidence below 0.80 | Officer |
| `R5_RISK_SIGNAL` | Text mentions a risk to a person | Officer |
| `R6_DISPUTE_REOPENED` | Citizen disputed the fix | Officer, priority one level up |
| `R7_LLM_UNAVAILABLE` | Any AI call failed or was refused | Officer |
| `R8_PROMPT_INJECTION` | Text tries to instruct the system | Officer; the instruction is ignored |
| `R_AUTO_OK` | None of the above | Automatic lane |

## Setup, in short

```
cd 01_Source_Code/Other_Files
cp .env.example .env          # set OFFICER_API_TOKEN and GEMINI_API_KEY
docker compose up --build
```

Open http://localhost:5173/citizen and http://localhost:5173/officer. Full steps, a no-Docker path and troubleshooting:
[Installation_Guide.md](../06_Setup_Instructions/Installation_Guide.md).

## Features that are incomplete or need outside credentials

Stated plainly, as the submission instructions ask.

**Need an outside account or key (the app runs without them, with less)**

| Feature | Needs | Without it |
|---|---|---|
| AI intake, classification, summaries, the assistant | A Google Gemini API key | Every complaint goes to an officer unclassified; fixed texts are used |
| Public traces | Langfuse keys | No traces; the audit log still records every step |
| Server-side voice input | A Sarvam key | Chrome and Edge use the browser's own speech recognition; Firefox has none |
| Real emails to citizens | A Gmail account with an app password (SMTP) | Emails are recorded as "simulated" |
| Emails with buttons to departments | n8n (optional Docker profile) | A built-in mock department receives work orders |
| The officer console | The officer access token, set by whoever runs the app | For the live site the team gives it to the evaluators separately |

**Simulated or incomplete**

- **WhatsApp is simulated.** The `/whatsapp` page is this app talking to its own intake; nothing is sent to WhatsApp. A real channel needs a Meta business account.
- **Departments are mock.** No real department is contacted; work orders go to a mock receiver or a demo inbox.
- **Email verification code at sign-up is switched off** (`EMAIL_VERIFICATION_REQUIRED=false`); a new account is signed in at once.
- **Sign-in is a demo:** officers share one access token; there are no per-officer accounts or roles beyond an optional second "sensitive reviewer" token.
- **The backup AI provider** is covered by tests against a fake server only; it was not run against the real service.
- **The AI opinion on repair photos** (`PHOTO_CHECK_ENABLED`) is off by default and was tried on drawn test pictures only. The rule-based evidence check of Extension 4 is always on.
- **Risk scores and hotspots** are computed from the organisers' synthetic history; they are estimates, not predictions about real departments.
- **The duplicate cut-off** (0.65) was measured on 32 complaints the team wrote; it misses some duplicates and officers can undo a link.
- **The map** uses simplified taluka outlines; complaints carry place names, not exact coordinates, unless the citizen adds a GPS photo.
- **Not built:** a second deployment for another organisation, and Open311 in XML (JSON is built).

## Data

The three CSV files in `01_Source_Code/Database/data/` come from the organisers and are unchanged: the category master
(30 categories), the department directory (20 departments) and the mock grievance history (800 past cases). All of it is
synthetic. They are the only data; nothing derived from them is written into the code.
