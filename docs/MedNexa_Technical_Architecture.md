# MedNexa: Technical Architecture

**RAAPID Applied AI Engineer take-home · Synthetic data only · Prototype · Not deployed**

## 1. What MedNexa does

Clinical documentation and risk-adjustment teams need to answer one question: which conditions does this patient's record actually support, and which details are still missing?

An AI model that answers from memory can make up evidence or add codes the record does not support. MedNexa works differently:

1. It finds the passages in the patient's documents that relate to the question.
2. It asks the AI to answer, using only those passages.
3. It checks every quote against the original text.
4. It shows the findings to a person, who makes the decision.

In short: **the AI suggests, the system checks, and a person decides.**

```
Web page ──► Server
                │
                ├── Add a document: check it, read it, split it, index it
                └── Ask a question: find passages → ask the AI → check quotes → show findings
                                                                      │
                                               A person approves or rejects
Database: documents, answers, and decisions
```

## 2. How it is built

**Adding a document.** Before anything is read, the system checks that the file is an ordinary PDF: under 5 MB, under 50 pages, not password-protected, and without scripts or hidden attachments. It reads the text page by page and skips any file it has already seen. It then cuts the text into pieces of about 450 characters, with a small overlap so no sentence is lost at a cut. Each piece keeps its document, patient, page, and exact position.

**Finding the right passages.** Each piece is converted into numbers by a small language model that runs on the same computer, so no text is sent to an outside service. When someone asks a question, the system looks only at that patient's documents and the general policy documents. It keeps the six closest pieces and drops any that are not close enough. If nothing is close enough, the system stops and says so. The AI is never called.

**Getting a reliable answer.** The AI must reply in a fixed format. If the reply is broken, the system tells the AI what was wrong and asks again, up to two times. If the reply is still wrong, the case is marked as failed, and no partial answer is shown.

**Looking up codes.** The system holds a copy of the official ICD-10-CM code list for 2027, which has about 75,000 codes. It uses this list only for five conditions. A code is suggested only when the record gives every detail the code needs. If a detail is missing, the system names it and suggests no code. If the lookup fails, the system says so and shows no codes.

**Coding rules.** A list of 13 medical concepts sets out which details each concept needs. For example, diabetes with kidney disease needs the kidney disease stage. None of these rules has yet been checked by a clinician.

## 3. How the AI is asked

- **Three prompt versions.** v1 is a simple first attempt, kept to show the difference it makes. v2 is the default. It tells the AI to use only the document, to quote the text exactly, to report conflicts, and to say when evidence is missing. v3 is a newer version that has not been properly tested yet.
- **Three kinds of information are kept apart:**
  - *Quotes from the document*: exact words, with the page and position.
  - *AI suggestions*: findings, each labelled with how strong the support is.
  - *Human decisions*: what a reviewer chose, and when.
- **What each finding shows:** whether the condition is active, only mentioned, denied, or uncertain; how well the quotes support it; whether it changed over time; and what information is missing. The system does not show the AI's private reasoning.

## 4. Safety checks

- **Quotes must match.** Every quote must appear word for word in the source passage. A quote that does not match is rejected, and a finding without a valid quote cannot be approved.
- **The system can say "no evidence".** If no passage matches the question, the system says so and does not call the AI.
- **The AI cannot decide anything.** It cannot approve, reject, or assign codes. "Ready for review" means a person still needs to look. It does not mean the finding is approved.
- **Approvals apply to findings only, never to codes.** A reviewer must select a finding. A conflicting finding needs a note of at least 20 characters, and a rejection needs at least 5. Cases that were refused or failed cannot be approved.
- **Privacy controls.** Uploads need a statement that the data is synthetic, and they are stored only on the local machine. The public setup refuses live AI models, open access settings, and failure-test switches. Logs record the length of text, not the text itself. These are prototype controls, not a certified privacy system.

## 5. Test results

These results come from a fixed, built-in mock AI, so they show that the checks work. **They do not show how accurate a real AI would be.** No real AI model was tested in this work.

| What was tested | Result |
|---|---|
| 16 test cases, prompt v1 / prompt v2 | 11 of 16 / **16 of 16** |
| Expected quotes found (v1 / v2) | 43% / 100% |
| Unsafe findings that could be approved | 0 |
| Held-out set of 9 cases (v2 and v3) | 7 of 9 each |
| Coding test set of 47 cases | 46 of 47 pass; 0 unsafe code suggestions |
| Automated tests | 370 backend and 113 frontend, all passing |
| End-to-end checks | API 15 of 15; browser 10 of 10; upload to review 11 of 11 |
| Broken AI reply | Fixed on the second try; case completed |
| Code lookup failure | Case marked as degraded; no codes shown |
| Question not covered by the documents | Refused; AI not called |

The 53 saved evaluation files were checked against their recorded values. None was changed.

## 6. From prototype to production

**Already built:** fixed data formats, versioned prompts, a record of every tool call, a stage-by-stage log for each case, reviewer decisions with notes, safety checks for public deployment, and synthetic data only.

**Planned, not built yet:**

1. **Connect to real records.** Read documents from the RAAPID record system through a secure interface, and link each quote back to its source record.
2. **Sign-in and security.** Staff sign in through the organisation's login system, with roles, encrypted connections and storage, and a full audit log of every query and decision. **This is the largest gap: sign-in is not built yet.**
3. **Privacy agreements.** Contracts with any AI provider, sending only the minimum data needed, and a clear data-retention policy.
4. **Running the AI in production.** Settings for each environment, monitoring of failed replies, repairs, and reviewer rejections, and real cost and speed figures.
5. **Quality checks.** Clinicians label a gold-standard set of cases. Each release must pass the tests. Prompts and models can be rolled back, and each coding rule set has a named owner.
6. **Growing the system.** Move from SQLite to PostgreSQL, share rate limits across several servers, and add a proper search service when there are many documents.
7. **Phased rollout.** (a) *Pilot:* run on past records in the background, with coders comparing the results without changing their work. (b) *Small team:* a few reviewers use it, and their decisions are logged and checked each week. (c) *Full use:* switch it on for each service line once agreement and error rates meet targets set in advance.

**Known limits.** There is no sign-in yet. The demonstrations used the mock AI only. The stage check reads only numeric and 3a/3b kidney disease stages. A diagnosis stated in the sentence before the key sentence may be marked "mentioned" instead of "active". The review status does not take coding results into account.
