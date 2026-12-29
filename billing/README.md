# Billing: the build brief

Taking payment for VeroContext through Stripe. Written 29 December 2026 as a brief only. **Nothing is built.**
Nothing exists in Stripe yet: no product, no price, no webhook, no customer.

The plan below came from Stripe's own planner, run against the sandbox and accepted
(guide `iguide_61W0z6NZ44Wh4qR9741DWP0yQTraQ`), then changed where our accounts differ from what it assumes.
Those changes are marked "ours".

## What is decided

| Thing | Decision |
| --- | --- |
| Seller | Galena Hall Consulting Ltd (UK). Its own Stripe account, separate from Galena Hall Inc. |
| Stripe account | Sandbox `acct_1UrTNuDWP0yQTraQ`, "Galena Hall Consulting Ltd sandbox". Build and test here only. Live mode is Adrian's go. |
| Price | $197 a month per company, in USD, for the first tier. Confirmed 29 December. |
| First tier | See "What a plan holds, and upgrades" below. Structure agreed 29 December; the numbers and add-on prices are proposals. |
| Cancelling | Takes effect at the end of the paid period. No refunds, in whole or in part. The portal offers cancel at period end only, never cancel now. |
| Lisclare | Does not pay. Billed to nobody. |
| Set-up fee | $297, once. Waived for early customers and may never be charged. Build it as a switch that is off. |
| Agencies | One Stripe customer per agency, and one subscription per company under it, because each company now has its own add-ons. This replaces "one subscription with a quantity" wherever it appears below. |
| Trial | None. Charged at the start. |
| VAT | Not registered. Stripe Tax watches thresholds only; it collects nothing. |
| Consulting | Invoices made by hand in the Stripe dashboard. No code. |
| Card data | Never on our servers. Stripe's hosted pages only. |

Declined: Stripe's "Managed Payments" (Stripe as seller of record, 3.5% extra). Digital goods only, so consulting
would not qualify.

## What to build

### 1. Who pays (ours)

SPEC.md, "The company admin's account section", already says what is missing: one field on the company saying who
is billed. Add it, with three values: the company, its agency, or nobody. "Nobody" covers `demo`, `vc-test` and
any company Adrian runs free. Lisclare is nobody.

One billing record per payer, not per company: a company that pays for itself, or an agency. It holds the Stripe
customer id, subscription id, status, quantity, period end, whether it is set to cancel, the price id, whether it
is live or test, and when it was last read from Stripe. Written by the service role only, like `tenant` and
`member`. A company admin may read their own; an agency person may read their agency's.

A company billed through its agency sees only Users in its account section, as the spec says.

### 2. The catalogue, by script

`tools/billing.py catalogue`: makes the product, the monthly price and the one-off set-up price. Safe to run
twice. Find them again by lookup key (`vc_company_monthly`, `vc_setup`), never by searching names. The same
command will later make the live catalogue, so nothing is clicked together by hand.

Give the product a tax code for business software as a service. `txcd_10103001` is the likely one. Check it
against Stripe's list before using it.

### 3. Starting a subscription

Hosted Checkout in subscription mode, reached by redirect.

- A route on the worker, beside `/api/invite`, and checked the same way: the caller's own token, and the database
  decides whether they may act for this payer. A company admin for a company that pays for itself; an agency
  person for an agency. An id in the address never authorises anything.
- Line items: the monthly price with the quantity; the set-up price only when the switch is on.
- Put our billing record's id on the session and on the subscription as metadata. That is how a webhook finds
  its record. Never match by email.
- Collect the billing address, and a tax id where the customer has one. Threshold monitoring needs the location.
- The worker answers with a redirect to Stripe. Returning the address as JSON for the page to follow is not enough
  by Stripe's own rule, so use a form post or a link to our route.
- Ask for the flexible billing mode, which Stripe now recommends for new subscriptions. Confirm the parameter in
  the current docs.
- **A link we send (ours).** Checkout addresses expire. A link in an email goes to a route of ours carrying a
  token nobody could guess, which makes a fresh Checkout each time it is opened. It shows that one payer's
  checkout and nothing else.

### 4. Changes after the sale

