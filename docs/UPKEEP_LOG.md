# Upkeep log

One entry per upkeep pass (`.claude/skills/daily-upkeep/SKILL.md`), newest first.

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
Its optional sample script was dropped from the architecture notes; a paid job-data API
is not something the tracker will use. Test count updated.

**Open questions for later passes.** DC Water's "Water Infrastructure" interns and Imerys'
"Engineering Intern" are labeled data/AI and kept at B; Rocket Lab's "Spacecraft
Operations" is labeled software. All three look out of field. Castleton's "Operations &
Finance Leadership Program" is labeled quant.
