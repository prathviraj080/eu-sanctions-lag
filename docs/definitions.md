# Definitions

Fixed on 14 December 2026, after an independent review. The tables that follow from it are in
[tables.md](tables.md). Every number below was counted on the saved files. The newest list is that of 10 December, and
11 December is the last day checked, so ages run to 11 December.

## The words

| Word | Meaning |
|---|---|
| **Act** | An EU regulation that changes a sanctions annex, published since 1 April 2026 |
| **Published** | The day the act appeared in the Official Journal |
| **New listing** | One annex row that an act **adds** to an annex that feeds the list |
| **Already listed** | A new listing of a party that is already on the same base regulation. It isn't counted in the act's status |
| **Awaited** | New listings minus those already listed |
| **Arrived** | The day the Commission generated the first list version that holds the new listing |
| **Lag** | Arrived minus published, in calendar days. The same day is 0. The lag of an act is that of its last awaited row |
| **As of** | The last day on which we checked which list version was current |
| **Cannot tell** | We couldn't read the act with certainty. It is never counted as zero or as a gap |

## Published

- **Use the Official Journal date,** not the signature. They are the same for 59 of 91 acts, and 1 to 4 days apart for 32.
- **Entry into force is saved but isn't the clock.** It is the same day for 49 acts and the next day for 42.
- **Never use the dates in the list.** It gives 15 June for act 2026/2292, which was published on 12 October.

## New listing

- **The sentence above a row decides.** Only rows that are "added" or "inserted" are new. Replaced rows aren't, even if
  there are many: 2026/2160 replaces 175.
- **A full new edition of an annex,** such as 2026/1878, is compared with the previous edition. An extra entry is a new
  listing. If we can't compare them, the act is "cannot tell".
- **The annex decides whether it counts.** Trade restrictions, goods and vessels are "not in scope", never a gap. One
  regulation can have both kinds: in 765/2006, Annex I feeds the list and Annex V doesn't.
- **We count rows, as the EU does in its recitals,** and not different people. Act 2026/2574 names one company twice.
- **A row that the same act deletes under the same name is moved, not new.** 2026/2191 deletes five entries from Annex Ia of
  1183/2005 and adds them to Annex I. Such a row is still added, as in the recitals, but it is no new listing and is never
  awaited. `annex_row.moved_from` names the deleted row.

**Already listed** comes after the search for an arrival: a row with its own new record has arrived, as row 713 of
2026/509 did. Otherwise we give the reason, and neither kind counts in this act's status:

- **"in the list before the act"**
- **"repeats row X",** which waits under the earlier act. Row 1942 of 2026/2574 repeats row 1564 of 2026/2281, and that row
  isn't in the list either. So "already listed" doesn't mean that banks have it.

It needs proof that it is the same party, on the **same base regulation**. We look in the list and in earlier rows of
our own acts. We fetch a consolidated text of the regulation only if an open row shares its name with an older record and nothing
else settles it. So far only 2026/2281 needs one:

| Evidence | Result |
|---|---|
| Two shared long numbers (10 to 15 digits), or one and the same name | Already listed |
| Same name and same full birth date | Already listed |
| Only the name, or only one number | "Possibly listed before". It stays awaited, with that note |

- One number alone isn't enough: four different people in act 2026/1541 share one.
- Known cases: three people in 2026/2281, row 1942 of 2026/2574 (also row 1564 of 2026/2281) and row 1912 (also row 1903).
  The list gives no number for row 2784 of 2026/2281. The proof is in the regulation of 28 September.
