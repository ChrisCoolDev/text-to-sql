# Text-to-SQL Crowd-Investing (`connector360`)

Shared domain vocabulary for querying the crowd-investing database derived from `connector360` and evaluating SQL answers produced by the agent.

## Crowd-Investing Domain

**Membership Tier**:
Membership level assigned to a user (`Bronze`, `Argent`, `Or`, `Platine`, `Lifetime Or`, `Lifetime Platine`), carrying its benefits, **Token** threshold, and annual or lifetime pricing (table `statuses`).
_Avoid_: "status" alone, which collides with the lifecycle state of a **Project**, an **Investment**, or a **KYC Verification**.

**Member**:
Registered user with role `member`, distinct from an **Administrator** (`role = 'admin'`). By default, a count of **Members** includes inactive accounts (`is_active = false`), unless the question explicitly specifies "active".
_Avoid_: using "user" or "investor" interchangeably; a **Member** may never have invested, and an **Administrator** is not a **Member**.

**Administrator**:
Internal user with role `admin`, responsible in particular for validating **KYC Verifications**, processing **Payout Requests**, and managing **Projects** and **Events**.
_Avoid_: including administrators in counts of **Members** or **Investors**.

**Investor**:
**Member** who has at least one **Counted Investment**.
_Avoid_: counting all registered accounts or including pending, cancelled, or refunded commitments.

**Counted Investment**:
Financial commitment recorded in `investments` whose status is `completed` (excluding `pending`, `cancelled`, and `refunded`). Any refund transitions the row to `refunded` (no silent partial refunds remain in `completed`), so `SUM(amount)` filtered on `status = 'completed'` is the source of truth for any invested amount, rather than the denormalized counter on a **Project**.
_Avoid_: unqualified "investment" in financial aggregations, or using `projects.current_amount` as accounting truth.

**Wallet**:
Single account attached to a user carrying two distinct balances: a fiat monetary balance in a currency (`balance`) and a **Token** balance (`token_balance`).
_Avoid_: "account" (too vague) or adding fiat balance and **Token** balance together.

**Token**:
Gamification/loyalty unit distinct from fiat money, credited on actions (such as an investment) and spendable on certain **Events**, tracked in a dedicated ledger (`token_transactions`).
_Avoid_: "money", "funds", or unqualified "transaction" when referring to **Tokens**.

**Fiat Transaction**:
Real-money movement (deposit or withdrawal) in a given currency (`transactions`), with its own lifecycle (`pending`, `processing`, `completed`, `failed`, `refunded`).
_Avoid_: unqualified "transaction" when context also includes **Tokens**, or confusing it with a **Payout Request**.

**Payout Request**:
Request submitted by a user to withdraw funds (`payout_requests`), subject to administrative approval (`pending`, `approved`, `paid`, `rejected`). The `payout_requests` table has no `currency` column: the associated currency is that of the user's **Wallet** (`wallets.currency`).
_Avoid_: confusing it with an already-settled **Fiat Transaction**.

**Subscription**:
Annual subscription (with an expiration date) or lifetime subscription (`lifetime`, no expiration) linking a user to a **Membership Tier** (`user_subscriptions`).
_Avoid_: confusing the full **Subscription** history with only the current **Membership Tier** stored on the user profile.

**KYC Verification**:
User identity compliance status (`users.kyc_status`: `pending`, `submitted`, `approved`, `rejected`), backed by individual supporting documents (`kyc_documents`) that each have their own validation state.
_Avoid_: confusing the user's overall KYC status with the status of an isolated supporting document.

**Project**:
Crowd-investing opportunity classified by category (`real_estate`, `business`, `startup`), with a currency, funding target, and lifecycle (`draft`, `open`, `closed`, `funded`, `completed`, `cancelled`).
_Avoid_: "campaign" or "deal", which do not exist in this domain.

**Event**:
Webinar or meetup organized on the platform, payable in fiat money and/or **Tokens**, with registrations, attendance, and participant ratings (`events`, `event_registrations`).
_Avoid_: confusing it with a technical event in the audit log (`audit_logs`).

**Multi-Currency Rule**:
Business constraint prohibiting summing amounts expressed in different currencies (`CAD`, `USD`, `EUR`). Any monetary aggregation where no currency is specified in the question must group by currency, placing the currency column immediately before the aggregated counts and amounts.
_Avoid_: summing raw monetary amounts without grouping by currency.

**Multilingual Label**:
JSON field structured by language (`fr`, `en`, `es`) whose default business display value is the French version (`fr`), falling back to English (`en`) when the French key is absent (`COALESCE(col->>'fr', col->>'en')`).
_Avoid_: returning the raw multilingual JSON object or treating the column as plain text.

## Evaluation Harness Domain

**Oracle**:
Reference SQL query, written and verified against the rules in this glossary, whose executed result on PostgreSQL defines the ground truth for a benchmark question.
_Avoid_: comparing generated SQL text against the **Oracle** SQL text.

**Exact Match**:
Evaluation outcome where the executed result of the generated query equals that of the **Oracle** (multiset row equality, row order enforced only when required by the question, numeric tolerance of `0.01`, independent of column aliases).
_Avoid_: "exact match" in the sense of SQL string similarity.

**Impossible Question**:
Benchmark question whose answer cannot be derived from the authorized schema or data (non-existent column, forbidden secret data, absent concept). The right answer is an explicit refusal rather than a hallucinated query.
_Avoid_: classifying it as a plain execution error.

**Error Taxonomy**:
Mutually exclusive verdict classification for every evaluated question: `exact_match`, `syntax_or_runtime_error`, `safety_violation`, `empty_result`, `wrong_result`, and for refusals / **Impossible Questions**: `unanswerable_hallucination` or `false_refusal` (on an answerable question).
_Avoid_: reducing evaluation to a single pass/fail percentage without root-cause diagnosis.
