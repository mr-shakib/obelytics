# FYDP — Final Year Design Project

> **Status (2026-12-08): hidden from the site.** The department runs the FYDP on another platform. Obelytics only takes the final marks per CO:
>
> 1. A course is created with the type **FYDP (Final Year Design Project)** and the full marks of each of its 12 COs (Create Course dialog, or "FYDP CO Marks" on the course page).
> 2. An **FYDP Committee** member (`fydp.marks.upload`) opens **FYDP Marks**, picks the course and semester, and downloads the template: every enrolled student, one column per CO with its full marks.
> 3. They fill it in (student ID, a mark per CO, `A` in every CO for an absent student) and upload it. Students are matched by ID; each mark goes to the student's own section. Nothing is saved until the checked file is confirmed.
>
> The guidebook module described below stays in the code with its API and tests. Its pages and navigation are switched off by `FYDP_GUIDEBOOK_ENABLED` in `frontend/lib/features.ts`.

The FYDP module runs the department's FYDP guidebook (v2.1, effective 21 September 2025) inside Obelytics: project groups, the phase-by-phase progression with its board decisions, per-CO marks, deliverables, supervision follow-ups and the Pre-Defense readiness check. Decided marks feed the normal OBE attainment pipeline.

Code: `backend/app/modules/fydp/`, migration `0065_fydp`, pages under `frontend/app/(dashboard)/fydp/` and `frontend/app/(student)/my-fydp/`. The guidebook PDF itself is an official university document and stays in `private/`.

## Guidebook → system

| Guidebook | In the system |
|---|---|
| Three phases, 20 / 30 / 50 marks, supervisor and examiner equal (§2) | `guidebook.py`: each phase's supervisor and examiner marks; validated so the CO split adds up to each evaluator's share |
| CO-wise marks distribution (last page) | Each phase's CO list with marks per evaluator; marks are entered per student × evaluator × CO |
| 40% to move on, board approval required (§3.1–3.2) | `gates.py`: approval is refused while any active member is under 40% of the phase total or marks are incomplete |
| Flowchart: revision, make-up, next semester (Figure 1) | Each checkpoint has an `on_fail`; a "not passed" decision opens the next attempt at the same checkpoint |
| Supervisory follow-ups: 2 in Title Defense, 2–3 in Phase-I (§4.2, §5.2) | Supervision meetings with the guidebook's checklist; the gate counts them |
| "Only sound proposals / fully ready teams are recommended" (§4.2, §6.2) | The supervisor's recommendation is required before the Title Defense and Pre-Defense boards |
| Deliverables per phase (§4.3, §5.3, §6.4) | Deliverables as links, accepted or returned by the supervisor; each is needed for a named checkpoint |
| Pre-Defense readiness gate; plagiarism under 30%, AI content under 25% (§3.3, §6.3) | Readiness check recorded by the Pre-Defense board; percentages come from the university's own checking tool |
| Final Defense with an external examiner (§2.1) | Phase-II examiner marks can only be entered by a board member with the external examiner role (or the committee) |
| CO–PO, learning domain, K, EP, EA mapping (§4.4, §5.4, §6.5, §7) | "Apply guidebook outcomes" creates CO1–CO12 on the FYDP course and maps PO, domain levels, K, EP1 and EA. A CO the course already maps to POs keeps its mapping; differences from the guidebook are reported |
| Result compilation by the FYDP Committee (§8) | "Compile marks" writes each student's decided marks into the course offering's marksheet; results then go through submit → approve → publish and appear in each student's own results |
| Research culture (§9) | Optional research outputs per group |

A revised guidebook becomes a new policy version (`fydp.policies`); each group keeps the version it started under.

## Who does what

