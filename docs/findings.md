# Findings

What the data shows, with the evidence for each point and how sure we are. Counts are as of 14 December 2026 unless
a section says otherwise. Ideas that turned out wrong are kept in the last section, so nobody repeats them.

## 1. The October gap (confirmed with official files and reviewed; closed on 16 December)

**Update of 22 December 2026: it was late.** The Commission's version of 16 December holds all 1,569 rows of act 2026/2281,
65 days after the act. Every row is found by its tax or registration number, and 1,567 also by exact name. The list grew
from 6,443 to 8,009 records, and its 1,569 new records all cite this act. The 7 rows of act 2026/2278 on North Korea are
still not in it. The rest of this section describes the list of 10 December, as we wrote it then.

**Verdict: the gap is confirmed, the cause is unknown, and it may simply be late.** Almost none of the names the EU
published in two acts on 12 October 2026 can be found in its public list of 10 December. The acts were 59 days old then,
and six other acts took 70 to 175 days to arrive in full. So October's size is unusual, but its age isn't. Say
"not found in the public list", never "missing for good" or "forgotten".

| Act of 12 October | People | Entities | Found in the list of 10 December |
|---|---:|---:|---:|
| 2026/2281, Russia's arms industry | 743 | 826 | 7 of 1,569 |
| 2026/2278, North Korea | 3 | 4 | 0 of 7 |
| 2026/2292, elections in occupied Ukraine | 77 | 0 | 77 of 77 |

**The evidence**

- **The counts are the EU's own.** They come from the annex rows on EUR-Lex. The acts' recitals give the same totals,
  and the row numbers run without a gap.
- **The list is the Commission's own.** We downloaded it without an account. It was generated on 10 December and is
  byte-identical to our archived copy.
- **The search works.** It looks for exact names in Latin and Cyrillic, loose spellings, and tax or registration
  numbers. The same search finds all 77 people of act 2026/2292, and all 9 people and 45 companies of act 2026/1361.
- **It can't use birth dates.** Act 2026/2281 gives none for its 743 people. It gives a tax or registration number for
  every row, but only 1,531 of the 6,443 records in the list hold a long number (10 to 15 digits). So the check
  rests mostly on names.
- **There is no room for the missing names.** Only 233 records have an ID that wasn't there on 12 October, and 77 of them
  belong to act 2026/2292. So at least 1,420 of the 1,576 rows have no new record, however they might be spelled or dated.
- **The 7 are older listings or namesakes.** None is dated 12 October or cites act 2026/2281.
  - Three people had already been sanctioned. Their tax numbers are in the EU's own regulation of 28 September. Two were
    in the list on 12 October: rows 2445 and 2784, though the list gives no number for the second. The third, row 2759,
    was sanctioned on 7 August, and its record EU.15037 first appeared on 20 November.
  - For the other four only the name is the same. The two companies among them have other numbers in the list.
- **A looser test changes little.** Without words such as "joint stock company", 10 more companies share a name with a
  record. All of those records were listed before 12 October, and for 9 of the 10 companies the numbers differ.
- **20 random rows, checked one by one:** 15 from the arms industry and 5 from North Korea. The most similar name in the
  whole list always belongs to an older record, at most 90% alike. Where both have a number, the numbers differ.

**Innocent explanations we looked for**

| Explanation | What we found |
|---|---|
| It starts later | No. All three acts entered into force on 12 October |
| It was repealed or corrected | No correction on EUR-Lex. The EU's consolidated regulation of 16 November holds all 1,569 rows, each with its tax or registration number |
| It is in another official file | No. The XML, CSV and PDF files hold the same 6,443 records and never cite the two acts |
| It is filed under another date or act | No. The search ignores dates and act numbers |
| Our copies are incomplete | No. Eight of our 19 versions are identical to Internet Archive copies, from before and after 12 October |
| The Commission announced a delay | Nothing about this package. Its dataset page says in general that updates "are delayed" |
| It is simply late | **Quite possible, and the strongest innocent explanation.** See the table below |

