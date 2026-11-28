# Club test state schema — pg-1

**Time zone** UTC

## club.teams · stored
One team: its name, whether every user sees it, and the code that lets a user join it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the team |
| `name` | text | user | the name |
| `public` | bool | user | 1 when every user sees the team and its members |
| `invite_code` | text | app | the code that lets a user join the team |

**Access**
- `teams.A1` Public teams and the teams the user is a member of in club.members; invite_code is hidden.
- `teams.A2` The user changes the name of the teams the user is a member of.

## club.members · stored
One member of a team.

| column | type | set by | what it holds |
|---|---|---|---|
| `team_id` | text, key | app | the team; links to club.teams |
| `user_id` | text, key | app | the member |

**Access**
- `members.A1` The members of the teams the user sees in club.teams: public teams and the teams the user is a member of.

## App code

## Out of scope
- joining: the test app has no invitations