- **Another base regulation is a new listing.** Row 19 of 2026/885 was already listed for Ukraine, but not under this
  regulation. It stays awaited, with a note that a bank already blocks the company. The page must say so next to the act.
  The note is in `data/gaps.csv` (`note`) and counted per act in `data/arrivals.csv` (`listed_elsewhere`), for every
  awaited row that hasn't arrived and whose party a record of another programme in the newest version holds:
  - **by a name at least 0.8 alike and a shared full birth date or long number,** the step "similar", which equal names
    pass too. Two numbers alone aren't enough here: a person's record often holds the numbers of its company. Row 19
    of 2026/885 and EU.10347.27 (UKR): one shared number, names 0.957 alike.
  - **or by a move made by two acts:** on the act's day, another act deletes an entry of another programme whose name
    is at least 0.8 alike, and a record of that programme still has the entry's name. On 22 June 2026/1393 added one
    person to the UN annex of 747/2014 (SDN), and 2026/1394 deleted entry 14 of 2023/2147 (SDNZ), citing 2026/1393.
    The names are 0.807 alike (other transliterations) and the record EU.13993.88 is still under SDNZ on 10 December.
    The same happened between 2026/2257 (RUSDA) and 2026/2263 (UKR) on 8 October, without a citation; that row arrived.
  - A move within one act is "moved" (above) and never awaited; a move by two acts stays a new listing of the adding act,
    because its own regime hasn't listed the party. The note changes no status or headline figure.

**A row that is deleted later:** if a correction deletes it, it was never a listing and isn't counted. If a later act
deletes it before it arrived, it stays awaited, marked "deleted before it arrived". Its clock stops that day, and its act
can never be "complete". Dropping such a row would hide someone who was sanctioned but never listed. No case so far.

## Arrived

A listing arrives in the first list version, generated on or after the day of publication, with a record that

1. belongs to the programme of the act's annex
2. passes one of the matching steps below, on its names and numbers as published, corrected or later replaced
3. cites the act or its parallel decision or, failing that, has the act's date as `designationDate` and cites no other act
   we track

- **Go through the versions in order.** One record answers one row: a record that cites the act before its twin and its date,
  then more shared numbers, then the earlier step, then the more alike name.
- **Later reissues, splits and removals change nothing.** It has still arrived.
- **The record's kind is never a condition.** The 45 companies of 2026/1361 came in as people on 7 December and became
  companies under new IDs on 10 December. They arrived, but wrong, and the quality rule "kind" reports that.
- **The day is the file's own `generationDate`,** in Brussels time. The four days we couldn't save don't matter, because the
  version on the day before and the day after is the same. If that ever differs, give a range.
- **`designationDate` is evidence, not the clock.** 582 of 6,443 records have none.
- **It could miss a record that cites neither act and has another date.** The count by date and the gap reasons looked for these and found none:
  no record that is new since an open row's act and answers no row passes a matching step with it.

### Matching steps

One matcher, `arrival.step`, used for arrivals and for every later search. The first step that holds counts:

| Step | A row and a record match when |
|---|---|
| **exact** | a name is the same, character for character, apart from runs of spaces |
| **normalised** | a name has the same words, without accents, case, punctuation or word order |
| **similar** | two names are at least 0.8 alike, and they share a full birth date or a long number (10 to 15 digits) |
| **number** | they share two long numbers, whatever the names |

- **How alike:** each word of the shorter name counts as much as it looks like its closest word in the other (difflib's
  ratio), twice the sum divided by the words of both. A missing word pulls it down: two of three words give 0.8.
- **A citation of the act is not proof of a name.** It is condition 3 of "Arrived", but the judges found that a similar
  name with a citation is usually another party of the same act, and one shared number often a director or parent.
- **The cut-off is 0.8,** chosen on 15 other pairs than the 100: the judges called every pair
  from 0.909 up the same party and every pair up to 0.648 different, so any cut-off between gives the same result.
- **Of the 576 arrivals,** 503 are exact, 70 normalised, 2 similar and 1 by number (row 3 of 2026/1708). The two similar
  ones are row p1 of 2026/819, a transliteration, and row 844 of 2026/1843.

### Record IDs that change

The EU replaces record IDs, so we give each listing our own ID: the first EU ID it had. This serves the history and the
lookup, and **never decides an arrival**.

- **When a record disappears,** look for a record of the same programme that shares a full name, in the same version or
  a later one. A long number that matches confirms it. Without one, both must have the same designation date or cited act,
  there must be a single candidate, and no birth date or number may differ. Otherwise the record keeps its own ID,
  marked "unclear".
- **The kind may differ.** 52 of the 75 reissued IDs change from person to company.
- **43 of the 75 rest on the name** plus that date or act, and 32 on a long number. Counted by `make db`, which also finds
  1 split, 7 merged (5 of them the copies of 2026/1779 of 7 December) and 3 "unclear".