Stripe's hosted customer portal: card update, invoice history, cancel at the end of the period. One portal
configuration, made by the catalogue script. A worker route opens a portal session for the signed-in payer and
redirects.

Quantity is ours, not the customer's. When an agency adds or removes a company it pays for, we change the
quantity and Stripe prorates. Leave quantity changes off in the portal.

The planner's portal recipe uses Stripe's newer "Accounts v2" customer. We use the ordinary customer object.
Confirm in the docs that the portal session takes `customer` as before.

### 5. Hearing from Stripe

A webhook route on the worker. Events: `checkout.session.completed`, `customer.subscription.created`,
`customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid`, `invoice.payment_failed`.

Stripe's rules, all of which apply:

- Verify the signature on the raw body before anything else.
- Record the event id in the same transaction that applies it. A second copy of the same event does nothing.
- Do not trust the event's contents. Fetch the subscription from Stripe by id and store what comes back.
- Find our record by the metadata, check the Stripe ids match the ones stored, refuse a mismatch.
- If our record is not saved yet, answer with an error so Stripe sends it again.
- Never order events by their timestamp. It has one-second resolution.
- Give each operation of ours a stable key and send it as Stripe's idempotency key. Save the operation before
  calling Stripe, and save every Stripe id as soon as it arrives.

A nightly `system.billing` job re-reads every open subscription from Stripe and corrects our copy, so a missed
webhook cannot leave a wrong state for more than a day.

### 6. What payment state changes in the product

At first, nothing is switched off by software. A failed payment or a cancellation is shown on the Billing page
and the operator is told through the alert that already exists. Stripe's own retries and reminder emails are
turned on in the dashboard, which is no code.

The draft terms mention suspension after 90 days unpaid. That rule is not agreed. Do not build an automatic
cut-off until Adrian decides it.

### 7. In the app

- A Billing page for whoever pays: plan, price, quantity, state, next payment date, a button to start, a button
  to open the portal. State is shown as Stripe reports it, including "payment being retried" and "ends on a date".
- Coming back from Checkout is not proof of payment. The page says "waiting for confirmation" until the webhook
  has landed.
- A Help entry in `HELP`, as for every new page.
- On the System page: each payer's state, and the count of companies paying, free and overdue.

### 8. Stripe as a service we depend on

An entry in `balances.SERVICES` with a check: the key answers, and the webhook endpoint is enabled. There is no
balance to read. Stripe's API calls cost nothing, so nothing goes to the spend log; Stripe's fees come out of
each payment and are read in Stripe.

### 9. Tests

Against the real routes with Stripe mocked: a request sent twice; a request repeated after it finished; the same
webhook twice; an older webhook after a newer one; a webhook that arrives before our save; a webhook with a bad
signature; a company admin trying to open another payer's checkout or portal. Add a billing group to the nightly
self-test that needs no network.

Then one pass by hand in the sandbox with Stripe's test cards: subscribe, fail a renewal, update the card,
cancel, agency quantity up and down.

## What a plan holds, and upgrades

Costs rise with questions tracked, searches run and forums read. They barely rise with the number of products.
So the plan counts the things that cost money.

**Words.** A *line* is a top-level group in the customer's own product menu or price list, agreed at set-up.
A *market* is one country with one language. A *deep line* is a line whose AI answers are followed in depth.

**The base plan, $197 a month, one market.** The core product, for the company and up to 12 lines and 150
product pages: documents read, facts drawn out and checked, outside sources found, contradictions inside and
outside, superseded documents, pain points and benefits, the context layer, forum tracking, and drafted replies
when that is built. Basic AI answer tracking is included as it runs today: up to 75 questions a week for the
whole company, on four assistants. It is a company-level check, not a trend for each line, and is sold as that.

Measured on Lisclare: about $60 a month directly in a steady month, with the upkeep of pages and facts still
unmeasured, and about $130 to $140 in the first month.

**Add-ons, each a monthly price with a quantity on the company's subscription.** Prices are proposals.