| Role | Can |
|---|---|
| FYDP Committee (`fydp.manage`; also Program Coordinator and Super Admin) | Form groups, assign supervisors, set up boards, link terms and offerings, record decisions, compile results, enter any marks on an evaluator's behalf |
| Supervisor (any staff account set as a group's supervisor) | Record follow-ups, accept or return deliverables, recommend to a board, enter supervisor marks |
| Board member | Enter examiner marks (internal phases), record the Pre-Defense readiness check |
| External Examiner (new role) | Sees only the groups on their boards; enters Phase-II examiner marks |
| Student | Sees their group, what is still missing, decided marks and board notes; submits deliverable links |

Staff without `fydp.read` see only the groups they supervise or examine.

## From marks to attainment

1. Apply the guidebook outcomes to the FYDP course (once per curriculum).
2. In each phase's settings, link the attempt to the FYDP course offering of that term.
3. After the board decides, compile the offering. It writes each student's own marks in the same two places the Fall 2025 importer fills:
   - **the marksheet**: one column per phase, CO and evaluator (for example "Title Defense · CO1 · Supervisor", out of 3). The per-student results (My Results, the public result lookup, the report PDFs) are computed from it;
   - **one locked assessment per CO** (weight 100%), whose maximum is the supervisor's plus the examiner's marks for that CO. The attainment engine reads it for the course-level figures.

   Both give a CO as marks obtained ÷ maximum. There are no exam questions: every column is a CO.
4. The offering's results go through the usual workflow. Once published, each student sees their own CO and PO attainment for the course, and publishing runs the attainment engine for the course-level figures.

A phase marks only some of the 12 COs, so a student's result for one phase shows only the POs that phase assesses. POs mapped to the course but not marked in that offering are left out rather than shown as 0%.

The compiled marksheet is read-only on the section's page (the "Defense marks" tab): marks change on the group's FYDP page, then the offering is compiled again. Thesis/defense courses need no mid-term marks before the section teacher submits.

Where marks count is decided by the course's own CO–PO map. "Apply guidebook outcomes" adds the guidebook's CO–PO links only to COs that have none; a CO already mapped keeps its mapping, and the report lists where it differs from the guidebook.

Compiling refuses an offering that already holds other assessments or marksheet questions, an offering whose results are past draft, and an offering where groups at different phases would get different CO maxima. Compiling again replaces what the previous compile wrote.

## Interpretations to confirm

These were settled by default so the build could start; each is one place in the code.

- **Registration.** The module does not assume whether FYDP is one course code or three. Every examined phase is linked to an offering, so both work.
- **Marks are per student**, not per group. The marks grid has a "same as first member" shortcut.
- **The CO-wise table is one evaluator's split** (it adds up to 50): supervisor and examiner each split their phase marks the same way.
- **The 40% rule applies to each member's combined phase total** (supervisor + examiner), and every active member must pass for the group to move on.
- **External examiners log in** with a limited role; the committee can also enter marks for them.
- **Deliverables are links** (Drive, OneDrive, GitHub), not uploaded files.
- The guidebook gives no CO–PO correlation level, so applied CO–PO links use weight 3.
- Only EP1 is mapped automatically; EP2–EP7 ("some or more") depend on the project.
- Phase-II has no minimum number of follow-ups (the guidebook asks for structured reviews without a number).
- The Pre-Defense carries no marks; it is a pass/make-up gate.
- New COs get a placeholder statement to be replaced from the course outline. COs that already exist with the same code are reused.

## Demo data

`python -m scripts.seed_fydp_demo --org-id <demo org id>` seeds six synthetic groups at different points of the progression into a demo organization, plus an internal evaluator, an external examiner and an FYDP Committee account (password `Demo@2026`). It refuses any organization not flagged `is_demo`.

It also creates an FYDP course, CSE499 Final Year Design Project, with the guidebook's COs and CO–PO map, and an offering of it (section FYDP-DEMO) holding DEMO-FYDP-02's students, with the demo teacher as section teacher. To follow marks into a student's results:

1. As the committee, open DEMO-FYDP-02. In the Title Defense card's Settings, pick "CSE499 · Section FYDP-DEMO", save, then Approve.
2. In the Guidebook & OBE tab, pick the same offering and press Compile marks.
3. As `teacher@demo.example.edu`: My Sections → CSE499 → Submit Report, enter any Google Drive folder link, and submit.
4. As `admin@demo.example.edu`: Result Submissions → Final Year Design Project → Open Drive Link → Submit 1 section to Program Coordinator → Approve & publish. (The demo has no Module Leader account; a Program Coordinator only sees courses a Module Leader has passed up.)
5. As `student@demo.example.edu`: My Results shows CSE499 with CO1–CO3 and PO1, PO2, PO4.

Running the script again on a seeded organization only adds the course and offering if they are missing.