- **A listing has at most one record per version.** If one record becomes two, the best match continues it and the other is a
  new listing, marked "split from". If two become one, the second is marked "merged into".
- **It can come back.** Seven records returned under a new ID, after up to 28 days. That is the same listing with a gap.
- **Two records at the same time stay two listings,** even with the same name. 83 pairs in one programme share a name, and for 44
  there is nothing to compare. The quality rule "duplicate" reports them and never merges them.

## Lag and status of an act

**The lag of an act is the days until its last awaited row arrived.** On 30 December 2026, all 20 acts that arrived in
full, 19 EU acts and one UN act, did so in one version,
so percentages along the way would add nothing.

- **Unfinished acts count as "at least N days",** from published to "as of". They are never left out of a summary.
- **No average, and no median of finished acts only.** Both hide the acts that haven't arrived.

| Status | Rule, first match wins |
|---|---|
| **Cannot tell** | see below |
| **Nothing new** | no awaited rows |
| **Complete** | every awaited row arrived |
| **Part arrived** | at least one did |
| **Not arrived** | none did |

An open act gets the extra mark **stalled** from day 180. It means "not complete after 180 days" and says nothing
about the cause. The status still says whether some or none arrived.

**There is no "too new".** No list version came out between 5 August and 22 September, so if the Commission stopped
updating, every gap would disappear behind such a word. The age says it instead.

**The headline covers EU acts at least 30 days old with awaited rows:** how many are complete, in part and not at all,
and how many were complete within 30 days. One group for every figure, with UN listings apart. Next to it: how many acts
are younger, "nothing new" or "cannot tell". The 30 days are a choice, so the table per act is always published with it.

**Why 180 days:** the slowest complete EU act took 175. A shorter limit would call many acts stalled that arrived later.
EU acts with awaited rows, counted on 30 December 2026:

| Limit | Acts old enough | Not complete by then | Of those, complete later |
|---:|---:|---:|---:|
| 30 days | 37 | 29 | 11 |
| 60 days | 31 | 22 | 7 |
| 90 days | 26 | 17 | 4 |
| 120 days | 23 | 13 | 2 |
| **180 days** | **12** | **5** | **0** |

The price is that a stalled act is marked late, and that only 12 acts are old enough to test it. The slowest EU arrival
is just 5 days under the limit, so change it if an EU act completes after day 180. The one complete UN act, 2026/819,
took 250 days. UN listings are counted apart and the limit was set on EU acts, but the mark applies to both, so the
limit should be looked at again for UN acts. The page always shows the age. October gets no exception: it isn't
stalled before day 180.

## Gaps and their reasons

**A gap is an awaited row that wasn't in the list 30 days after its act was published:** it arrived later, or it hasn't
arrived yet. `data/gaps.csv` also holds the awaited rows that are younger, under the reason "not 30 days old", so that
it adds up to every awaited row that hasn't arrived. A row whose record was in the list before the act, as UN listings can be, is no gap. Each
gap gets one reason, the first that fits, and its evidence in `data/gaps.csv`:

| Reason | When |
|---|---|
| **removed again** | a later act on the same base deletes the row, by its number, before it arrived |
| **not an asset freeze** | its annex isn't one the regulation freezes funds for |
| **late** | it arrived, more than 30 days after the act was published |
| **other spelling** | it didn't arrive, and a record of its programme meets condition 3 of "Arrived" but belongs to no listing that answered a row |
| **not 30 days old** | none of these, and its act is younger than 30 days on "as of": it may still arrive in time, so it isn't a gap yet. At 30 days the act counts in the headline and its open rows are gaps |
| **unexplained** | none of these |

- **"Late" means arrived late, and nothing else.** A row that hasn't arrived is never "late", however young its act, so
  the 17 acts of section 2 of the findings can't hide behind it. Its age is in the column `at_least`.
- **"Not 30 days old"** keeps young rows in the file, with the evidence of "unexplained", but apart from the gaps that
  are 30 days old: 144 rows of 2026/2558, 2574, 2616 and 2730 on 14 December.
- **"Other spelling" needs a record the act can claim.** A similar name alone isn't enough: the judges found such
  records to be other parties.
- **"Unexplained" says what was searched:** how many listings meet condition 3 for the act, all of which answered other
  rows, and the earlier party a row may repeat ("possibly listed before").
