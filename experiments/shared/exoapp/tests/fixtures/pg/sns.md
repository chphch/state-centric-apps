# SNS test state schema — pg-1

**Time zone** UTC

## sns.users · stored
One user: the name that others see.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the user |
| `name` | text | user | the name shown on the user's posts |
| `password_hash` | text | app | the hash of the password |

**Access**
- `users.A1` All users; password_hash is hidden.
- `users.A2` The user changes the user's own name.

## sns.user_contacts · stored
One user's contact details, which only that user sees.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | text, key | app | the user; links to sns.users |
| `email` | text | user | the user's email address |

**Access**
- `user_contacts.A1` The user's own row.
- `user_contacts.A2` The user changes the email.

## sns.follows · stored
One follow: who follows whom.

| column | type | set by | what it holds |
|---|---|---|---|
| `follower_id` | text, key | app | the user who follows; links to sns.users |
| `followee_id` | text, key | user | the user followed; links to sns.users |

**Access**
- `follows.A1` The user's own follows.
- `follows.A2` The user follows users and stops following them.

**Triggers**
- `follows.T1` When a follow is added, the app sets follower_id to the user.

## sns.posts · stored
One post: its author, who may see it, its text and how many likes it has.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the post |
| `author_id` | text | app | the user who added it; links to sns.users |
| `visibility` | text | user | who sees it: `public`, `followers` or `private` |
| `body` | text | user | the text |
| `like_count` | integer | app | how many likes it has; 0 for a new post |

**Access**
- `posts.A1` Public posts, followers-only posts of the users whom the user follows in sns.follows, and the user's own posts.
- `posts.A2` The user adds posts.
- `posts.A3` The user changes the visibility and body of the user's own posts and deletes them.

**Triggers**
- `posts.T1` When a post is added, the app gives it the next number, sets author_id to the user and like_count to 0.

## sns.likes · stored
One like of a post by a user.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | text, key | app | the user who liked it; links to sns.users |
| `post_id` | integer, key | user | the post; links to sns.posts |

**Access**
- `likes.A1` The user's own likes.
- `likes.A2` The user likes posts the user sees and takes the user's likes back.

**Triggers**
- `likes.T1` When a like is added, the app sets user_id to the user and adds one to the post's like_count.
- `likes.T2` When a like is deleted, the app takes one from the post's like_count.

## App code

## Out of scope
- messages: the test app has no direct messages
