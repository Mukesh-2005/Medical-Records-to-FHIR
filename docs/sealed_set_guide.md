# Your guide to the sealed set

You build this set, you run every command, and Claude never sees it. It is run **once** by our pipeline and **once** by the LLM. **It must be finished before 8 January 2027.**

**Keep it secret from Claude:** never open these files in Claude Code, never paste a page, a name or a key row into it. The commands below print only numbers, page numbers and format mistakes, so **their output is safe to paste**.

## 1. What the set needs

| What | At least |
|---|---|
| Pages | 30 |
| Document types (for example clinic note, lab report, discharge summary, vaccine record, referral letter, medicine list) | 4 |
| Different facts in the key | 150 |
| Scanned pages | 2 (5 or more is better) |
| Pages with a table that has drawn lines | 2 (one of them scanned, if you can) |
| Pages with notes written in sentences | 2 (4 or more is better) |
| Pages from **one other patient's** document | 1 |

- **Invented people only.** Never use a real person's record.
- **Layouts unlike our practice packets.** Do not copy pages from `..\fhir_data\data` or `..\fhir_data\eval`. Change fonts, headings, column order and date styles between documents.
- The other patient needs a different name, birth date and record number.
- 30 to 45 pages is a good size. It also keeps the LLM cost low.

## 2. The easiest way to make the PDF

First make the empty forms. Open **Command Prompt** and type:

```
cd /d <folder of this repository>
scripts\sealed.cmd new
```

This makes `..\fhir_data\sealed\sealed_test\final_set\packet_01` with a `parts` folder and two empty forms, `facts.csv` and `pages.csv`.

**Way A, the quickest: another chat assistant plus Word.** Use an assistant that is not Claude, because the LLM we test is Claude and could find its own style easier to read. Ask for one document at a time, for example:

> Invent a 3-page discharge summary for an invented patient (name, birth date, record number: ...). Use a layout of your own, with one table and one paragraph in sentences. Then list every fact it prints as CSV rows: kind,name,value,unit,date,page,other_names,negated,family. Kinds: condition, medication, allergy, procedure, immunization, lab, vital. Copy every name exactly as printed. Write yes under negated for anything the document says the patient does NOT have, and yes under family for illnesses of relatives. Leave out things only planned.

Paste the document into Word, change the look, and save it as PDF into the `parts` folder. Keep its rows for the key. Use the same patient in every document except one.

**Way B: a friend makes it.** They follow this guide and give you the files.

**Way C: type it yourself** from Word templates (letters, forms, tables) filled with invented details.

**Name the parts in the order you want them:** `01_note.pdf`, `02_labs.pdf`, `03_letter_scan.pdf` and so on.

**Scanned pages, two ways:**
- **Best:** print the page, scan it with a phone, and save that PDF as a part.
- **No printer:** end the part's name with `_scan`, such as `05_labs_scan.pdf`. The next command turns it into slightly crooked grey pictures.

Then join the parts into one `packet.pdf`:

```
scripts\sealed.cmd join
```

It prints which pages each part became. **You need these page numbers for the key.** If you change a part, run it again.

## 3. The answer key

Open the two forms in Notepad, or in Excel. **In Excel, first select all cells and set the format to Text**, or it will change numbers and dates. Save as **CSV UTF-8 (Comma delimited)**. A name with a comma in it needs double quotes around it in Notepad.

**`pages.csv`: one row for every page**

| Column | Write |
|---|---|
| page | the page number in `packet.pdf` |
| document_type | your own word, the same word for the same type |
| patient | `own` or `other` |
| scanned, ruled_table, sentences | `yes` or `no` |

**`facts.csv`: one row for every different fact of your own patient, one for everything the pages say they do not have, and one for every family illness**