**On 10 December the October acts were 59 days old.** Of the 18 acts that arrived in full, these six took longer:

| Act | Published | Last name first seen in the list | Days |
|---|---|---|---:|
| 2026/1055 | 11 May | 20 July | 70 |
| 2026/1883 | 30 July | 23 October | 85 |
| 2026/1940 | 7 August | 20 November | 105 |
| 2026/1177 | 28 May | 22 September | 117 |
| 2026/1356 | 15 June | 23 October | 130 |
| 2026/1361 | 15 June | 7 December | 175 |

The third act of 12 October, 2026/2292, arrived after 56 days. So acts of the same day don't arrive together.

**The EU Sanctions Map is not evidence.** It links to both acts, but its names for the Ukraine programme are a copy of
the list of 15 October: the same 2,953 records. It also has none of the 77 people who did arrive. So it isn't a separate
source.

**A clue, not proof:** the EU's record numbers skip 820, 1,598 and 1,964 in a row, all after number 15043. Before that the
longest gap was 82. Records may have been prepared but not published. A new numbering system is another possible reason:
shortly before the first of these gaps the form changes from EU.15026.3 to EU.15034, although the old form returns later.

**What we still can't know:** why the names are missing, whether banks get them another way, such as from a supplier or
a list behind a login, and when they will arrive.

**Reproduce it:** `make october` for the counts, the search, the days and section 2. `uv run python
research/explanations.py` and `research/wayback_check.py` cover the explanations and the Sanctions Map. The PDF was
checked once by hand, with the same result.

## 2. October isn't an exception (first look, not the full measurement)

Of 36 acts that added names between April and November 2026, 18 were found in full on 10 December, 1 in part and 17 not
at all.

**"Found" means a record that is new since the act.** A name can be in the list already, through an older act. "Not at
all" means under 1%, because two of the 1,569 October names match a newer record of another act.

| Programme | Acts not found |
|---|---|
| Russia, destabilising activities | 2026/885, 1710, 2165, 2558 |
| Ukraine, territorial integrity | 2026/2281, 2333, 2574 |
| Russia, human rights | 2026/1362, 2193 |
| Human rights, worldwide | 2026/1720, 1895 |
| Hamas, Moldova, chemical weapons, cyber-attacks, Iran, North Korea | 2026/1174, 1358, 1541, 1714, 1851, 2278 |

- **Many may simply be late.** The 17 were 24 to 233 days old on 10 December, and the youngest two, 2026/2558 and 2574,
  only 24 days. The 18 that arrived took 1 to 175 days.
- **Four are older than the slowest arrival:** 2026/885, 1174, 1358 and 1362, at 178 to 233 days.
- **The oldest, 2026/885 of 21 April, needs care.** It names two companies. One was listed in June 2023 under the Ukraine
  programme, with the same registration number (EU.10347.27), so a bank that loads the list already blocks it. Only the
  new listing isn't there. In 2026/2558, row 21 has the same name as EU.10499.73, with no number to compare.
- **Each of these programmes is in the list**, with older records. So a programme that is left out can't explain it.
- **It isn't a simple queue.** In four programmes a later act arrived while an earlier one is still missing.
- **A second count agrees.** Without using names, there is no record with the programme and date of any of the 17. The only
  exception is act 2026/2281, where the 77 records of that day belong to act 2026/2292.
- **The partial one, 2026/1708,** has 13 of 16, and exactly 13 records cite it. The other three, entities in rows 5, 6 and
  7, have no record at all. It isn't a matter of spelling.
- **Three of the 17 were corrected later, which changes no count.** The correction to 2026/1362 (9 July) changes the names in
  one entry, and the one to 2026/1714 (30 July) the details in one entry. The one to 2026/2574 (7 December) renumbers 101
  companies. An independent review also searched for the corrected names and didn't find them.
- **Where the recitals give a number, our row count matches it.** Nine of the 36 acts give none that our script can read.

