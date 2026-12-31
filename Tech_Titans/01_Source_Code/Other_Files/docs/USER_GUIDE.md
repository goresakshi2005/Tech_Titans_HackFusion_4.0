# Nivaran AI: user guide

Nivaran AI is a place to report local problems, such as a pothole, a broken streetlight, dirty water or uncollected
garbage. You describe the problem in your own words, in Marathi, Hindi or English. The system finds the right
department, and you can follow your complaint until it is fixed.

"Nivaran" means redressal: putting a problem right.

> This is a demonstration. No real department receives these complaints. **In an emergency, call 112.**

- [For citizens](#for-citizens)
- [For officers](#for-officers)

## For citizens

### Report a problem

1. Open the citizen app and choose **मराठी**, **हिंदी** or **English**. You do not need an account.
2. Describe the problem and the place, then press **Send**. If you see a **Speak** button, you can record up to 30
   seconds instead.
   > Example: "There is a big pothole near the bus stand in Loha. A scooter fell yesterday."
3. If something important is missing, the app asks a short question. Answer it in the same way.
4. Check the draft. You can correct the type of problem, the place and the urgency. If you change the description,
   press **Update the draft**.
   - **Photo of the problem** is optional. Only GPS photos are accepted. **Capture photo** opens the camera in the
     page and reads your location at the same moment: allow the camera and the location when the browser asks.
     **Upload GPS photo** takes a photo from your device, if it was taken in the last 24 hours with the camera's
     location turned on. A photo without a location is refused, with the reason. Up to four photos.
   - **Location of the problem**: **Use my exact location** adds the exact spot. A photo fills it in for you. It is
     optional and you can remove it. **Show on map** opens a map with a pin, so you can check the spot.
5. Press **Confirm and submit**. **Nothing is sent before you press it.**
6. You get a number such as `NVR-000012`. Press **Track this complaint** to follow it. Photos you chose on the draft are sent now. You can
   also **add a photo** of the problem here or later under **My complaints**, with the same two buttons.

Where your browser has a voice for your language, a **Listen** button reads the reply aloud.

Two other ways to file, both from links at the bottom of the home page:

- **WhatsApp chat (simulation)** shows how filing by WhatsApp would look. It runs inside this app; nothing is sent to
  WhatsApp. It asks for a mobile number, and updates appear in the chat as messages.
- **Kiosk mode** is for a shared screen in an office: big buttons, speak or type, and a receipt with a QR code. Scan the
  code with your own phone to follow the complaint. The screen clears itself after a minute.

The app may tell you that similar complaints were filed near you. You can still file yours, and it gets its own number.

### Follow your complaint

Open **My complaints** and choose the complaint.

| Status | What it means |
|---|---|
| Submitted | We have received it |
| With an officer | A person is checking it |
| Sent to the department | The department has the work order |
| Work in progress | The department has started |
| Please confirm the fix | The work is reported as done. Please answer |
| Reopened | You said it is not fixed, so it goes back to an officer |
| Closed | You confirmed that it is fixed |
| Not accepted | An officer could not accept it. The reason is shown |

Press **Why was it sent here?** for an explanation of the decision.

Under **Photos** you see your photo and, when the office adds one, a photo taken after the work, side by side.

### When the work is reported as done

- First give **1 to 5 stars** for the work. With 1 or 2 stars, write why; otherwise the words are optional. The officer sees your rating and your words.
- **Yes, it is fixed** closes the complaint.
- If an officer closes the complaint after reading your answer, you see the **officer's note** on this page.
- **No, it is not fixed** lets you write what is still wrong. An officer then looks at it again. You can add a photo. After that the page also shows how to reach the office by email or phone (demo details in this prototype).

Only you can close a complaint as fixed. The AI never can.

### Your privacy

- You can report without giving your name or phone number.
- Complaints about things like violence, harassment or a child in danger always go to a person. Your contact details are
  hidden from ordinary officers.
- Voice recordings are turned into text and not stored.
- A photo is stored without the hidden details a camera adds. Where and when it was taken is kept beside it and shown
  in a band under the photo. Only you and the officers can see it. Photos of sensitive complaints carry no location. Photos are not given to the AI.
- Before you file, a short notice says what is stored. Under **My complaints** you can press **Erase my personal
  details**: your name, phone, e-mail, your own words, your photos and your position are removed. Your complaints stay
  and are still handled, and you can still follow them. This cannot be undone.
- A position you share is rounded to about 100 metres and shown only to the officer handling your complaint.
- Your browser remembers your complaints. On another phone, or after clearing the browser, **My complaints** is empty, so
  write down your number.

### Questions

**The AI understood something wrong.** Correct it in the draft before you confirm.

**There is no Speak button.** Voice is not switched on, or the browser does not allow the microphone. Please type.

**It says automatic help is off.** You can still file. An officer will read your complaint.

## For officers

Open the officer console and enter the officer token you were given.

### Your daily work: Review queue

The most urgent complaints are at the top. **AUTO** means the system already sent it to a department. **HUMAN** means it
is waiting for you. Select a ticket number to open it. You see a summary, the category and why it was chosen, the rules
that applied, similar past cases and everything that has happened so far.

Text marked "AI-generated" can be wrong. Read the original text when in doubt.

| Button | Use it to |
|---|---|
| Approve assignment | Send the complaint to the proposed department |
| Change department | Choose another department. You approve it afterwards |
| Propose resolution | Tell the citizen it is solved. The citizen then confirms or disputes |
| Escalate | Alert the department that this is taking too long |
| Reject | Refuse the complaint. The citizen sees your reason |
| Set priority | Correct the priority |
| Add note | Leave a note for other officers |

In the demonstration, **Demo: department completes work** plays the part of the department.

### The same problem, filed by several people

Complaints about one problem in one place are grouped into an incident. Each citizen keeps their own number; you
work on the incident.

- A grouped row shows the incident's number (`INC-…`) and how many times it was filed. The big numbers on the
  Dashboard, the review queue and the SLA board count problems; the small line under them counts complaints.
- What you do to one complaint is done to all of them: approve, change department, priority, escalate, resolve
  (one photo of the finished work is enough) and reject. The note above the button says how many complaints it reaches.
- The department gets one work order for the problem, not one per complaint.
- Each citizen still answers for their own complaint. If one says "not fixed", only that complaint comes back.
- A wrong match? Press **Take this complaint out of the group** in the note, or **Not the same problem** on the
  Evidence tab.
- Sensitive and protected complaints are shown as a group but always decided one by one.

### Main rules

| Label | Why the complaint is waiting for you |
|---|---|
| R0 | No category fits |
| R1, R2, R3 | Sensitive category: only a person may handle it |
| R4 | The AI was not sure enough |
| R5 | Someone may be in danger. **Look at these first** |
| R6 | The citizen says the problem is not fixed |
| R7 | The AI was not available |
| R8 | The text tried to give the system orders |

### Other pages

| Page | What it shows |
|---|---|
| Incidents | Complaints about the same problem. Each keeps its own number. Open a ticket to confirm or undo the grouping. From three tickets on you can ask for a suggested common cause |
| Work orders | What each department was asked to do and how far it has got: issued, accepted, in progress, done. A finished work order does not close a complaint |
| SLA board | Complaints close to or past their deadline, and places where problems repeat |
| Traces | A public record of how the AI handled each complaint |
| Audit log | Who did what, and when |
| Red team | Test whether a trick message can fool the system. No ticket is created |
| Scorecard | Let the system score itself on past cases, the red-team texts and the status rules. Takes a few minutes |
| Policy simulator | See which tickets would change lane with a stricter or looser rule. Nothing is changed |
| Category policy | The official categories, deadlines and which are sensitive |
| Data files | Replace the category file while the system runs, after seeing what would change |

Help the AI offers an officer, always as a suggestion you can ignore:

- **Daily briefing** on "Dashboard": today's counts in a paragraph.
- **Draft with AI** under "Propose resolution": type what was done in a few words and edit the draft. Nothing is sent until you press "Propose resolution".
- **Mood** filter and "Most distressed" order in the queue.
- **Correct the transcript** on a spoken complaint. The original is kept.
- **Photos and place** on a ticket: the citizen's photo, the position if they shared one, and two buttons to add a
  photo of the finished work: **Capture photo** (camera in the page, location read at that moment) and **Upload GPS
  photo** (a file from the last 24 hours that carries the camera's position and time, taken after the complaint was
  filed). A photo without a location is refused. Each GPS photo shows a band with place, position and time, a badge
  (**Live location** or **From photo file**) and **Show on map**: the map opens only when you press it, shows the
  distance from the position the citizen shared, and each opening is logged. The citizen sees your photo beside their own. **Show the complaint's location on a map** does the same for the position the citizen shared.
- **Escalation ladder** on an escalated ticket: duty officer, supervisor, senior officer. A dispute or a missed deadline moves the complaint up one level; each level shows its owner and its deadline.
- **A citizen who does not reply**: a citizen with an open question, or a fix to confirm, gets one reminder. If the complaint is high or critical, it also appears on your first page under "Urgent, and the citizen is not replying" until you acknowledge the alert. Silence never closes a complaint.
- **A poor connection (citizen side)**: a report that was started and not submitted is offered again at the next visit. A submission that could not be sent is kept on the phone and sent again by itself; however often it arrives, it becomes one complaint with one number.
- **Tasks** on a ticket, for a complaint that needs several departments: add a task with an owner, the days allowed and the tasks it must wait for. A waiting task cannot be started. The complaint cannot be resolved until every required task is done. If a task is handed back to a department that already had it, with no progress in between, the hand-offs stop and the coordination cell's senior officer decides who does it; the hand-off history stays on the task.
- **Evidence check** on a photo of the finished work: under the photos you see what matched, what looks suspicious and what remains uncertain. A suspicious photo (a copy or cut-out of the citizen's photo, a picture used on another complaint, an old date, a far-away position) waits for you to accept or reject it with a reason; until then the complaint cannot be marked resolved and the citizen does not see the photo. Uncertain only means more evidence would help. The check cannot prove a repair.
- **Returning problems** on the Hotspots page: several reports of one event are shown as one incident. A problem that was repaired and came back three or more times is shown as returning, with every case ID and date, what is not certain, and a proposed preventive inspection. Nothing happens until you press "Raise the inspection case".
- **An instruction inside a complaint**: if the text also asks for something it cannot have (administrator access, closing the case, another department), the ticket shows what was asked, that it was not acted on and why, and that permissions are unchanged. The complaint itself is kept and waits for you to send it on. A past case that contains such words is marked under Similar past cases. You can try any text under Proof, Red team.
- **Proof with a resolution**: "Propose resolution" shows what this complaint needs. A photo of the finished work is required unless the active policy says a note is enough or the complaint is protected. You can add the photo in the same form; the button stays off until it is there. After a dispute a new photo is needed.
- **The citizen's rating**: with every answer to a resolution the citizen gives 1 to 5 stars and, for a low rating or "not fixed", the reason. You see it on the ticket as "Citizen's rating".
- **When the citizen is not satisfied**: the ticket shows a card with the stars, the reason and a suggestion from the AI ("Work again" or "Close with a note", and why). The AI only advises. **Work again** sends the complaint back to the department with a new work order. **Close with a note** closes it; the citizen reads your note in the app. Protected complaints get no AI suggestion.
- **Citizen satisfaction**: the Analytics page shows the average rating, how many said "not fixed", and both per department. The Dashboard shows the average of the last 30 days.
- **A photo with a dispute**: a citizen who says "not fixed" can attach a photo. You see it under Photos and place as "From the citizen, with the dispute".
- **Departments** page: one row per department with its open, overdue and escalated complaints and its tasks. Select a department to open its complaints in the review queue.
- **The bell** (top right): new complaints that need you, disputes, missed deadlines, work photos to review and finished work. The red number counts what is new since you last opened it. Select a line to open that complaint. It shows no names or phone numbers.
- **Duplicates**: complaints about the same problem are one row on the SLA board ("7 complaints"); open the row to see every number. After you press **Confirm incident** on one of them, approving, changing the department, resolving, escalating or setting the priority on one is done for all, and so is the department's report. Each citizen still confirms or disputes their own complaint. Protected complaints stay one by one.
- **The assistant** (speech-bubble button, top right): ask in English, Hindi or Marathi, typed or spoken, for example "show pending complaints", "overdue complaints by department", "track NVR-000012" or "open the SLA board". It answers with a table or numbers and can read the answer aloud. You can also ask for a change to one complaint: "approve NVR-000012", "set its priority to high", "send this complaint to the water department", "escalate it, no reply for a week" or "resolve it, the pipe was repaired". It shows a card first; nothing changes until you press **Confirm** or say "yes". Rejecting and closing stay with the buttons on the complaint.

If a citizen erased their personal details, the ticket says so. Their words, contact details and photos are gone; the
summary, category and history remain, and the complaint is still yours to handle.

Other software can read the list of services and of ordinary complaints in the Open311 format at
`/open311/v2/services.json` and `/open311/v2/requests.json`. It carries no free text, no contact details and no
position, and leaves out sensitive complaints.

Contact details of protected citizens can be opened only with the separate reviewer token, and every use is recorded.