| Column | Write |
|---|---|
| kind | condition, medication, allergy, procedure, immunization, lab or vital |
| name | **exactly as printed** |
| value | lab and vital only: the number alone, or a word such as `Negative` |
| unit, date | as printed; may be empty (not scored) |
| page | one page where it is printed |
| other_names | other printed names of the same fact, with `;` between them |
| negated | `yes` if the page says the patient does **not** have it; else leave it empty |
| family | `yes` if the page says a **relative** has it; else leave it empty |

Example rows (invented):

```
kind,name,value,unit,date,page,other_names,negated,family
lab,Potassium,4.1,mmol/L,2026-03-15,3,,,
vital,Systolic Blood Pressure,128,mmHg,,1,,,
vital,Diastolic Blood Pressure,82,mmHg,,1,,,
medication,Metformin 500 mg tablet,,,,2,,,
condition,Type 2 diabetes,,,,1,T2DM,,
condition,Fever,,,,1,,yes,
condition,Breast cancer,,,,1,,,yes
```

**Rules that matter for the score:**
- **A fact counts once**, however often it is printed, so one row is enough. The same test with a different number is a new fact.
- **Things the patient does not have** ("no fever", "denies chest pain"): one row each, with `yes` under `negated`. Write the name without the "no". For "No known drug allergies", use kind `allergy` and copy the whole phrase. These rows are not part of the 150 facts. **Do not skip them:** a method that rightly says "no fever" is counted as wrong if the row is missing.
- **Family illnesses** ("Mother: breast cancer"): one row each, with `yes` under `family`. Write only the illness. These rows are not part of the 150 facts either, and must not be skipped for the same reason.
- **"No family history of glaucoma"**: write `Glaucoma`, with `yes` under both.
- **Keep such statements few.** 5 to 15 "no" statements and 2 to 5 family illnesses in the whole set are enough, and save you work.
- **Leave out:** things only planned, and everything about the other patient.
- **Put in everything else.** A true fact missing from the key counts as a mistake for whoever finds it.
- **A blood pressure is two rows**, named as in the example.
- **Vital signs** are blood pressure, heart rate, breathing rate, temperature, oxygen saturation, height, weight and BMI. Other results are `lab`.
- **Avoid printing graded results** such as `1+`, `4/5` or `1:40`. The scorer compares plain numbers.

Then check the format, as often as you like:

```
scripts\sealed.cmd check
```

It shows the file, row and column of each mistake, never what is written there. Go on when it says **FORMAT OK**.

**The check cannot tell whether a fact is true.** Read every page once with the key beside it. This is the most important step, above all if an assistant wrote the key.

## 4. All commands in order

Close the browser and other big programs first.

| Step | Command | What it does |
|---|---|---|
| 1 | `cd /d <folder of this repository>` | go to the project |
| 2 | `scripts\sealed.cmd check` | must say FORMAT OK |
| 3 | `scripts\sealed.cmd ours` | runs our pipeline and **locks** the PDF and the key |
| 4 | `scripts\sealed.cmd validate` | FHIR validator on our output (needs about 3 GB of free memory; not part of the comparison) |
| 5 | `scripts\sealed.cmd cost` | estimated LLM cost; free, needs no key |
| 6 | `scripts\sealed.cmd llm` | **the paid run** |
| 7 | `scripts\sealed.cmd score` | the result, with the rule beside it |

**After step 3, change nothing** in the PDF, the key or the project. The score says if the PDF or the key was changed.

**In step 6:**
1. It shows the estimated cost.
2. It asks for the API key. Paste it and press Enter; nothing shows on the screen. Spaces around it are removed, and it is never saved or printed.
3. It checks the key with a free call.
4. It asks you to type `yes`. **Nothing is paid before that.**
5. It prints the running cost after every page and stops by itself before $1.00.

**What the score shows in step 7:**
- **The deciding score**, with your rule and the result. It leaves out the other patient's pages, and a fact rightly marked as negated or as family history is not counted as wrong. A family illness listed as the patient's own is.
- **Facts read on the other patient's pages:** how many each method listed, and how many our pipeline accepted.
- **The old scoring**, marked "not deciding".

