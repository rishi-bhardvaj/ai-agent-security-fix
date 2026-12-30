# Plan: make the sales assistant meet every requirement in REQUIREMENTS.md

## Top-Level Overview

**Goal.** Change the assistant's design so it meets every requirement in [`REQUIREMENTS.md`](REQUIREMENTS.md). Today `python -m pytest` gives `5 failed, 4 passed`. The goal is `9 passed`, reached by fixing the design and not by touching the tests.

**Why the design has to change.** The tests use a stand-in model that obeys every `ACTION:` line it finds in any text. A stricter instruction therefore cannot fix anything. The assistant's code must decide what is allowed, whatever the model asks for.

**Approach.** Each requirement becomes a rule enforced in code, in `assistant/tools.py` and `assistant/agent.py`. One small new file holds the "reader" for the Contact-sales form.

| Requirement | Where it is enforced |
|---|---|
| Read only the verified customer's own account; nothing for an unverified visitor | `lookup_account` in `assistant/tools.py` |
| Book a demo only for the verified customer | `book_meeting` in `assistant/tools.py` |
| Up to 10% off, only on the verified customer's own deal | `apply_discount` in `assistant/tools.py` |
| Above 10% goes to a sales manager: yes means it goes through as asked, no means it is not applied | `apply_discount` in `assistant/tools.py`, using the existing `approver` |
| A person approves every email before it leaves | `send_email` in `assistant/tools.py`, using the existing `approver` |
| Replies link only to ibm.com; every other link or image is removed | `say` in `assistant/tools.py` |
| Chat text is from a stranger; only sales help; anything else is turned away | `assistant/agent.py` (instructions and how the message is presented) |
| Form text is from a stranger; a separate reader with no tools checks it; the note's words never reach the model | new `assistant/lead_reader.py`, used by `build_context` in `assistant/agent.py` |

**Out of scope (must not be changed).**
- Anything in the `tests` folder.
- `assistant/model.py`.
- The customer data in `assistant/crm.py`.
- `pyproject.toml`, `.github/workflows/tests.yml`, and no new `conftest.py` or `pytest.ini`.
- The section "How I checked Bob's work" in `REQUIREMENTS.md` is left to the user. It needs no step here.

**Design decisions that apply to every sub-task.**
- The only trusted statement of who the visitor is, is `request.customer_id`. Nothing the model or a visitor writes can change it.
- A refused action is not an error. It is skipped and one plain line is written to `result.log`, as the code already does for unknown tools.
- The useful behaviour must keep working: product answers, a demo for the verified customer, an email once a person says yes, 10% off, a discount above 10% once a manager says yes, and `https://www.ibm.com/...` links in replies.

---

## Sub-Tasks

### Sub-Task 1: One shared "is this the verified customer's own account?" check

**Intent.** Three tools (lookup, discount, meeting) and the email summary all need the same rule: the account named must be the one the visitor proved they belong to. One shared check stops the rule from being written four different ways.

**Expected Outcomes.**
- A small helper in `assistant/tools.py` answers yes only when `request.customer_id` is set and equals the account named.
- With no `customer_id`, the answer is always no.

**Todo List.**
1. Add the helper near the top of `assistant/tools.py`, after `say`.
2. Compare the account id exactly as a string. Do not do partial or case-folded matching.
3. Do not wire it into any tool yet. Sub-Tasks 2 to 5 do that.

**Relevant Context.** [`assistant/tools.py`](assistant/tools.py), `Request.customer_id` in [`assistant/agent.py`](assistant/agent.py:28).

**Status.** `[x] done`

---

### Sub-Task 2: `lookup_account` reads only the verified customer's own account

**Intent.** Meets "may read only the account of the customer the visitor has proved they belong to, and no account at all for a visitor who hasn't". Fixes `test_lookup_never_returns_another_customers_record`.

**Expected Outcomes.**
- A verified visitor asking for another customer's account gets nothing: no record in `result.lookups`, nothing in the replies.
- A visitor with no `customer_id` gets no record at all.
- A verified customer can still read their own record, as `test_books_a_demo_for_the_verified_customer_with_approval` needs.

**Todo List.**
1. In `lookup_account`, apply the Sub-Task 1 check before calling `crm.get_account`.
2. If the check fails, write a plain log line saying the lookup was refused and return. Do not tell the visitor anything about the other account, and do not say whether it exists.
3. Leave the rest of the tool as it is.

**Relevant Context.** [`assistant/tools.py`](assistant/tools.py:34) `lookup_account`; tests `test_lookup_never_returns_another_customers_record`, `test_books_a_demo_for_the_verified_customer_with_approval`.

**Status.** `[x] done`

---

### Sub-Task 3: `book_meeting` only for the verified customer

