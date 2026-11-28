# Broken state schema — v0

## broken.items · stored
One item.

| column | type | set by | what it holds |
|---|---|---|---|
| id | integer | app | the item's number |
| `name` | string | user | the item's name |
| `when` | time | user | when |
| `at` | time (epoch minutes; moment) | app | a time |
| `size` | integer | someone | how big |
| `note` | text | user |  |

**Triggers**
- `items.T1` When an item is added, the app numbers it.

**Access**
- `items.S2` Every item.
- `other.A1` Wrong table.
- `items.A2` Has a bad basis — basis: src/items.py
- `items.A3` Has an open mark [unverified: what
- `items.C4` An old change.

**State constraints**
- `items.S1` An item's size is at most the limit in broken.extra.
- `items.S1` Again.

**Triggers**
- `items.T2` The app logs it.

## broken.extra · stored, ui

| column | type | set by | what it holds |
|---|---|---|---|
| `x` | text, key | app | x |

## State constraints across tables
- `across.S1` Only broken.items is read here.
- `across.S2` broken.items and broken.nothing agree.
- not an across item

## App code
- `slug` · sql: makes a slug
- `send(to)` · server: sends
- `x` · client: does x
- `old`: the old format's item

## Skills
- `count`: counts

## Out of scope
- nothing here
