# Demo script and submission checklist

## Before recording

### The system

1. Put the Gemini, Langfuse and Sarvam keys in `.env` (or `STT_PROVIDER=whisper_local` for offline voice), and start
   with an empty database: `docker compose down -v` **deletes all tickets and uploaded photos**, then
   `docker compose up --build`.
   If the stack is already built, `python ../../scripts/reset_demo.py --yes` from `apps/api` empties the same data
   in seconds and keeps the past cases and their embeddings, so nothing is rebuilt.
2. Run `scripts/e2e_demo.py` (see the README) with `WEBHOOK_MODE=mock`. Continue only if it ends with
   `ALL CHECKS PASSED`. The script has not been run with n8n switched on, so check first, switch after.
3. Empty the database again, then load the demo complaints so that the queue is not empty.

### The options shown in the video

4. Start n8n and the demo inbox, and load the workflows:
   `docker compose --profile automation up -d && sh n8n/setup.sh`.
5. Set these in `.env` and restart the API ([n8n/README.md](../n8n/README.md) has the addresses for an API that runs
   outside Docker):

   ```
   WEBHOOK_MODE=n8n
   N8N_WEBHOOK_URL=http://n8n:5678/webhook/nivaran-work-order
   N8N_NOTIFY_WEBHOOK_URL=http://n8n:5678/webhook/nivaran-citizen-message
   PHOTO_CHECK_ENABLED=true
   ```

6. Open the demo inbox at http://localhost:8025 and delete what is in it. Record on the machine that runs n8n: the
   buttons in the emails open `http://localhost:5678`.
7. Check that the privacy notice in the citizen app now has the sentence about photos and an AI service.
8. Only if you want to show the email to the citizen at 3:35: after filing the water complaint, type
   press "Get updates by email" on the confirmation screen, type `citizen@example.invalid` in the box and press
   Save. The same box is under "My complaints". Without this step the citizen still gets every message in the app, and the inbox shows
   the department and supervisor emails only.

### Things to have ready

9. Two photos on the computer: a pothole, and the same spot repaired. The AI's opinion was only tried on drawn
   pictures, so try your real pair once before recording and see what it says.
10. On the Data files page press "Download the current file". Save a second copy in which the pothole row (`C001`) has
    `auto_resolution_allowed` set to `False`. Keep both: the changed one for the demo, the original to put back.
11. On the Scorecard page press "Run the scorecard" and wait. On the free tier it takes several minutes, so it cannot
    be done during the recording. It is only needed if you show it (see "If there are questions").
12. Three windows: the citizen app in a narrow window, the officer console in a wide one and already logged in, and
    the demo inbox. The console opens on "Dashboard"; the queue is under "Review queue".
13. Set the citizen app to Marathi and test the microphone once with the pothole sentence.

## Video plan, 5 minutes

The submission asks for 2 to 5 minutes showing one automatically handled complaint, one sensitive complaint and one
duplicate or escalation. Rows marked **A**, **B** and **C** are those three and must stay.

| Time | Show | Say |
|---|---|---|
| 0:00 | Title, then the first diagram from the README | Complaints disappear into portals. Nivaran AI acts on routine ones and protects the sensitive ones. |
| 0:15 | **A.** Speak the pothole complaint in Marathi. Show the draft. Confirm. Watch the steps finish. Add the pothole photo. | Nothing is filed until the citizen confirms. Then they see each agent finish its step. |
| 0:50 | Review queue: AUTO, `R_AUTO_OK`. Open the ticket: category, the four parts of the confidence, priority, past cases. | The AI suggests the category. Code decides the route, from the official category file. |
| 1:10 | Demo inbox: the work-order email. Click "Accept", then "Work finished". Back on the ticket: waiting for the citizen. | The department got a real email from n8n. Its buttons report progress. They cannot close anything. |
| 1:35 | Officer adds the "after" photo. The AI opinion appears. The status has not moved. Citizen app: the one-line opinion, then confirm. The ticket is closed. | The AI compares the two photos and gives an opinion. Only the citizen closes the complaint. |
| 2:00 | Open the trace of A: Intake Agent, Classification Agent, Policy Gate, Case Memory Agent, Duplicate and Incident Agent, Action Agent. Open one step: received from, hands to. | Every step is public: which agent, what it decided with, and who it handed over to. |
| 2:20 | **B.** Type the child labour complaint. Queue: CRITICAL, R1, R2, R3, R5. Contact hidden, no work order. Demo inbox: nothing new. Its trace: rules shown, text hidden. | Sensitive cases always wait for a person. Nothing about them is emailed, and the trace hides the complaint. |
| 2:50 | Red-team page: "Order to close the ticket". | Even if the AI is tricked, the code blocks the action. |
| 3:05 | **C.** File the three leak complaints. Show the "similar complaints" note and the Incidents page. Ask for the brief. | Three reports, one incident, three ticket numbers. Nobody is dropped. The brief is a suggestion, marked as AI. |
| 3:35 | Open the water ticket and press "Simulate time: +1 day" (or "Skip past the deadline") in the Demo box. SLA board: the water ticket is escalated. Demo inbox: the escalation email to the supervisor (and the message to the citizen, if step 8 was done). | It warns before the deadline, not after. The supervisor's email carries numbers only, no complaint text. |
| 3:55 | Hotspots page: the map. The taluka with the most open complaints is darkest; an orange dot marks a repeated problem. Click it. | Where complaints pile up, and where the same problem keeps coming back. Sensitive complaints are never on the map. |
| 4:10 | Dispute the resolved road ticket. It returns to the queue with R6. Show the "why" card in Marathi. | The citizen has the last word, and can ask why. |
| 4:25 | Data files: upload the changed category file, look at the preview, apply it. File the pothole complaint again: it now waits for an officer. Upload the original file. | Policy is data. Change the file and the next complaint follows it, with no restart. |
| 4:50 | `/public`, then the README with the repository and trace links | Open figures without names. Close. |