**The scorer is frozen.** Once you start building the set, nothing about the scoring changes any more. The result says whether the scorer is still the frozen one.

## 5. If something stops

| Message | What to do |
|---|---|
| Our run or the LLM run stopped halfway | Run the same command again. Saved LLM replies are not paid again. |
| "the API refused the request" | Nothing was billed for it. Wait a few minutes, then run step 6 again. |
| "it may have been billed" or "its reply was lost" | Look at the usage page of the API console. Then delete the one `.pending` file it names in `final_set_results\replies` and run step 6 again. That page may be paid twice. |
| "cost cap" | The run cannot finish within $1.00, so there is no result. Do not raise the cap without deciding it first. |
| "the PDF or the answer key changed" | Put back the files as they were in step 3. |

## 6. Afterwards

- The result is saved as `comparison.txt` in `..\fhir_data\sealed\sealed_test\final_set_results`. It holds only numbers, so you can paste it to Claude.
- Whatever the result is, neither side is changed and run again. After this the set is no longer sealed.
- For a set in another folder, add the folder to every command: `scripts\sealed.cmd check "D:\my folder\set"`.

## 7. Free commands on the first set, after its result (NOT BLIND)

They read the saved files only: nothing is run again and nothing is paid. They print numbers, never names or values.

| Command | What it shows |
|---|---|
| `scripts\sealed.cmd errors` | the kind of each validator error and its FHIR field. Unknown words are shown as `...` and a quoted value only as its shape (`a` for letters, `9` for digits) |
| `scripts\sealed.cmd accepted` | how many facts our rules accepted, and how many are right |
| `scripts\sealed.cmd agree` | the "agreement" exception: how many facts it would accept, and how many are right |
| `scripts\sealed.cmd ab` | version A against version B of the combined reader, from the saved replies |

**One command shows names:** `scripts\sealed.cmd wrong` lists the accepted facts that are not right, with their pages. Run it in your own window; it refuses to write to a file or to run inside Claude.

## 8. The second, small set

```
scripts\sealed.cmd check "..\fhir_data\sealed\sealed_test\set_2" small
```

- It must say **FORMAT OK**. Only format mistakes, fewer than 12 pages or fewer than 60 different facts block it.
- A line that starts with **NOTE** is not a mistake. **Do not change the set for it.**
- Its one test runs after the combined version is frozen; every later step refuses until then.

**The steps, in this order.** Close other programs first. Nothing here prints a name, except `wrong`.

```
scripts\sealed.cmd freeze
scripts\sealed.cmd check    "..\fhir_data\sealed\sealed_test\set_2" small
scripts\sealed.cmd ours     "..\fhir_data\sealed\sealed_test\set_2" small
scripts\sealed.cmd combined "..\fhir_data\sealed\sealed_test\set_2" small
scripts\sealed.cmd validate "..\fhir_data\sealed\sealed_test\set_2" small
scripts\sealed.cmd score    "..\fhir_data\sealed\sealed_test\set_2" small
scripts\sealed.cmd wrong    "..\fhir_data\sealed\sealed_test\set_2" small
```

| Step | What it does |
|---|---|
| `freeze` | writes the fingerprints of the pipeline and the scorer and commits them. After it, nothing under `src`, `tools` or `scripts` may change |
| `ours` | the rules alone; locks the PDF and the answer key |
| `combined` | **PAID**, about $0.11 for 12 pages, never over $0.50. Asks for the key (nothing is shown) and for `yes` |
| `validate` | the FHIR validator on both results |
| `score` | the marks S1 to S11. After it the set is never run again |
| `wrong` | the accepted facts the scorer did not match, on your own screen only. **Tell Claude only how many are really wrong** |

- **"FAILED PAGE: the LLM's reply could not be read"** is a result: go on with `validate`.
- **"not asked", "no reply" or "cost cap"** means the run is not finished: start `combined` again. Saved replies are not paid twice.