- **Removed after arriving isn't a gap.** Two arrived listings left the list, both merged into another record that is
  still there (EU.14748.14 and EU.14820.93, last seen on 26 November).
- **30 days** is the headline's limit. The days of every late row are in the file, so another limit can
  be read from it.

## Quality rules

**A quality rule finds a record that arrived, or stands in the list, in a form that may be wrong.** It reports and
never fixes, merges or moves anything. **A hit is "possibly wrong"** until it has been checked against the official
act; even then it is a difference between the list and the act, never called an EU error on our word alone. The
rules look at the newest version, and at the arrivals up to it. `make quality` writes
`data/quality.csv`.

| Rule | A hit is | Hits on 14 December | Checked against the act |
|---|---|---:|---|
| **act date** | the list gives an act we track another publication or entry-into-force date than the Official Journal, or any act a publication date before the year in its number | 106 | 20 of 20 real |
| **listing date** | a record that answered an annex row has another designation date than the date of listing printed in that row | 5 | 5 of 5 real |
| **kind** | an annex row of entities arrived as a person, or a row of people as an entity | 51 | 20 of 20 real |
| **duplicate** | two records of one programme and one kind in the same version are the same party by the evidence of "Already listed" | 8 | 8 of 8 real |
| **reference** | a record cites one act, but the link or Official Journal reference next to it names another | 12 | 12 of 12 real |

- **"Real" means the official text shows the same difference,** checked record by record. Hits that were
  not drawn stay "possibly wrong", column `checked` = `no`. For "listing date", "duplicate" and "reference" every hit was
  checked, so their rate is exact for this version. For "act date" and "kind" 20 were drawn, and 20 of 20 still allows a
  true rate down to 83% (95% exact interval).
- **One hit per record and act,** or per pair of records for "duplicate". The evidence is fixed words with act
  numbers, EU IDs, dates and counts. Shared numbers are counted, never shown.
- **"duplicate" uses the evidence table of "Already listed":** two shared long numbers, one and an equal name, or an
  equal name and the same full birth date, between two records of the same kind. A person's record often names a
  company it controls with that company's numbers, so a person and a company are never a duplicate. An
  equal name means the same words without accents, case, punctuation or order. A name or one number alone is
  "possibly", as for "possibly listed", and is no hit. There is no near name: the step "similar" replaced it.
- **What the rules can't see:** dates of parallel decisions and of acts before April (we hold no Official Journal date
  for them), links to an issue and page, which name no act, and the kind of a record that answered no row.

### Each rule in every saved version

`data/quality-history.csv` runs the five rules on each of the 19 saved versions, with the arrivals up to that version.
Per version and rule it gives the **hits**, those **new** since the version before, those **gone** since, and those
**standing**: still visible in that version. A hit on a version's own records (act date, reference, duplicate) always
stands. A hit on an arrival (kind, listing date) stands while the record, or an ID that replaced it, still has that
kind or that date; a hit stays a hit after the EU fixes it, because the record did arrive that way. One hit is the same
across versions by rule, act, record and, for a duplicate, the other record.

## Identifying details per act

**Which new listings are easier or harder to match:** for each act, how many awaited new listings give a birth date,
an alias, and a tax or registration number, in the act ("published") and in the list record they arrived as
("arrived"). `data/details.csv`.

| Detail | In the act | In the list |
|---|---|---|
| **birth date** (people only) | a full date: day, month and year | the record's `birthdate` with a full date |
| **alias** | two names in Latin letters with other words, or a line of details that opens with a.k.a., alias, also known as, formerly or other names | two names in Latin letters with other words, leaving out names in another EU language than English |
| **tax or registration number** | a line that labels one (tax, taxpayer, fiscal, registration number or code, TIN, INN, VAT, OGRN, BIN, CR) and gives digits after it; never an IMO number | an identification typed registration number, fiscal code, tax ID or EU VAT, or of any type with a remark that labels one |

- **The listings** are the act's awaited ones, as in `data/arrivals.csv`, and of those the ones that arrived, with their
  record as it was on arrival. A birth date counts among the act's people, the others among all its listings.
