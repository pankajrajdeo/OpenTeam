# Logins and limits

OpenTeam uses the logins of the coding agents on your computer. It never reads a saved sign-in.

## Which login a member uses

1. The login chosen for the member ("Account" in the member form).
2. Otherwise the team's login (Settings > Accounts > "Use for the team").
3. Otherwise the program's usual login, the one you have in Terminal. If it is signed out, "Sign in" on the page starts the program's own sign-in, on this computer only.

If you change the login during a conversation, the member starts a new session and is told what was said so far.

## Limits

A small ring beside "Settings" shows how full the tightest limit is, with more weight from 80%. Each program's own numbers are shown, at most every 5 minutes and after a turn. Asking for them calls no model. Some logins give no numbers.

## More logins

**New account** makes a folder under `~/.openteam/logins` and runs the program's own sign-in in it. Folders such as `~/.claude-work` or `~/.codex-work` that already hold a login appear under "Logins found on this computer". A separate folder shares no settings or sessions with your usual one.

- **Another organization** of the same Claude account is a second login: choose it on Claude's sign-in page.
- **Antigravity** holds one Google account at a time. Change it with `agy logout` and `agy login` when nothing is running.
- **Remove** forgets a login. A folder is deleted only if OpenTeam made it. Claude Code may keep that sign-in in the Mac keychain.

Logins can be changed only on the computer, not from a phone.

## Claude through AWS Bedrock

Tested only with stand-ins, never against AWS. See [Claude Code's guide](https://code.claude.com/docs/en/amazon-bedrock).

1. Ask your administrator for the region, the inference profile ids or ARNs of the models you may use, and how to sign in.
2. For single sign-on, install the AWS command line (`brew install awscli`) and run `aws configure sso`.
3. In OpenTeam: Settings > Accounts > New account > "Company account on AWS Bedrock". If Bedrock already works in your terminal, a **From** button with the folder's name fills the form. Otherwise fill in region, profile, models and the sign-in command `aws sso login --profile NAME`. Press **Go on**.
4. In that account's **More** menu choose **Try it**. It runs one very small turn and costs a fraction of a cent.
5. Choose this account for a member, or use it for the whole team.

Instead of a profile you can type a key. It is saved in a file only you can read and is not shown again.

Bedrock has no web search and no 5-hour or weekly limits; OpenTeam shows its tokens and Claude Code's cost estimate. A "429" or "ThrottlingException" is temporary.

In `config.toml` the same login looks like this (the short form `work = "/folder"` also works):

```toml
[accounts.claude.company]
kind = "bedrock"
dir = "~/.claude-company"
region = "us-east-1"
profile = "work"
refresh = "aws sso login --profile work"
models = { sonnet = "us.anthropic.claude-sonnet-4-6", haiku = "us.anthropic.claude-haiku-4-5-20251001-v1:0" }
```

Other settings are `export` (a command that prints credentials), `base_url` and `mantle = true`.

### IAM permissions

The identity needs these, on your inference profiles and foundation models (from Claude Code's guide). Your account also needs access to the models and, once, the use case form in the Bedrock console. The Mantle endpoint has its own actions under `bedrock-mantle:`.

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

## Google Vertex and the Anthropic Console

Vertex needs a project, a region (such as `global`, `eu` or `us`), `gcloud auth application-default login`, and the permission `aiplatform.endpoints.predict` (role `roles/aiplatform.user`). The Console takes an API key or its own sign-in. Both are paid by use and shown like Bedrock.