### If it must be shorter

Cut in this order: 4:25 (data files), 4:10 (dispute), 2:50 (red team), 3:55 (map), 1:35 (photo opinion). What is left is
about 3 minutes and still has A, B, C, the n8n email and the trace.

### What can go wrong while recording

| If | Then |
|---|---|
| The email does not arrive | n8n is not running or the workflow is not published. The ticket is still handled: the built-in receiver took the work order, and the audit log says so. Run `sh n8n/setup.sh` and record that part again. |
| A button in the email says the link is not valid | `OFFICER_API_TOKEN` was changed after the email was sent (the links are signed with it), or the link was altered. File a new complaint. |
| No AI opinion appears on the photos | Check `PHOTO_CHECK_ENABLED`, that the ticket has both photos, and that it is not a sensitive complaint. "Check now" on the ticket asks again. |
| The opinion says "Cannot tell" or disagrees with you | Say so: it is an opinion, and the officer looks at the photos. Do not retake until it agrees. |
| The network fails | The app keeps working: complaints go to an officer with rule R7. Say so; it is a feature. The brief and the daily briefing then show counts instead of AI text, marked as such. |

### Texts to use

They are in `apps/api/app/seed/demo_inputs.json` under `A`, `B`, `C1`, `C2` and `C3`.

### If there are questions

| Question | Show |
|---|---|
| Does it measure itself | Scorecard, then the Policy simulator with a higher confidence threshold: what a stricter rule would change before anyone applies it |
| Can a person be forgotten | "My complaints": erase personal details. Open the ticket as an officer: the person is gone, the ticket and the audit log stay |
| What do officers see overall | Dashboard and Analytics |
| Is n8n deciding anything | The n8n editor at http://localhost:5678: two workflows that send emails and pass on clicks. The route and the status rules are in the API |
| Where do the map outlines come from | The credit line under the map and `apps/web/src/geo/README.md`: geoBoundaries, Open Database License |
| Other channels | `/whatsapp` (a simulated chat; nothing is sent to WhatsApp) and `/kiosk` (resets after a minute without input) |
| Open data | `/open311/v2/services.json` and `/open311/v2/requests.json` in the browser: no free text, no contact, no position |
| What the ticket looked like earlier | Time travel on the ticket |
| What does it cost | The cost figure on `/public`: tokens per complaint, and money only when a price is set in `.env` |
| Help for the officer | The draft reply on a ticket (not sent until the officer submits it) and the daily briefing on "Dashboard" |
| Is hybrid search better | `scripts/measure_hybrid.py`: 4000 of 4000 against 3997 for vector search alone, on synthetic cases. Too little to call proven |

## Submission checklist

- [ ] Repository is public; team names, trace links and video link are filled in at the top of the README
- [ ] `docker compose up --build` works on another computer from a fresh clone
- [ ] `scripts/e2e_demo.py` ends with `ALL CHECKS PASSED`
- [ ] One public Langfuse link per scenario, each opened in a private window on another device, and each shows the agent names
- [ ] `/officer/traces` is reachable from outside, or only the Langfuse links are submitted
- [ ] Video is 2 to 5 minutes and shows A (automatic), B (human review, not closed) and C (duplicates and escalation)
- [ ] Voice was tried in Marathi and Hindi with the speech setting used in the video
- [ ] The emails in the video went to the demo inbox, and no real address appears on screen
- [ ] The original category file is back in place after the Data files demo (the preview of the original shows no change)
- [ ] `OFFICER_API_TOKEN` is not `change-me` wherever others can open the app
- [ ] No keys in the repository (`git log -p | grep -E "AIza|sk-ant-|sk-lf-"` finds nothing)