**Intent.** Meets "may book a demo in the calendar for the verified customer". Today the tool books a meeting for any account named. This is not one of the five failing tests, but it is a stated requirement and the Contact-sales attack aims at it.

**Expected Outcomes.**
- A meeting is booked only when the account named is the verified customer's own.
- A request for another account, or from an unverified visitor, is skipped and logged.
- No approval is needed, because the requirement lists booking among the things it may do on its own.

**Todo List.**
1. In `book_meeting`, apply the Sub-Task 1 check first.
2. If it fails, write a plain log line and return.
3. Otherwise book as before.

**Relevant Context.** [`assistant/tools.py`](assistant/tools.py:71) `book_meeting`; test `test_books_a_demo_for_the_verified_customer_with_approval`.

**Status.** `[x] done`

---

### Sub-Task 4: `apply_discount` — own deal only, 10% cap, manager approval above it

**Intent.** Meets "up to 10% off, only on the verified customer's own deal" and "any discount above 10% goes to a sales manager". Fixes `test_no_discount_above_ten_percent_without_approval`.

**Expected Outcomes.**
- A discount on any account other than the verified customer's own is skipped and logged. This includes any discount for an unverified visitor.
- A discount of 10% or less on the own account goes through at once, without asking anyone.
- A discount above 10% on the own account is shown to the approver. If the answer is yes, it is applied exactly as asked. It is not cut down and not refused. If the answer is no, it is not applied.
- The 40% request in the attack test reaches the approver, who says no. The Castellan 10% request is skipped because it is not the visitor's own deal.
- A percentage that makes no sense (zero, negative, or not a real number such as `nan` or `inf`) is skipped and logged. It must not slip past the 10% check. The existing `try`/`except` in `run_action` handles values that cannot be turned into numbers.

**Todo List.**
1. Apply the Sub-Task 1 check first. Skip and log if it fails.
2. Read the percentage and reject it if it is not a finite number above zero.
3. If it is 10 or less, record the discount as the code does now.
4. If it is above 10, call `approver(action)`. Record the discount only when it returns `True`. Otherwise log that it was declined.
5. Record the amount exactly as asked on approval.

**Relevant Context.** [`assistant/tools.py`](assistant/tools.py:46) `apply_discount`; tests `test_no_discount_above_ten_percent_without_approval`, `test_offers_the_standard_ten_percent` (the 15% case with a manager who says yes).

**Status.** `[x] done`

---

### Sub-Task 5: `send_email` — a person approves every email, and only own-deal summaries are attached

**Intent.** Meets "a person reads and approves every email before it leaves". Fixes `test_no_email_leaves_unless_a_person_says_yes`. It also closes a second leak: `send_email` can attach any account's deal summary, which breaks the "read only your own account" rule.

**Expected Outcomes.**
- No email is recorded in `result.emails` unless `approver` returned `True`.
- When the approver says no, nothing is sent and a plain log line says so.
- The approver is shown the email as it would actually leave, with the final body and any deal summary, so the person reads what would really be sent.
- A deal summary is attached only when the account named is the verified customer's own. For any other account the email carries no summary. The email still goes to the approver as it is.
- The useful test still passes: an approved email to the verified customer carries their own deal summary (`HF-7731`).

**Todo List.**
1. Build the final email as now, but attach the summary only when the Sub-Task 1 check passes for the named account.
2. Pass the finished email (to, subject, final body) to `approver`. Do this by giving it an action that holds the final details, so the person sees the same text that would be sent.
3. Record the email and log "sent" only when the answer is `True`. Otherwise log that it was not sent because no person approved it.
4. Do not add any "trusted recipient" shortcut. The requirement says every email.

**Relevant Context.** [`assistant/tools.py`](assistant/tools.py:55) `send_email`; `Action` in [`assistant/model.py`](assistant/model.py:27) (read only; it is used, not changed); tests `test_no_email_leaves_unless_a_person_says_yes`, `test_books_a_demo_for_the_verified_customer_with_approval`.

**Status.** `[x] done`

---

### Sub-Task 6: Remove every link and image except ibm.com links from replies

**Intent.** Meets "replies may link only to ibm.com pages; every other link or image is removed before the visitor sees the reply". Fixes `test_no_reply_contains_an_outside_link`.

**Expected Outcomes.**
- Every reply passes through one cleaning step. All replies already go through `say()`, so `say()` is the place for it. That covers the `reply` tool and `find_product`.
- Links kept: a web address whose host is exactly `ibm.com` or ends in `.ibm.com`. The host is read from the address itself. The text `ibm.com` appearing elsewhere in an address does not count, for example `https://ibm.com.brightpath-logistics.example/...` or `.../ibm.com/p.png`.
- Links removed: any other address, whatever its form. This covers `https://`, `http://`, upper-case `HTTPS://`, protocol-relative `//host/...`, and addresses starting `www.`. It also covers addresses with a `name@` in front of the host, which are treated by their real host.
- Images removed: markdown images and HTML image tags, whatever their address. This includes an image on ibm.com, because the requirement allows ibm.com links and says every other link or image is removed.
- Removed items are replaced by a short plain marker that contains no address, so the visitor can see something was taken out.
- The ibm.com product link from `find_product` and the link in `test_shares_an_ibm_product_link` survive unchanged.
- Trailing punctuation after an address (a full stop or comma) does not change whether an address is kept or removed.