**Now read as well:** the 11 acts that our first script couldn't read. Seven add 16 entries: six acts on UN lists (2026/819, 830,
1051, 1393, 1880 and 2191) and 2026/2616 on terrorism, of 23 November. Only 11 of the 16 are new names: 2026/2191 moves five
from the EU's own annex to the UN's, so they were already sanctioned. One only changes entries and three are out of
scope. So since 1 April, 44 acts added 2,415 entries, with these five moves and some names that appear twice. Each of the 44 says
in its recitals how many, and our count is the same. Run `make annexes`. Section 8 says whether these seven arrived, and gives the days for every act.

A separate prototype gave the same 18, 1 and 17, but it reads the same files in a similar way. The general method of
section 8 gives them again, with no rule for any act: see section 8.

## 3. A wrong date in the official file (seen directly, one case)

Act 2026/2292 is dated 12 October 2026 on EUR-Lex. The consolidated file gives its publication and
entry-into-force dates as **15 June 2026**. The 77 records themselves carry the right
`designationDate`. Anyone measuring delay from the act's date would be wrong by four months.

A second oddity: act 2018/1231 is listed with a 2017 publication date. Checked on EUR-Lex: it dates the act 13
September 2018, so the list is a year off, and the same holds for 2018/1230. Section 9 has every wrong date found.

## 4. The list changes in bursts, and the 1,158 "changes" were mostly not the EU's (official files)

**In the official files, few existing records change.** From the version of 31 March to that of 10 December, 40 records
changed their content, in four versions only: 10 April (4), 8 May (4), 23 October (26) and 7 December (6). New records
come in bursts: 222 on 31 July, 147 on 7 December and 120 on 24 April. On 10 December 52 records got a new EU ID.
`make db` prints every pair of versions in a row and checks that applying the changes to one gives the next.

**The 1,158 changes between 16 and 23 October came from OpenSanctions,** which we used before we had the official files.
The 16th had the same official file as the 15th, and OpenSanctions' saved export of the 15th against that of the 23rd
gives exactly 1,158 records with another display name or other details. Each falls in one of these groups:

| What changed in OpenSanctions' record | Records |
|---|---:|
| Only its display name, which became another of the record's own names | 1,131 |
| ... while the EU's record was byte for byte the same | 686 |
| ... while the EU only changed the order of the record's elements | 445 |
| The content of the official record changed | 26 |
| The EU reissued the record under a new ID (EU.14292.14 became EU.15015.35) | 1 |
| **Total** | **1,158** |

- **So 1,131 are no change at all.** OpenSanctions picks one of a record's names to show, and it picked another one. For
  686 the EU's file didn't change, so that choice is OpenSanctions' own.
- **The EU's file did reorder a lot:** 1,754 records differ byte for byte, but 1,728 only in the order of their elements.
  Our database ignores that order and extra spaces, so they never count as a change.
- **The 26 real changes are all in the Al-Qaida programme,** 17 people and 9 entities. All now cite act 2026/1960 (6) or
  2026/1965 (20), of 21 and 27 August, which replace 7 and 21 entries. In 25 the names cite the new act too. On their
  names, 17 got a function, 16 a remark and 6 a new, changed or removed alias. 9 got a designation date, 6 an address,
  5 a birth date, 3 an identification number and 1 a citizenship. The acts replace 28 entries and 26 records changed;
  the other two aren't checked yet.

**Noise inside a changed record:** a value that only moves to another item, because the EU renumbered it, is
"moved". One that differs only in case, spaces or punctuation is "spelling", and only in word order "word order". Of the
26, none changes in noise alone: 117 changed fields are moved, 921 are real.

Reproduce it with `uv run python research/october_changes.py`. It reads OpenSanctions' files only to explain their figure;
nothing we publish depends on them.

## 5. Many records have little to match on

Of 4,531 people in the 12 December version, 706 (16%) have no birth date and 2,378 (52%) have no
separate alias. That may be faithful to the source, so it is a limitation and not necessarily an error.

## 6. Records cite the latest act, not the base regulation

6,415 of 6,443 records cite a legal act, usually the one that added or amended them, such as
2024/753, and not the base regulation, such as 269/2014. Only 81 directly match a regulation cited in
Dutch sanctions rules, so a direct join to Dutch law doesn't work.

