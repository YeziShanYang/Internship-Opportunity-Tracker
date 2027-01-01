# Upkeep log

One entry per upkeep pass (`.claude/skills/daily-upkeep/SKILL.md`), newest first.

## 2027-01-01

**Health.** 257 of 265 sources healthy. The first digest after the 12-31 merge arrived:
17 minutes, 124 model calls against the cap of 250, 300 changes. Workday refused 37 of 118
descriptions, down from 189 of 206; one day, so not yet a trend.
- SIG and GTS: still down with iCIMS.
- blueshift-careers: a "please wait" page for one morning; reads again. Row left alone.
- witg-stock-pitch: /competition redirects to /past-events. Re-pointed.
- Bulk boards: about a dozen new rows did not name the employer, because the digest
  trusted the model's programme name ("Open Roles" was Trillium). It now uses the employer.
- Bulk boards: verdicts for roles linked from a firm's own domain were all stored under
  "Small-company boards", so C3 AI, IXL and Stripe shared one "Software Engineer" answer.
  Now keyed on the firm. The 58 old rows are no longer matched and expire by themselves.
- A new bulk board no longer adds a "new section" line beside its postings.

**Sources.** 31 boards added from sonak11/internatlas, jordan-belfort-ai/Quant-Internships-2027
and the 12-31 backlog. Also read, nothing new: quant-scraper's two lists and bellavego's two
(their links go to their own site). Waiting: morph, tahoebio-ai, hivefinancialsystems,
octaura, metalenz, constellationspace, cypherpunk, goaly, enfos, datacor, silnahealth.com,
bayesianhealth, podium81, krollbondratingagency, icapitalnetwork, twosixtechnologies,
asteraearlycareer2027 (59 student rows, mostly chip design), samsungresearchamericainternship.

**Calibration.** Read the 110 rows of the table and the rule-outs of the new boards. An
"Operations Intern" at Engramme at SS is what the grid says (adjacent roles count at quant
and AI firms). No labels changed.

**Open question.** Trace Labs is quant/AI on one posting and tech on another.

## 2026-12-31

**Health.** 258 of 267 sources healthy.
- SIG and GTS: iCIMS, the vendor hosting both boards, has been offline since 2026-12-17
  after a security incident. Rows kept. SIG has an interim interest form.
- Walleye: its student board is empty, not broken. A Greenhouse board that states zero
  postings three mornings running is now accepted as empty.
- mehek-2027: the list has published nothing since 2026-11-22. Now `manual`.
- Three redirects: Stevens HFTC and LANL re-pointed; the Jane Street Preview page is gone,
  so its row was dropped and the programmes index watches for it.
- Bulk boards amca, headoutcareers and brightstar-ai deleted by their owners; removed.
- Workday: Cloudflare now challenges `urllib` as well. Boards are still read on the second
  pass, but 78-97% of descriptions have been refused daily since at least 12-14. The
  tracker now asks only for postings it has not seen. **Watch:** if the boards themselves
  stop reading on the second pass, they go to `manual`.
- Still down, checked daily: Volant (no DNS), Brevan Howard students, JPMC Fellowship,
  Optiver Ready Trader Go, HackPrinceton.

**Sources.** 67 boards added with the new `run.py mine`. Waiting, all found the same way:
gofundme, planetlabs, addepar1, inversionspace, galaxydigitalservices, raft, spacekinetic,
samsungresearchamericainternship, thealleninstitute, datacor (greenhouse); Relling,
starfish-space-inc, rescale, range, reliable-robotics, first-resonance, weave (ashby);
matchgroup, woven-by-toyota, pivotal (lever).

**Calibration.** Read all 167 judged rows of the 12-31 digest.
- Ten firms re-labeled as tech or finance: chip makers and test equipment (Marvell, Lam,
  Applied Materials, Teradyne, Toshiba's components arm), new-space (Sierra Space, York),
  Woven by Toyota, and Bain Capital and the Dalio Family Office, which are not quant firms.
- A corrected label now also reaches roles already ruled out under the old one.
- A copy of a posting that could not be read now follows the readable copy's class-year
  rule-out (two Brooks Running roles were printed as open and as "juniors and above").
- Role titles no longer land in the Company column, and "more › #LI-DNI" is stripped.

**Housekeeping.** #111 merged: Workday ids written `_Req-004119` now match across lists.
Test count updated.

**Open questions for later passes.** DC Water's "Water Infrastructure" interns and Imerys'
"Engineering Intern" are labeled data/AI and kept at B; Rocket Lab's "Spacecraft
Operations" is labeled software. All three look out of field. Castleton's "Operations &
Finance Leadership Program" is labeled quant.