| Add-on | Lookup key | Proposed price | Our cost, roughly |
| --- | --- | --- | --- |
| Deep answer tracking, one line in one market | `vc_deep_line` | $79 | $25 |
| Deep answer tracking, three lines | `vc_deep_line_3` | $199 | $75 |
| One more market: the core product again in another country and language | `vc_market` | $149 | $60 to $65, unmeasured |

**Depth for a deep line** matches Gumshoe's project: about 480 answers in a monthly full run and about 80 in
each weekly check, so about 800 a month. The budget is answers per line, spread over whichever assistants are
on the list, so adding an assistant later does not raise the cost. The $25 is arithmetic from today's unit costs
(about 3 cents an answer). Not yet run at this depth; measure the first one before the price is published.

A deep line is bought for one market. The same line in a second market is a second deep line.

More than 12 lines or 150 pages is a second plan, not an add-on. Not priced yet.

**The picker.** On the Set-up page the customer sees every line and ticks the ones to track in depth, up to what
they pay for. Ticking one more than they pay for offers the add-on with its price before anything is charged.

**An upgrade, step by step:**

1. The payer (a company admin, or the agency where it pays) ticks a line or adds a market.
2. Our page shows what is added, the monthly price, what will be charged today for the rest of this period, and
   when the first results arrive. The amount comes from Stripe's own preview of the change, never from our sums.
3. On confirm we change the subscription and Stripe invoices the part-month at once, on the card on file.
4. If the card fails or the bank wants a confirmation, the change is not applied. The page says so and links to
   Stripe's hosted invoice page. Nothing is switched on until Stripe says paid.
5. When Stripe confirms, the entitlement is stored and the work is queued: a question set for a deep line, or
   Set-up for a new market. The page shows "being set up" until the first run lands.
6. A new market goes through Set-up like a new company: the customer accepts its searches and places before
   tracking starts. Billing starts at the upgrade, not at acceptance.

**Rules for a change:**

- An upgrade starts at once and Stripe charges the part-month difference.
- A reduction takes effect at the end of the paid period, and can be undone until then. No refunds, as
  everywhere else. Cancelling the base plan ends every add-on with it.
- Swapping which lines are deep takes effect at the next monthly full run, and the old line's history is
  kept but stops. Say so in the picker: a trend needs the same questions asked over time.
- We change the subscription from our own routes, with the same checks as Checkout. Quantity changes stay off in
  Stripe's portal.
- What the customer is entitled to is read from the subscription's items as Stripe reports them, stored on the
  billing record, and enforced where the jobs are queued. A company billed to nobody has its entitlements set by
  the operator.

## Keys

Two secrets: a restricted Stripe key and the webhook signing secret. Adrian puts both in the config folder
himself. `deploy.py` hands them to the worker at run time, as it does the Supabase secret. No agent reads them,
prints them or carries them. Sandbox keys only until Adrian says go.

The restricted key needs: write on Checkout sessions, customers, subscriptions and portal sessions; read on
products, prices and invoices. The catalogue script needs write on products, prices and portal configurations,
which can be a second key used only on the droplet.

Adrian makes the webhook endpoint in the Stripe dashboard, so its secret goes from Stripe to the config folder
without passing through a session.

## Not in this build

- Live mode, and anything a real customer would see.
- A usage price for call transcripts. That feature does not exist yet.
- Annual plans, coupons, more than one tier. The early waiver needs no coupon: the set-up line is left off.
- Tax collection. See below.
- Syncing to accounts software.

## Tax, as it stands

The company is not VAT registered, so no tax is charged and automatic tax stays off. Give the product its tax
code and confirm the head office address in Stripe, and Stripe tracks sales against each US state's and each
country's threshold and warns before one is crossed.

When the company registers for VAT, or crosses a US state's threshold: add the registration in Stripe, turn on
automatic tax on Checkout and on the subscriptions, and decide whether $197 includes tax or has it added. That is
a small change if the address and tax id have been collected from the first customer, which is why section 3
asks for them.

## For Adrian to decide

1. The three add-on prices in "What a plan holds".
2. The second plan, for more than 12 lines or 150 pages.
3. When to register for VAT. An accountant's question; see the note in the session of 29 December.
4. What happens to a company whose payment keeps failing.
5. Go for live mode, once the sandbox pass is clean.