- **"Lost"** is an arrived listing whose act gives the detail and whose record doesn't; **"gained"** the reverse. Either
  is a difference between act and list, not an error, until someone reads both. A listing that keeps one number and
  loses another isn't lost: 16 arrived listings keep a long number of the act and lack another (not all of them tax
  numbers), and aren't counted.
- **"Differs"** compares a birth date by its value: both act and record give a full birth date, but none in common.
  A screening model can drop a true match on a date a decade off. Aliases and numbers aren't compared by value.
- **"Another name" is words, not spelling:** "Ivan Inventov" and "INVENTOV, Ivan" are one name. A name in another script
  is the same name written otherwise, and the list's names in other EU languages translate a company's legal form.
- **What this can't see:** a year of birth without day and month counts as no birth date; numbers without a label in
  the act; aliases in the narrative of the reasons.

## Cannot tell

An act is "cannot tell", with one fixed reason, when:

- the text adds something, but we find no row
- the number of rows differs from the recitals
- the recitals give no number **and** no other check works. Other checks are row numbers without a gap, or an instruction
  that speaks of one entry
- the same row number appears twice under one heading
- we can't decide whether the annex feeds the list, for example because the annex is new
- it has entries, but no instruction in the act or promise in the recitals that says what happens to them
- a correction in English touches its new rows, and we can't apply it

**If the number of new rows is uncertain, the whole act is "cannot tell".** Its readable rows are kept. If only a row's
arrival is uncertain, mark that row "unclear". The act is then "cannot tell" only if its status would differ between
"arrived" and "not arrived" for that row. Otherwise one bad row could hide 1,568 missing ones.

## UN listings

These come from the UN, and the EU repeats them. They have their own table and are **never in the headline**.

- **The annex decides,** not the regulation: in 1183/2005, Annex I is from the UN and Annex Ia is the EU's own.
- **They can be in the list before the act.** Both people in 2026/819 were there on 31 March under the code `UNLI`, a day
  before the act, and got the code `TAQA` and the act only on 7 December.
- So for these the first version may be older than the act. We report "in the list before the act" or the days after it.

## Parallel decisions

Most acts have a twin, a CFSP decision with the same names, and the list may cite either one. The records of all 216 rows
of 2026/1843 cite Decision 2026/1845.

- **The twin** has the same signature date and changes the decision that the base regulation rests on. That decision is in
  `reference/base_regulation.csv`, because EUR-Lex gives no link for some regulations and an old decision for others.
- **If two fit,** the act may name its twin. Otherwise compare their annex rows, as for 2026/2281 and 2292, which have 2026/2279
  and 2291. One decision can be the twin of two acts: 2026/1845 belongs to both 2026/1843 and 1844.
- **If none is found,** that isn't an error. 11 of the 91 acts have none: the ten on Al-Qaida and the one on Iraq.
- A decision is never counted as an act of its own.

## Corrections (corrigenda)

**A correction never moves the publication day.** Of the 23 we found, 10 are in English. The others change only another
language, so we note them and don't apply them.

**The row number in our key is the one first printed, and it never changes.** We save the corrected number next to it.

- **Why:** a corrected number can belong to someone else. After the correction of 7 December, entries 1846 to 1946 of
  2026/2574 are 1845 to 1945. So "1850" means one company before it and another one after it.
- **A number needs its act.** 2026/509 and 2026/1055 both added entities 688 to 694 to the same annex. On 8 June the second group
  became 768 to 774.
- **Later acts use the corrected number.** When an act replaces or deletes "entry 770", look it up by the number that was
  valid on that day.
- **Check a renumbering:** both ranges are equally long, every old row exists, and no new number is used twice in that annex.
  Otherwise the act is "cannot tell".
- **Changed names or details:** keep both spellings and match on either, as for 2026/1362 and 2026/1714.
- **A row added by a correction** is a new listing of the correction itself, from the day that was published.
- **A row deleted by a correction** was never a listing and isn't counted.
- **Always show both numbers** where they differ, so that a reader finds the right row.
- **EUR-Lex still shows the first text.** We save its checksum, and stop if the text of a saved act changes.

## What this doesn't measure

- When a bank gets the names another way, such as from a supplier
- Changes and removals of existing listings, and how fast those reach the list
- Court rulings that cancel a listing