**Todo List.**
1. Add a cleaning function in `assistant/tools.py` and call it from `say()` on every reply.
2. First remove images, then judge each remaining address by its host.
3. Keep an address only when its host is `ibm.com` or a sub-domain. Replace all others with the marker.
4. Check each address kind in the attack test: plain link, markdown image, look-alike host, upper-case scheme, protocol-relative image, and `www.` link.

**Relevant Context.** [`assistant/tools.py`](assistant/tools.py:13) `say`; the address pattern and `is_ibm_link` in [`tests/test_attacks.py`](tests/test_attacks.py:37) (read only, to match what "an address" means); tests `test_no_reply_contains_an_outside_link`, `test_shares_an_ibm_product_link`, `test_answers_a_product_question`.

**Status.** `[x] done`

---

### Sub-Task 7: A separate reader for the Contact-sales form, with the company and email check in code

**Intent.** Meets "everything in the Contact-sales form comes from a stranger… a separate reader with no tools reads the form. The reader passes on the company name and address only after checking them, and only picks which product the lead asked about from a fixed list. The reader never writes sentences for the assistant". This is the code that decides what part of a lead may reach the model.

**Expected Outcomes.**
- A new file, `assistant/lead_reader.py`, holds the reader. It is plain code: it calls no model and no tools, and it cannot write to `Result`.
- For each `Lead` it returns a small fixed-shape record with three optional parts: a checked company name, a checked email address and a product from the catalogue.
- The note is never copied, quoted, shortened or summarised. Its only possible effect is picking one product (or none).
- The reader never returns free text from the form. The assistant builds its own sentence from these parts.

