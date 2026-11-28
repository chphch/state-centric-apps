# Ledger test state schema — pg-1

**Time zone** UTC

## ledger.currencies · stored
One currency, shared by every user.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | user | the currency's code |
| `name` | text | user | the name |

**Access**
- `currencies.A1` Every currency.
- `currencies.A2` The user deletes a currency that no subscription uses, the user's or another user's.

## ledger.accounts · stored
One account of a user.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the account |
| `user_id` | text | app | the user it belongs to |
| `name` | text | user | the name |

**Access**
- `accounts.A1` The user's own accounts.

## ledger.subscriptions · stored
One subscription, paid from an account in a currency.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the subscription |
| `account_id` | text | user | the account that pays it; links to ledger.accounts |
| `currency_id` | text | user | its currency; links to ledger.currencies |
| `name` | text | user | the name |

**Access**
- `subscriptions.A1` The subscriptions of the user's own accounts in ledger.accounts.
- `subscriptions.A2` The user adds subscriptions paid from the user's own accounts.

**Triggers**
- `subscriptions.T1` When a subscription is added, the app gives it a new id.

## App code

## Out of scope
- adding currencies and accounts: the test app's rows are given
