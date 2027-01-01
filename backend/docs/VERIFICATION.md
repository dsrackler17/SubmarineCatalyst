# Source verification, 2027-01-01

Every CRL and catalyst record goes through the same steps.

1. A record enters the queue: `python3 -m sc.intake load | existing | overrides`.
2. It needs a regulator, registry or SEC link, a place in that source, an exact quote and a publication time.
3. An administrator compares the record with the source in the review page and approves, disputes or rejects it.
4. Pages show "Source checked" with a link, "Disputed" or "Source not checked".
5. Once an event date is approved, the calendar, dashboard and detail page show it, with the stored date beside it.
   This needs one exact match on ticker, drug name and event type.
6. Changing a row's ticker, drug, indication or date removes its check.

A row without a drug name cannot be approved. A Form 483 claim needs a quote that names the Form 483. Until then pages
withhold it. Silence in a source means unknown, never "no".

## GRCE

The record is out of `crl-recovery.html` and in `seed/crl_intake.json`.

| Date | Source | Adds | Status |
|---|---|---|---|
| Apr 23, 2026 | [Company release](https://www.sec.gov/Archives/edgar/data/1444192/000114036126016324/ef20070593_ex99-1.htm) | CMC and nonclinical deficiencies; no new clinical data requested | Confirmed by the owner |
| Jul 28, 2026 | [Company release](https://www.sec.gov/Archives/edgar/data/1444192/000114036126029837/ef20078866_ex99-1.htm) | Type A minutes received. The meeting date is not stated. | Confirmed by the owner |
| Nov 12, 2026 | [Company release](https://www.sec.gov/Archives/edgar/data/0001444192/000114036126043308/ef20085030_ex99-1.htm) | Runway "through the end of calendar 2028", shown as management guidance with its source and date | Approved by the owner |
| Apr 23, 2026 | [FDA letter](https://download.open.fda.gov/crl/CRL_NDA220304_20260423_Redacted.pdf) | Names an "FDA Form 483" at a facility in the application | Approved by the owner, on condition that the letter supports it. It does. |

The company releases do not mention a Form 483. The FDA letter does, on page 3. It gives no inspection date, so the old claim
"within the last 18 months" stays removed. The facility is not named in the readable text.

GRCE's recovery estimate reads "Insufficient data", like every other company. See RESEARCH.md.

Approving the four records in the real database is still to do. It needs migrations 001 to 006.

**Source files.** The FDA letter was downloaded; its SHA-256 is stored with the record. The three SEC exhibits are kept as links, quotes and
dates only, because the SEC blocks automated downloads that give no contact. Save copies, or set `SEC_USER_AGENT`.

## Old page overrides

50 indications were typed into the pages. `sc.lookup` searched openFDA labels and ClinicalTrials.gov. These are leads, not approvals.

| Result | Count |
|---|---|
| An FDA label names the condition | 29 of 50 |
| Only a registered trial names it | 14 of 50 |
| The source found names another condition | 6 of 50 |
| Nothing found | 1 of 50 |

Look at these first:

- `pariglasgene`, `brecaparvovec`: listed as ornithine transcarbamylase deficiency. [The label](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=ef9144f5-10c3-47d9-a7c6-ab5ff11e9bf8) says glycogen storage disease type Ia.
- `lifyorli`, `relacorilant`: listed as Cushing's syndrome. [The label](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=6fcebfb5-19d6-4f63-b852-999d68a13729) says ovarian cancer.
- `bezuclastinib`: listed as systemic mastocytosis. [The label](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=5c4298b3-7bf5-41c9-b595-4c01c7e9252b) found is for GIST. Mastocytosis is a separate application.
- `anito-cel`: the search matched another drug. The full name `anitocabtagene` matches myeloma trials.
- `molbreevi`: nothing found.

## Claims on public pages

| Claim | Checked against | Result |
|---|---|---|
| GRCE CRL, Apr 23, 2026 | FDA letter | Correct. "Manufacturing CRL" now also says nonclinical. |
| REPL second CRL, Apr 10, 2026 | [FDA letter](https://download.open.fda.gov/crl/CRL_BLA125827_20260410.pdf) | Correct |
| RCKT Kresladi, "Mar 28, 2026" | [FDA release](https://www.fda.gov/news-events/press-announcements/fda-approves-first-gene-therapy-severe-leukocyte-adhesion-deficiency-type-i) | Approved Mar 26. Corrected. |
| ARVN approved 35 days early | openFDA NDA 219835, May 1, 2026 | Correct. The label needs an ESR1 mutation. Corrected. |
| VNDA Bysanti, Feb 20, 2026 | openFDA NDA 220358 | Correct |
| DNLI approved days before its goal date | openFDA BLA 761485 | Correct. FDA data says Mar 24; its release is dated Mar 25. |
| Stock moves (-64%, -52%, -20%, +8%, +45%) | none | **Not checked** against a price source |
| CRL type rates, timelines and price ranges | none | Labelled as the site's own estimates |

`openfda_crl` is a new source adapter. A test run read 471 published letters and refused 5 that lack a type or a usable file name.
The FDA does not publish every letter, so a missing letter proves nothing.