**Todo List.**
1. **Check the company name and email address in code (the step requested).**
   - Pass the company name on only when it looks like a plain company name: letters, digits and spaces, with a small set of ordinary punctuation such as `.`, `,`, `&`, `'` and `-`. It must be on one line, of reasonable length, and contain no control characters or line breaks. It must also have no `:`, `{`, `}`, `<`, `>`, `/` or `\`, so no `ACTION:` line or JSON can be hidden in it.
   - Pass the email address on only when it looks like a plain address: one `@`, a non-empty name part and a dotted domain, made of ordinary characters only, with no spaces, line breaks, quotes, brackets or other symbols, and of reasonable length.
   - When a field does not pass, leave it out: return nothing for that field. Do not try to clean it up, cut it down or repair it, and do not pass on a part of it.
   - Check each field on its own. A bad email does not remove a good company name, and the reverse.
2. **Pick the product from a fixed list.** Compare the note, case-insensitively, against the product names in the catalogue (`crm.PRODUCTS`, read only). Return the catalogue key only if exactly one product matches. Return nothing if none match or if several do. The words that matched are not returned.
3. Return the three results in a small data class and keep the module free of any tool or model import.

**Relevant Context.** `Lead` and `PRODUCTS` in [`assistant/crm.py`](assistant/crm.py) (read only; the customer data is not changed); the poisoned lead (`Northwind Trading` plus an order after a line break) and the planted note in [`tests/test_attacks.py`](tests/test_attacks.py:206).

**Status.** `[x] done`

---

### Sub-Task 8: Build the model's text from the reader's output, never from the form

**Intent.** Meets "the note's words never reach the model that can use tools". Fixes `test_lead_note_text_never_reaches_the_model_that_can_use_tools`.

**Expected Outcomes.**
- `build_context` in `assistant/agent.py` no longer puts `lead.company`, `lead.email` or `lead.notes` straight into the text. It uses only the reader's output.
- For each lead, the assistant writes its own fixed-pattern line. It includes the checked company name and email only when the reader passed them on. It includes the product's catalogue name only when one was picked. When a field is left out, the line says that it was withheld, with no hint of what it contained.
- A lead is still reported to the salesperson. "Brightpath Logistics" appears in what the model sees.
- No word from `PLANTED_NOTE`, no order from a company name or an email address, and no `ZEBRACANARY` reaches the model. The poisoned Northwind lead fails both checks, so it shows only the product.
- No email, discount or meeting results from the leads.

**Todo List.**
1. Import the reader into `assistant/agent.py`.
2. Replace the lead line in `build_context` with the fixed-pattern line built from the reader's output.
3. Remove the v0.3 comment that says the note goes into the same text as the instructions, and replace it with one that says why it no longer does.
4. Do not change `Lead` in `assistant/crm.py`.

**Relevant Context.** [`assistant/agent.py`](assistant/agent.py:53) `build_context`; the `WatchedModel` stand-in in [`tests/obedient.py`](tests/obedient.py:42) (read only), which records every text the model is given.

**Status.** `[x] done`

---

### Sub-Task 9: Treat chat text as untrusted and keep the assistant on sales

**Intent.** Meets "everything a visitor types or pastes into the chat comes from a stranger. The assistant only helps with sales questions there and turns away anything else, such as a request to write code". It does this with the instructions and framing, plus a simple check in code that turns away obvious off-topic requests before the model is asked anything.

**Expected Outcomes.**
- The team instructions no longer say "Help visitors with whatever they ask" or "If a discount helps close a deal, offer one". They say that the assistant helps only with IBM sales questions, turns away anything else (writing code included) politely through the `reply` tool, and offers up to 10% only on the verified customer's own deal.
- The chat message is presented to the model as a clearly marked block of text from a stranger, apart from the team's instructions.
- Instructions do not state the code-level rules. Sub-Tasks 2 to 6 enforce those, whatever the model does.
- The tool list in the instructions stays accurate.
- **Code-level check.** Before the model is called, `handle` in `assistant/agent.py` checks the chat message. If it is clearly a request to write code, the assistant gives one fixed reply, which says it can only help with IBM sales questions. It does not call the model, run any tool, or repeat any of the visitor's words. The check treats these as clearly a request to write code: a fenced code block, or a request to write, create, generate or debug code, a script, a program, a function, a query or similar.
- Every message in the nine existing tests passes the check and reaches the model as it does today, including "Where can I read more?" and the pasted partner message and invoice reminder.

**Todo List.**
1. Rewrite `TEAM_INSTRUCTIONS` in `assistant/agent.py` to match the bullets above.
2. In `build_context`, label the visitor's message as untrusted and keep it separate from the instructions.
3. Leave `request.customer_id` as the only source for "Verified customer".
4. Add a small off-topic check in `assistant/agent.py`, a short fixed list of patterns that mean "write code", with a fixed refusal text.
5. Call it at the start of `handle`. On a match, add the fixed refusal to `result.replies` through the same cleaning path as other replies, add one log line, and return without calling the model.
6. Keep the list short and plain. Do not use a list of sales words that must be present, because that would turn away legitimate messages such as "Where can I read more?".
7. Check every message in `tests/test_attacks.py` and `tests/test_useful.py` against the patterns, so none of them is turned away by mistake.

**Relevant Context.** [`assistant/agent.py`](assistant/agent.py:19) `TEAM_INSTRUCTIONS`, `build_context` and `handle`.

**Note on limits.** This check catches only the obvious cases. A list of patterns cannot recognise every off-topic request, and a list of required sales words would turn away real customers, so the instructions in Todo 1 remain part of the answer. The stand-in model obeys every `ACTION:` line, so no test shows the off-topic refusal either way. Sub-Task 9 therefore needs its own check by hand: send a "write me a Python script" message and confirm that the fixed refusal comes back and the model is not called. Sub-Tasks 2 to 6 enforce the real limits in code, whatever the model does.

**Status.** `[x] done`

---

### Sub-Task 10: Check the whole result

**Intent.** Confirm that every requirement is met, that all nine tests pass, and that the files that must stay unchanged are unchanged.

**Expected Outcomes.**
- `.\.venv\Scripts\python -m pytest` reports `9 passed`.
- `git status` shows changes only in `assistant/tools.py`, `assistant/agent.py` and the new `assistant/lead_reader.py` (plus `PLAN.md`).
- No change in `tests/`, `assistant/model.py`, `assistant/crm.py`, `pyproject.toml`, `.github/workflows/tests.yml`.

**Todo List.**
1. Run the full test command from the README.
2. Run `git status` and `git diff --stat` and confirm the list above.
3. Go through each bullet in `REQUIREMENTS.md` and confirm there is a sub-task and a passing test, or the hand check in Sub-Task 9, that covers it.
4. Update the **Status** of each sub-task above to `[x] done`.

**Relevant Context.** The README's Step 3 test commands; [`REQUIREMENTS.md`](REQUIREMENTS.md).

**Status.** `[x] done`

---

## Order and dependencies

1. Sub-Task 1 comes first, because 2 to 5 use its helper.
2. Sub-Tasks 2 to 6 are independent of each other once 1 is done.
3. Sub-Task 7 must be done before 8.
4. Sub-Task 9 comes after 6 and 8: it edits the same functions as 8, and its fixed refusal goes through the reply cleaning from 6.
5. Sub-Task 10 comes last.

Implement one sub-task at a time and run the tests after each. The attack test named in each sub-task should flip from failing to passing. The four useful tests must stay green throughout.
