# Logins and limits

OpenTeam uses the logins of the coding agents on your computer. It never reads a saved sign-in: it asks each program with the program's own commands, and it signs in by running the program's own login.

## Which login a member uses

1. The login named for the member ("Account" in the member form).
2. Else the team's login: Settings > Accounts > "Use for the team".
3. Else the usual login of the program, the one you have in the Terminal. When it is signed out, "Sign in" on the page starts the program's own sign-in for it, on this computer only.

A session belongs to the folder of its login. When the login changes in a conversation that goes on, the member starts a new session and is told what was said so far, and the conversation says so.

## Limits

The gauge at the upper right shows the tightest limit of each program. Colour appears from 80 %.

| Program | Where the numbers come from | When |
|---|---|---|
| Claude Code | Its `get_usage` request, the one behind `/usage`; `rate_limit_event` during a turn | When the page asks, at most every 5 minutes, and after a turn |
| Codex | `account/rateLimits/read` of `codex app-server` | The same |
| Antigravity | `agy usage --json` | The same |

None of these calls a model. A login for which a program gives no numbers says so.

## More logins

"New account" makes a folder under `~/.openteam/logins` and runs the program's own login in it. The page shows the link and, if asked for, a field for the code. Folders such as `~/.claude-work` or `~/.codex-work` that hold a login are listed under "Logins found on this computer" and can be used as they are. A login folder of its own shares no settings or sessions with your usual one; OpenTeam sends its own settings with each turn.

- **Another organization** of the same Claude account is a second login: choose the other organization on Claude's sign-in page.
- **Antigravity** holds one Google account at a time, for the app and the terminal together. Change it with `agy logout` and `agy login` when nothing is running.
- **Remove** forgets a login. A folder is deleted only when OpenTeam made it. Claude Code may keep the sign-in of such a folder in the Mac keychain.

Logins can only be changed on the computer that OpenTeam runs on, not from a paired phone.

## Claude through AWS Bedrock

This is tested with stand-ins only, never against AWS. Claude Code's own guide: <https://code.claude.com/docs/en/amazon-bedrock>.

1. Ask your administrator for: the region, the inference profile ids or ARNs of the models you may use, and how to sign in (usually single sign-on).
2. For single sign-on, install the AWS command line (`brew install awscli`) and set up a profile with `aws configure sso`.
3. In OpenTeam: Settings > Accounts > New account > "Company account on AWS Bedrock". If Claude Code already works with Bedrock in your terminal, "From" and the name of the folder reads the `env` block of that folder's `settings.json` and fills the form. Else fill in region, profile, models and, as the sign-in command, `aws sso login --profile NAME`.
4. Press "Check". It runs one very small turn and costs a fraction of a cent.
5. Give a member this account in the member form, or use it for the whole team.

A key (a Bedrock API key, or access keys) can be typed instead of a profile. It is saved in a file that only you can read and is never shown again.

There is no web search on Bedrock. There are no 5-hour or weekly limits: OpenTeam shows the tokens and Claude Code's cost estimate for what it did itself. A "429" or "ThrottlingException" is temporary.

In `config.toml` the same login reads as follows. The plain form `work = "/folder"` keeps working.

```toml
[accounts.claude.company]
kind = "bedrock"
dir = "~/.claude-company"
region = "us-east-1"
profile = "work"
refresh = "aws sso login --profile work"
models = { sonnet = "us.anthropic.claude-sonnet-4-6", haiku = "us.anthropic.claude-haiku-4-5-20251001-v1:0" }
```

`export` (a command that prints credentials), `base_url` and `mantle = true` are the other settings.

### IAM permissions

The identity needs these actions, on your inference profiles, application inference profiles and foundation models (from Claude Code's guide):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow",
     "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:ListInferenceProfiles", "bedrock:GetInferenceProfile"],
     "Resource": ["arn:aws:bedrock:*:*:inference-profile/*", "arn:aws:bedrock:*:*:application-inference-profile/*", "arn:aws:bedrock:*:*:foundation-model/*"]},
    {"Effect": "Allow",
     "Action": ["aws-marketplace:ViewSubscriptions", "aws-marketplace:Subscribe"],
     "Resource": "*",
     "Condition": {"StringEquals": {"aws:CalledViaLast": "bedrock.amazonaws.com"}}}
  ]
}
```

The Mantle endpoint has its own actions under `bedrock-mantle:`. Your AWS account also needs access to the models and, once, the use case form in the Bedrock console.

## Google Vertex and the Anthropic Console

Vertex needs a project and a region (`global`, `eu`, `us` or a region) and `gcloud auth application-default login`; the identity needs `aiplatform.endpoints.predict` (role `roles/aiplatform.user`). The Console takes an API key, or signs in on its own page. Both are paid by use and shown like Bedrock.
