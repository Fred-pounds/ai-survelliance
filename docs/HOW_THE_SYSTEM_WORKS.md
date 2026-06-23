# How the System Works — A Plain-Language Walkthrough of What's Been Built

This document explains, in everyday language, what has actually been built
for this project, how it works, and how well it has been shown to work. It is
written for someone who does **not** have a programming background — a
supervisor doing a quick check-in, a family member asking "so what does your
final-year project actually do?", or future-you re-reading this after a long
break. Where a technical term is unavoidable, it is explained in plain words
the first time it appears, usually with an everyday comparison.

If you want the rigorous, code-level version of everything in this document
(file names, line numbers, exact function names), see
[`docs/THESIS_CHAPTER_4_IMPLEMENTATION.md`](THESIS_CHAPTER_4_IMPLEMENTATION.md).
This document is the "explain it to a smart friend over coffee" version of the
same material.

---

## 1. The problem, in one sentence

Traditional CCTV is just a camera that records — a human has to be watching
the screen (or rewinding the footage afterwards) to notice that someone is
loitering somewhere they shouldn't, or has wandered into a restricted area.
This project builds a system that **watches the video feed itself**, notices
those two specific situations automatically, and immediately shows a human
operator an alert with a photo of what happened — instead of relying on a
person to catch it live or scroll back through hours of footage afterwards.

The two situations the system is built to catch are:

- **Loitering** — someone stays in a particular area for longer than is
  considered normal (e.g. hanging around outside an office after hours).
- **Intrusion** — someone enters an area they are not supposed to be in at
  all (e.g. stepping behind a counter, or into a server room).

## 2. The big picture: five components working together

Think of the system as a relay race with five runners, each handing
information to the next:

```
 1. Camera   →   2. "Eyes"        →   3. "Brain"         →   4. "Filing      →  5. "Control
    (video      (spots & follows      (decides: is this      cabinet"            room"
    footage)     people in the         loitering or an       (stores            (where a
                 frame)                intrusion?)            everything,        human
                                                               and notifies        operator
                                                               everyone)           sees it
                                                                                   and reacts)
```

In the project's actual code, these five are:

1. **A video source** — a webcam, a network camera, or even an uploaded video
   file (so the system can be demonstrated and tested without needing a live
   camera running 24/7).
2. **The vision pipeline** — a Python program that watches the video, finds
   every person in each frame, and keeps track of *which person is which* from
   one frame to the next (this is harder than it sounds — see §3).
3. **The behaviour engine** — a small decision-making component that watches
   *where* each tracked person is over time and decides whether what it's
   seeing counts as "loitering" or "intrusion" according to rules an operator
   has configured (see §4).
4. **The backend** — a server with a database that stores every alert,
   groups related alerts into "incidents" an operator can manage, and instantly
   tells the dashboard whenever something new happens (see §5).
5. **The dashboard** — a web page an operator looks at, showing live alerts,
   a history log with photographic evidence, and tools to configure cameras
   and "watch zones" by literally drawing on the screen (see §6).

All five of these have been **built and are working** — not just designed on
paper. Section 7 describes how this was actually tested and measured, with
real numbers, not just "it seems to work when I look at it".

## 3. The "eyes": how the system spots and follows people

### Spotting people: object detection