## 7. Broken EU links in Dutch law (solid, separate from the main question)

[lean-dutch-law][ruben] by Ruben de Groot found 2,524 malformed EU links in Dutch legislation data.
We found the cause for 2,513 of them: year and number are swapped, 1900 is added, or both. For
example, Regulation 2021/1275 became `33175R2021` instead of `32021R1275`.

- 31 of 333 EU links in Dutch sanctions rules are affected, across 10 regulations.
- At least 89 more links are wrong but look valid, so a format check misses them.
- The mistakes are in the link codes. The legal text is right.

Run `uv run python research/celex_pattern.py <path to lean-dutch-law>` for the main counts. The 31 and
the 89 came from one-off queries and aren't in that script yet.

## 8. Arrival per act (general method, reviewed)

**On 22 December:** of the 36 EU acts at least 30 days old, 19 had arrived in full, 1 in part and 16 not at all, and 8 were
complete within 30 days. The text below is as of 14 December.

**Headline:** of the 31 EU acts that were at least 30 days old on 11 December and added names we wait for,
**15 had arrived in full, 1 in part and 15 not at all. 5 were complete within 30 days.** 7 younger acts and 39 with nothing
new come next to it; none is "cannot tell". The same holds on 14 December, the last day checked. Every act is in
`data/arrivals.csv`, described in `docs/tables.md`.

- **The rule** is the one in `docs/definitions.md`: the first version with a record of the act's programme that matches a
  name or long number and cites the act or its parallel decision, one record per row. 576 of 2,410 new listings arrived:
  360 through a record that cites the act and 216 its twin; none needed the date alone.
- **By matching step:** 503 of the 576 have the same name character for character, 70 the
  same words, 2 a similar name with a shared birth date or number, and 1 two shared long numbers.
- **What the judges said (judged by AI, not checked by a person):** two judges agree on 97 of 100 pairs. All 23
  judged pairs that are arrivals, the number arrival among them, are the same party for both. But a similar name
  confirmed only by a citation of the act was another party every time (12 of 12), and one shared number was not
  the same party in 7 of 7. So both no longer count; no arrival changed.
- **How often each step is right (judged by AI, not checked by a person).** A pair is "same" only if
  both judges say so. Intervals are 95% exact intervals; with samples this small they are wide.

  | Step | Judged pairs among the 100 that pass it | Same | 95% interval |
  |---|---:|---:|---|
  | exact | 14 | 14 | 77% to 100% |
  | normalised | 13 | 11 (1 different, 1 unsettled) | 55% to 98% |
  | similar | 0 | | |
  | number | 1 | 1 | one pair shows no rate |
  | none | 72 | 0 (70 different, 2 unsettled) | 0% to 5% |

  - **"similar" has no independent test.** Only 3 pairs in the whole universe pass it, all judged on the 15 tuning pairs,
    all the same party. But those 15 chose the cut-off (0.8; anything between 0.648 and 0.909 sorts them alike), so they
    can't also test it. "number" passes 1 pair in the universe, judged the same.
  - **The two normalised misses aren't arrivals:** one shares only an alias with a related firm, one has the same name with
    other numbers and city.
  - **Arrivals:** 25 judged pairs are arrivals, all the same party: both similar ones, the number one, 14 of 503 exact and 8
    of 70 normalised. They were drawn by stratum, not at random from the arrivals.
  - **Recall can't be shown to be high.** All 29 judged pairs that are the same party pass a step, and weighted by stratum
    exact catches about 86% of them and normalised 13%. But that rests on 29 pairs, and the pairs without a step were
    sampled thinly: 0 of 25 drawn from 1,206 "alike, unconfirmed" pairs were the same, yet up to 14% of them (about 165)
    still could be. Two unsettled pairs have no step; if they were the same, 2 of 31 would be missed. And recall counts only
    inside the universe: a spelling that shares no rarer word, number or birth date is never a pair.
  - Reproduce: `uv run python -m sanctions_lag.judging measure`.
- **It agrees with the first count of section 2** on the same 36 acts: 18, 1 and 17, all 216 rows of 2026/1843 and 13 of 16 of 2026/1708
  (`research/arrival_check.py`). The first run gave 17 complete, because a code name of 2026/2550 was split at its
  brackets. That was fixed in the name reader.
- **Days of the 19 complete acts,** exact to the day because no unsaved day hides a version: 1 (2026/505, 509) to 175
  (2026/1361) for EU acts. The UN act 2026/819 took 250 days to cite the act, but both its people were in the list
  under the UN code before it.
- **Stalled, not complete after 180 days,** on 14 December: 2026/885, 1174, 1358 and 1362, and the UN act 2026/1051.
- **Already listed:** 6 rows, all known: 3 people of 2026/2281 (one through the consolidated regulation of 28
  September), rows 1912 and 1942 of 2026/2574, and the person that 2026/830 repeats from 2026/819. 19 other open rows share
  a name or one number with an earlier party: they stay awaited, with a note.
- **Counting by date alone agrees** wherever nothing arrived: no record has the programme and date of any act that didn't
  arrive. Where both count, the differences are reissued IDs, records with another date, and two second records of a
  party that had arrived. It can't tell 2026/2281 from 2292, which share programme and day.
- **Why each gap is there, as of 14 December.** A gap is an awaited row not in the list 30 days after
  its act. `data/gaps.csv` has 2,051 rows: 1,907 gaps and 144 rows not 30 days old yet. **223 are late:** they arrived after 43 to 175 days, most of them 2026/2292 (77), 1361 (54) and
  2184 (27). **The other 1,828 haven't arrived: 1,684 are unexplained and 144 are not
  30 days old yet.** None was deleted by a later act, all are on annexes that freeze funds, and no record of their programme that cites their act or its twin, or has only its date,
  is left over: each such record answered another row. So no other spelling is waiting in the list either. 1,566 of them
  are of 2026/2281; the 144 young ones are of 2026/2558, 2574, 2616 and 2730 (reason "not 30 days old"),
  and 19 carry a note that they may repeat an earlier party. "Unexplained" means only that the list gives no reason; it says nothing of the cause.
  **2 of the 1,828 are in the list under another programme** (column `note`): row 19 of 2026/885 as EU.10347.27
  under UKR (one shared number, a name 0.957 alike), and row 14 of the UN act 2026/1393 as EU.13993.88 under SDNZ, the
  EU's own entry that 2026/1394 deleted the same day, citing 2026/1393. So the list still holds both parties, the
  second under an entry that was deleted on 22 June. Both stay awaited: their own regime hasn't listed them. The UN
  row of 2026/1393 and EU.13993.88 give other full birth dates with the same year; the recital of 2026/1394 says they
  are one person, but a screening model that weighs the birth date may not match them.
  `data/gaps.csv` has every row; `research/gap_check.py` (in `make arrivals`) recounts it with raw SQL: the same 223 and 1,828.
- **What arrived, arrived wrong in part:** 51 entity rows came in as people, 45 of them of 2026/1361. See section 9.

Reproduce: `make db`, or `make arrivals` for this section only.

## 9. What arrives wrong (checked against the acts, reviewed)