The system uses a well-known, pre-trained AI model called **YOLOv8** ("You
Only Look Once", version 8 — the small "nano" variant, `yolov8n`). You can
think of this model as a very fast, very experienced spotter: you show it a
single photo, and within a fraction of a second it draws a box around every
object it recognises and tells you what each one is (person, chair, bag,
etc.). The system only cares about the "person" boxes — everything else is
ignored.

This model was **not trained from scratch** for this project — that would
require a vast amount of labelled photos and computing power well beyond a
final-year project's scope. Instead, it uses a model that has already learned
to recognise people from millions of example images, which is standard,
accepted practice (the rationale for this choice — and for choosing YOLOv8
over heavier alternatives — is explained in detail in the Methodology
chapter).

### Following people: object tracking

Spotting a person in a single photo isn't enough — the system needs to know
that the person it saw in frame 1 is *the same person* it sees in frame 2,
frame 3, and so on, so it can measure things like "how long has this person
been standing in this spot?". This is called **tracking**, and it's a
genuinely hard problem: people overlap, walk behind each other, briefly leave
the frame, and so on.

The system supports two different, well-established tracking algorithms —
**ByteTrack** and **BoT-SORT** — and can switch between them with a single
setting. Both work by giving each detected person a persistent "name tag"
(technically called a **track ID**, just a number) and trying to keep that
same number attached to the same physical person across frames, by comparing
where boxes are from one frame to the next (and, in BoT-SORT's case,
additionally comparing what each person *looks like*, which costs more
computing power but can help in crowded scenes).

**Both have been tried and measured against each other** — not just chosen
on paper. ByteTrack ran at roughly 16.4 frames per second on the test
machine versus BoT-SORT's 14.3 (about 15% faster), while both kept a single,
unbroken "name tag" on the one test subject with zero mix-ups. The full
comparison, with the reasoning about *why* this makes sense and what it would
take to see a difference between them, is in the evaluation results
(§7 below, and Chapter 5 of the dissertation).

### Where on the screen is "in the zone"?

For each tracked person, the system calculates the centre point of the box
drawn around them, and checks whether that point falls inside a "zone" — a
shape drawn on the camera's view (see §6.3 for how an operator draws one).
Zones are stored as a list of corner points expressed as *fractions* of the
image's width and height (e.g. "40% across, 5% down") rather than fixed pixel
positions. This matters because it means a zone drawn once works correctly no
matter what resolution the camera happens to be streaming at — a small,
unglamorous detail that was a deliberate design decision, not an accident.

## 4. The "brain": deciding what counts as loitering or intrusion

Spotting that "person #7 is currently standing inside the rectangle called
`window-area`" is not, by itself, an alert — it's just a raw fact, true many
times per second. The **behaviour engine** is the component that turns a
stream of these raw facts into meaningful, human-relevant events. It runs
completely separately from the camera-watching code, which made it possible
to test it thoroughly on its own, feeding it made-up scenarios and checking
its decisions — without needing a camera, a video, or even a computer powerful
enough to run the AI model.

It works like a small rulebook applied moment-to-moment to every tracked
person, in every zone they might be near:

- **"Are you really in the zone, or did the camera just blink?"** — Before
  confirming someone has *entered* a zone, the engine waits for a small,
  configurable number of consecutive frames showing them inside it (this is
  called **debouncing**, and it exists to stop a single flickery, uncertain
  detection from counting as a real entry — the same idea as a light switch
  with a slight delay so it doesn't flicker on a power blip). The same idea
  applies in reverse when someone leaves.
- **"You just walked in — that's an intrusion."** The moment an entry is
  confirmed, if the zone has intrusion-alerts switched on, the engine raises
  an intrusion event. This happens once per visit — if the same person stands
  there for ten minutes, it does not raise ten intrusion alerts; it raised one,
  the moment they arrived.
- **"You've been here a while now — that's loitering."** While someone
  remains confirmed inside a zone, the engine adds up how long they've stayed
  (their **dwell time**). The instant that running total crosses a configured
  threshold (say, 30 seconds, or 5 seconds for a quick test), and assuming
  loitering-alerts are switched on for that zone, it raises a loitering event
  — again, exactly once per visit, no matter how much longer they then stay.
- **"Don't repeat yourself."** Even with the above one-per-visit rules, a
  system that's a bit too eager could still flood an operator with
  near-duplicate alerts (e.g. if someone steps one foot out of the zone and
  back in). A **cooldown timer** — a configurable number of seconds — prevents
  the same kind of alert for the same person in the same zone from firing
  again too soon, the same way a smoke alarm has a "snooze" so it doesn't
  scream every five seconds about the same whiff of smoke.
- **"You left — clean slate."** Once someone is confirmed to have left a
  zone, all of the above resets for them: if they come back later, it's
  treated as a brand-new visit, capable of triggering both kinds of alert
  again.

Every one of these behaviours — the thresholds, the cooldowns, whether
loitering/intrusion alerts are even switched on — can be configured
**separately for each zone**. A strict 5-second rule on a server-room doorway
and a relaxed 60-second rule on an open lobby can both exist at the same time,
on the same camera, with no code changes — just settings an operator chooses
through the dashboard.

## 5. The "filing cabinet and phone tree": the backend and database

Once the behaviour engine raises an event, it needs to be (a) permanently
recorded, (b) made sense of in context, and (c) instantly communicated to
whoever is watching. That's the backend's job — a server program with a proper
database (PostgreSQL) behind it.

### Recording every alert

Every single alert — what kind it was, which camera and zone it came from,
which tracked person triggered it, when it happened, and a link to a
photograph of the moment — is written permanently to the database. Nothing is
ever silently lost; even alerts that fail to be delivered are logged so the
failure itself is visible.

### Turning a flood of alerts into manageable "incidents"

Here's a subtlety that matters a lot in practice: if someone loiters for five
straight minutes, the system doesn't raise one alert — thanks to the cooldown
described above, it raises a fresh loitering alert roughly every ten seconds
for as long as they stay. Without something smarter happening next, an
operator's screen would fill up with thirty near-identical entries about what
is, in reality, *one ongoing situation*.

To solve this, the backend automatically groups related alerts into
**incidents**. When a new alert comes in, the system asks: "is there already
an open incident for this same camera and zone, from within the last few
minutes (5 minutes by default — and this window can be tuned by whoever runs
the system, because what counts as 'the same situation' is a judgement call,
not a fixed law of nature)?" If yes, the new alert is simply added to that
existing incident. If no, a brand-new incident is created — and given a
starting priority automatically (an intrusion starts as "high priority", a
loitering event as "medium", on the reasoning that someone actively entering a
forbidden area is generally more urgent than someone merely lingering).

### Giving incidents a life cycle an operator can manage

Each incident moves through clear stages that mirror how a real security desk
actually works: it starts **open**, an operator can mark it
**acknowledged** (seen, being looked at), then **in progress** (actively being
handled, e.g. someone has been sent to check), and finally **resolved** or
**dismissed**. The system enforces sensible rules about which transitions are
allowed (you can't "un-resolve" something through the normal flow, for
instance), and every single status change and operator action is permanently
logged with who did it and when — an audit trail, the same idea as a
hospital's patient chart, where every entry is signed, dated, and never
erased.

### Telling everyone the instant something happens

Rather than have the dashboard repeatedly ask the server "anything new?
anything new? anything new?" every few seconds (which wastes effort and still
leaves a delay), the backend keeps a single open "phone line" to every
connected dashboard and **pushes** news down it the moment something changes
— a new alert, a status change, a newly drawn zone, anything. This is a
standard web technology called **Server-Sent Events**; the practical effect is
that an operator sees a new alert appear on their screen in well under a
second of it actually happening, with no "refresh" button and no polling
delay.

### Managing cameras from the dashboard ("Sources")

The backend also keeps track of every registered camera or video source
("source" in the system's terminology — could be a webcam, a network camera
feed, or an uploaded video file), including whether it's currently switched on
or off. When an operator clicks "Start" on a camera in the dashboard, the
backend literally launches a fresh copy of the vision-pipeline program (§3) as
a background process configured for that specific camera, and tracks it so it
can be stopped again on request. This is what turns the system from "a script
a developer runs by hand in a terminal" into "a tool an operator switches
cameras on and off with a button click".

## 6. The "control room": the dashboard

The dashboard is the web page an operator actually looks at. It is organised
into three simple tabs:

### 6.1 Command — the live view

The main screen: currently active alerts, a sense of how many incidents are
open, and overall system health — the kind of "at a glance, is everything
okay right now?" screen a security desk would have front and centre.

### 6.2 Event Log — the history, with evidence and actions

A scrollable, filterable record of every alert that has ever happened, each
one showing:

- when it happened and what kind it was (loitering / intrusion),
- which camera and zone,
- a **photograph taken at the exact moment of the alert** (see §6.4 — this is
  not a generic icon; it's the actual frame the camera saw), and
- if the alert is part of an incident, a colour-coded status badge plus
  buttons to **Acknowledge**, **Escalate**, or **Resolve** it right there —
  each of which is a real action sent to the backend and permanently logged,
  not just a cosmetic button press.

### 6.3 Hardware — registering cameras and drawing zones

This is where an operator sets the system up: registering a new camera
(webcam, network stream, or uploading a video file), starting and stopping it,
watching a **live preview** of what it currently sees, and — the most
hands-on part — **drawing the watch zones directly on top of that live
preview** by clicking points on the screen to outline a shape. The moment
that shape is saved, it is converted into the same fractional coordinate
format the vision pipeline understands (§3), stored in the database, and
picked up by the running camera within about 15 seconds — no restart, no
configuration file to edit by hand, no developer involvement. An operator who
has never seen a line of code can configure exactly what a camera watches for
and where, just by clicking on what they see.

### 6.4 The photographic evidence

The instant any alert is raised, the system saves a still photo of *that exact
frame* — the one that triggered the alert — to disk, names it predictably
(camera, timestamp, alert type), and links it permanently to that alert
record. The dashboard then simply displays that photo as a thumbnail next to
the alert. The deliberate choice here was a single clear photo per event
rather than continuously recording video: it gives an operator immediate,
unambiguous proof of what the camera saw, without the storage space, cost, and
complexity that full continuous recording would add — appropriate for a
prototype whose job is to prove the alerting idea works end-to-end (continuous
recording with a rolling buffer is identified as a natural next step for
future work, not something this version needed to do).

## 7. Proving it actually works: the evaluation

Anyone can claim a system "works" by glancing at it once and seeing an alert
pop up. That is not good enough evidence for an academic project — and,
honestly, it's not good enough evidence for anything you'd actually want to
rely on. So a proper, measured test was carried out, and — importantly — it
did its job: **it found two real, completely silent bugs that a casual look
would never have caught.**

### How the test was set up

A short video clip (9 seconds, one person standing continuously near a
window) was annotated by hand with the **expected** alerts — i.e. "an
intrusion alert should appear at roughly the half-second mark, and a loitering
alert at roughly the 5.5-second mark, given these settings". The pipeline was
then run against that clip — twice, once with each tracking algorithm — and
its actual output was compared against that hand-written expectation, point by
point, using standard scoring measures borrowed from the field (precision,
recall, F1 score, accuracy — all explained in the dissertation's Methodology
and Evaluation chapters in plain terms for readers unfamiliar with them).

### What the test found — including two real defects

On the very first attempt, the system produced **zero alerts** — nothing,
despite a person clearly standing in the zone for the entire clip. Digging
into why revealed something subtle: the AI library does some one-time setup
work the very first time it's asked to track something, and that one-time
delay was wrongly being counted as if it were a normal frame's worth of time —
which made the system think a huge amount of time had passed on literally the
first frame, instantly (and wrongly) triggering — and then permanently
suppressing — the very alert it should have raised moments later. The fix was
simple once understood: make the system do that one-time setup work
*quietly, before it starts the clock*, exactly the way you'd warm up a car
engine before setting off on a timed drive rather than starting the stopwatch
the moment you turn the key.

Fixing that revealed a **second**, independent problem: loitering alerts now
worked, but intrusion alerts still never appeared. The cause was a subtle
ordering mistake — the system was checking "is this person's tracking history
long enough to be trusted yet?" *after* it had already asked the
decision-making engine to make its call, rather than *before*. Because the
engine "uses up" its one-alert-per-visit allowance the instant it decides to
raise an alert — even if that decision is then thrown away for being
premature — anyone who happened to already be standing in a zone the moment
they were first noticed would *never* receive an intrusion alert, ever, for
that visit. The fix was to flip the order: check whether the tracking history
is trustworthy *first*, and only consult the decision-making engine once it
is.

Both fixes were made, and the test was **run again from scratch** — and this
time, both alert types appeared, at very close to their expected moments (well
within half a second of the predicted time, against alerts that are only
expected to roughly match within a two-second window — comfortably accurate).

### The final, measured results

After both fixes, scoring the system's output against the hand-written
expectations gave a **perfect result on every measure that applies to this
test** — for *both* tracking algorithms:

| What was measured | ByteTrack | BoT-SORT |
|---|---|---|
| Correct alerts found / missed / false alarms | 2 found, 0 missed, 0 false alarms | 2 found, 0 missed, 0 false alarms |
| Precision (of the alerts raised, how many were correct) | 100% | 100% |
| Recall (of the alerts that should have appeared, how many did) | 100% | 100% |
| Overall accuracy | 100% | 100% |
| How close the alert timing was to expected | within ~0.2–0.4 seconds | within ~0.2–0.4 seconds |
| Processing speed | ~16.4 frames per second | ~14.3 frames per second |

In short: on this test, the system caught everything it should have, raised
nothing it shouldn't have, and did so within a fraction of a second of when a
human would expect to see it.

### Being honest about what this test does *not* prove

A good evaluation is honest about its limits, and so is this one:

- **It is one short clip with one person and no occlusion** (no one walking
  behind anyone else). It proves the alerting *machinery* works correctly
  end-to-end, and gives real, if narrow, speed/accuracy numbers — but it
  cannot yet say how the system behaves with several people at once, people
  briefly hiding behind each other, different lighting, or people who walk
  *through* a zone without lingering (a "false alarm" scenario). A
  presentation-ready evaluation would add clips covering exactly those
  situations.
- **The clip itself is stand-in stock footage with a visible watermark** —
  perfectly fine for testing whether the *measuring* process works correctly,
  but it should be swapped for real campus footage before any final
  demonstration or submission.
- **One technical quirk was found and documented (not yet fixed), because
  fixing it would change how the system measures time, which is a bigger
  change than this evaluation needed**: when reading from a *video file* (as
  opposed to a live camera), the computer can decode frames faster than they
  would actually have played in real life — so the system's internal "how long
  has this person been here?" clock can run faster than the video's own
  timeline suggests. This has **no effect on a live camera** (where
  real-world time and the system's clock are naturally the same thing); it
  only matters when testing against pre-recorded clips, and the evaluation
  process accounts for it by re-aligning everything onto a consistent
  timeline before scoring. A complete fix would have the system record both
  "real-world time" and "video time" for every alert — a sensible item for
  future work.

## 8. What this all adds up to: status summary

**Built, working, and measured:**

- A working "eyes" stage that spots and tracks people in real video, with a
  choice of two industry-standard tracking algorithms, both measured
  side-by-side.
- A working "brain" that turns raw position data into meaningful, deduplicated
  loitering and intrusion alerts, fully configurable per zone, and testable in
  complete isolation from the camera and AI components.
- A working backend that permanently records every alert, intelligently groups
  related alerts into manageable incidents with a proper status workflow and
  audit trail, and instantly notifies connected dashboards the moment anything
  changes.
- A working dashboard that lets a non-technical operator monitor live alerts,
  review history with photographic evidence, take real triage actions
  (acknowledge/escalate/resolve), register and control cameras, and **draw
  watch-zones directly on a live camera preview with mouse clicks** — the
  entire loop, from "configure what to watch for" to "see it caught on
  camera", works without anyone touching a line of code or a configuration
  file.
- A real, measured evaluation that didn't just confirm the system works — it
  actively *found and fixed* two genuine, silent defects that would otherwise
  have shipped unnoticed, and then proved (with numbers, not impressions) that
  the fixed system performs perfectly on the test it was given.

**Known, honestly-documented gaps (not hidden, not glossed over):**

- The evaluation so far covers one short clip with a single person — broader,
  multi-person, occlusion, and false-alarm test footage is the natural next
  step before a final demonstration.
- The test footage itself is a watermarked stand-in and should be replaced
  with real campus footage.
- A small number of low-impact technical loose ends exist (a frontend button
  that calls a server feature that was never finished — but isn't connected to
  anything a user can actually click; a timing quirk that only matters when
  testing against pre-recorded video, not live cameras; a couple of duplicated
  lines of setup code) — none of which affect the system's core promise:
  watch the camera, notice the two target behaviours, alert a human, and let
  them act on it.

---

## Glossary (plain-language definitions of terms used above)

- **AI model** — a computer program that has "learned" to perform a task (like
  recognising people in photos) by being shown a great many examples, rather
  than being explicitly programmed with rules for every case.
- **Object detection** — finding and labelling things (e.g. "person", "chair")
  within a single still image.
- **Object tracking** — the harder follow-up problem: recognising that the
  "person" you found in this frame is the *same* person you found a moment
  ago, frame after frame, and giving them a consistent ID number to follow.
- **Zone** — a shape drawn on a camera's view marking an area the operator
  wants watched; stored as a list of corner points expressed as percentages of
  the image size, so it works at any resolution.
- **Dwell time** — how long, continuously, a tracked person has remained
  inside a zone.
- **Debouncing** — waiting for a brief run of consistent readings before
  trusting a change, so a single flickery or uncertain moment doesn't get
  treated as a real event (the light-switch-delay analogy).
- **Cooldown** — a minimum gap enforced between repeat alerts of the same kind
  for the same person/zone, so an ongoing situation produces a manageable
  trickle of alerts rather than a flood (the smoke-alarm-snooze analogy).
- **One-shot emission** — the rule that each kind of alert fires at most once
  per continuous visit to a zone, no matter how long that visit lasts.
- **Incident** — a backend-side grouping of related alerts that represent one
  ongoing real-world situation, so an operator manages "the person loitering
  by the window since 3:02pm" as a single thing, not thirty separate pings.
- **Audit trail** — a permanent, unchangeable record of who did what and when
  — the hospital-chart analogy: every entry stays, nothing is erased.
- **Server-Sent Events (push updates)** — a way for a server to immediately
  notify connected web pages the instant something changes, instead of those
  pages having to repeatedly ask "anything new yet?" on a timer.
- **Precision / Recall / F1 / Accuracy** — standard ways of scoring how good a
  detection system is: precision asks "of the alerts you raised, how many were
  actually correct?"; recall asks "of the alerts that *should* have happened,
  how many did you actually catch?"; F1 is a single number that balances the
  two; accuracy is the overall correct-vs-total rate. All four were 100% on
  the test described in §7.
- **Frames per second (fps)** — how many individual images the system can
  fully analyse every second; a rough measure of how "real-time" the system
  is on the hardware it's running on.