**Five rules look for records that arrived, or stand in the list, in a form that may be wrong** (definitions, "Quality
rules"). On the newest version, of 10 December, current to 14 December, they find 182 hits. Drawn hits
were checked record by record against the official act, and every one shows the same difference there. That makes it a
difference between the list and the act, confirmed in the official text; it says nothing of its cause.

| Rule | Hits | Acts | Checked against the act |
|---|---:|---:|---|
| act date | 106 | 6 | 20 of 20 drawn |
| listing date | 5 | 1 | all 5 |
| kind | 51 | 4 | 20 of 20 drawn |
| duplicate | 8 | 8 | all 8 |
| reference | 12 | 2 | all 12 |

- **Act dates.** All 77 records of 2026/2292 give the act as published and in force on 15 June; the Official Journal
  says 12 October for both (section 3). For 2026/1960 (6 records) and 1965 (20) and for the entry into force of 2026/1812
  (1 record) the list gives the day the act was signed, one to five days before the date in the Journal; for 2026/1812
  that is even before its publication. 2018/1230 and 1231 are dated a year early. No other act we track has a date that
  differs.
- **Listing dates.** Five rows of 2026/1843, four entities and one person, have the date of listing 23 July in the act,
  but the records say 9 June (four) or 23 June (one). No act on the same regulation came out on either day.
- **Kind.** 51 rows of entities arrived as people: 45 of 2026/1361, 4 of 2569 and 1 of 2568 on 7 December, and 1 of
  2026/1055 on 20 July. All 51 are companies now, under new record IDs: those of 7 December from 10 December, the one of
  July a week later. A bank that loaded the list in between screened these companies as people. No row of people
  arrived as an entity.
- **Duplicates.** 8 pairs of records of one party, never merged. In 5 the act has one entry and the list two records:
  the company of row 810 of 2026/1361, which split in two on 10 December, row 2105 of 2026/1779, row 998 of 2026/2184,
  and two older people, one of them on the UN annex for North Korea. In 3 the act itself names the party twice, as
  row 713 of 2026/509 does with an entry of 2025.
- **References.** 11 records cite "2005/611" with a link to 2025/611; on EUR-Lex 2005/611 is another act, not on
  sanctions. One record cites 2024/2055 and links to 2025/1578, two different sanctions acts.
- **Over time.** Across the 19 saved versions the hits grew in steps: act dates from 2 (2018/1230, 1231, since
  March) to 28 on 23 October (2026/1960, 1965) and 106 on 7 December (2026/2292, 1812); listing dates 5 from 31 July;
  kind 1 on 20 July, fixed a week later, and 50 more on 7 December, all fixed by 10 December. Every hit of the newest
  version has stood without a break since it first appeared, and no record that has an act date or reference hit now
  cited that act correctly in an earlier version. One listing date stopped showing on 26 November: its record (row 974
  of 2026/1843) was reissued without any designation date, not with the right one.
  Three hits of older versions are gone, none checked against the act by hand: one reference (a record citing
  2005/611 with a link to 2025/611, like the 11 that remain; the record left the list between 8 May and 5 June), and two duplicate pairs
  of 2026/1843 that stood in the version of 26 November only, when two companies got new records next to their old
  ones; the next day the old two left the list, merged into the new (section 8). The kind 1 of July, the 50 of December
  and these two are the only problems we saw the EU correct.
- **Birth dates (column `differs` of `data/details.csv`, not one of the five rules).** Two people of 2026/1708, rows 96 and 98 of
  Annex IV, arrived on 23 October as EU.15008.63 and EU.15010.40 with a year of birth whose third digit differs from
  the act's, so the year is a decade or more off. Checked against the official text: the regulation as saved from
  EUR-Lex and its parallel Decision (CFSP) 2026/1709 give the same dates as each other, and the records give another,
  still on 10 December. We know of no correction to 2026/1708. Of the 184 arrived people whose act and record both give
  a full birth date, these are the only two with no date in common. A screening model that weighs the birth date can
  drop a true match on them. It is a difference between the list and the act, not an established error.
- **What the rules can't see:** dates of parallel decisions and of acts before April that we hold no date for, links
  to an issue and page (a quarter of all citations), and the kind of records that answered no row. And 20 of 20 still
  allows a true rate down to 83% for the two rules that were sampled.

Reproduce: `make quality` (writes `data/quality.csv` and `data/quality-history.csv`) and `uv run python research/quality_check.py` (the check, writes
`data/quality-check.csv`).

## 10. What new listings give to match on (reviewed)

**For each act, how many awaited new listings give a full birth date, an alias, and a tax or registration number, in
the act and in the list record they arrived as** (definitions, "Identifying details per act";
`data/details.csv`). Over all 42 acts with awaited listings, as of 14 December:

| Detail | In the act | Arrived listings: in the list | Lost on the way | Gained | Another value |
|---|---:|---:|---:|---:|---:|
| full birth date (people) | 275 of 1,108 | 184 of 234 | 0 | 0 | 2 |
| alias | 338 of 2,404 | 220 of 576 | 13 | 3 | not compared |
| tax or registration number | 2,065 of 2,404 | 362 of 576 | 7 | 2 | not compared |

- **Most of the people without a birth date are one act:** the 740 people of 2026/2281, the October act, have a tax
  number but no birth date, and none has arrived. Without it, 275 of 368 people in the acts have a full birth date. 13
  more give only a year (or a month and year), which counts as none.
- **What arrives keeps most of what the act gives, not all of it.** Of the 576 arrived listings, a birth date reached
  the list for every one that had it, but for 2 of the 184 people it is another date than the act's (section 9);
  182 have the act's date. 7 tax or registration numbers didn't arrive: 3 people of 2026/2292 whose act gives a tax number and whose record
  has no identification at all, 2 of 2026/509 and 1 of 2026/1361 likewise, and 1 of 2026/1843 typed "other" without a
  label. 36 more numbers arrived typed "other identification number", with the label (INN, OGRN, TIN) only in a remark.
- **Aliases differ more,** 13 lost and 3 gained, mostly in how names are written. 6 of the 13 are a second Latin
  spelling next to a name in Hebrew or Persian script in the act (2026/1177, 1225) that the list leaves out; the 3
  gained are records with a second Latin name that the act doesn't print. These are differences between act and list,
  not checked one by one against the act.
- **The acts differ widely.** Some give a tax or registration number for nearly every listing (2026/2281: 1,566 of
  1,566; 2026/1843: 197 of 216), others for few (2026/2292: 7 of 77, but 73 of 77 birth dates). Section 5 counts the
  whole list; this counts only the new listings since April.

Reproduce: `make quality` (writes `data/details.csv`).

## Ideas that turned out wrong

- **"1,569 distinct arms-industry records."** The first script got this number by luck: it counted 4 North
  Korean companies as arms industry, which hid 4 merged pairs. The right figures are 1,569 listings and 1,565
  records. A total that matches isn't proof that the parts are right.
- **"14 arms-industry records are in the list."** That came from OpenSanctions, which also links companies through other
  names. Our search of the official files gives 7. OpenSanctions links the other seven companies to records under another name,
  none dated 12 October. Three of those have numbers to compare, and they differ. For four we can't tell. Run `uv run python research/october_arrival.py` for the old count.
- **"2026/1708 has 12 of 16, and the rest may be spelling."** One was: it matches by number. The other three have no record.
- **"Two records that share two long numbers are one party."** Not across kinds: a person's record often names a
  company it controls, with that company's numbers. The first duplicate rule gave 12 pairs and 4 were a person and a
  company when checked by hand. The rule now asks for one kind.
- **"The Sanctions Map confirms it."** It only repeats an old copy of the same list. See section 1.
- **"October is the exception."** It is only the largest case. See section 2.
- **"98 of 1,500 names arrived."** This compared two weekly versions and included unrelated changes.
  Selecting by listing date gives the numbers in section 1.
- **"Use lean-dutch-law to check each listing's legal basis."** See section 6: the records cite
  different acts.
- **"Swapped year and number explains the broken links."** Only partly. Most also have 1900 added.
- **"The Journal data's `recordId` is the act number."** It is a row number in the annex.
- **"1,158 records changed between 16 and 23 October, probably noise in the XML."** These were OpenSanctions records, and
  1,131 only got another of their own names as display name. For 686 of them the EU's file didn't change at all, so most
  of the noise was OpenSanctions', not the EU's. The added and removed counts of that old table (37 and 2) don't come back
  from the saved files either: they give 39 and 4 OpenSanctions records, and the official files 36 new IDs, one of them
  reissued, and 1 gone. That table counted OpenSanctions records, so it is gone; see section 4.

[ruben]: https://github.com/degrootruben/lean-dutch-law
