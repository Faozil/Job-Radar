# Job Radar

Every six hours, Job Radar reads the public job boards of companies that hire in visa-friendly
European countries and Canada, Germany's federal job board and a few remote-job feeds. It keeps the
roles each search looks for (DevOps and cloud roles in one, product managers in another), reads each
ad for visa and relocation signals, and emails each search's **new** matches to its own address.

It runs on AWS Lambda, is deployed with Terraform through GitHub Actions (OIDC, no stored keys), and
stays inside AWS's always-free limits.

An example digest (companies made up):

```text
Subject: Job Radar: 2 new roles (9 Oct)

Site Reliability Engineer
Northwind Payments · Berlin
Mentions visa or relocation support
Fit 75% · you have: Kubernetes, Terraform, AWS · also asks for: Go
https://example.com/jobs/123

Platform Engineer, Observability
Contoso Cloud · Amsterdam
Sponsorship not mentioned · Asks for Dutch
Fit 50% · you have: Prometheus, Grafana · also asks for: GCP, Linux
https://example.com/jobs/456
```

## Architecture

```mermaid
flowchart LR
    S["EventBridge Scheduler<br/>every 6 hours, Africa/Lagos"] --> L["Lambda: job-radar<br/>Python 3.13, arm64"]
    L -->|fetch| B["Greenhouse, Lever, Ashby, SmartRecruiters<br/>company job boards"]
    L -->|fetch| A["Bundesagentur für Arbeit, Arbeitnow<br/>We Work Remotely, Jobicy"]
    L <-->|jobs already sent| D[("DynamoDB<br/>TTL 120 days")]
    P["SSM Parameter Store<br/>SecureString"] -->|Gmail address, app password| L
    L -->|digest, SMTP over TLS| T["Gmail"]
    L -->|logs and EMF metrics| C["CloudWatch"]
    C -->|run failed| E["SNS email"]
    G["GitHub Actions"] -->|OIDC| R["IAM deploy role<br/>(scoped by name + permissions boundary)"]
    R -->|terraform apply| L
```

Each run:

1. Fetches every board and feed in parallel. One that is down is reported, not fatal.
2. For each search, keeps roles whose **title** matches (DevOps, SRE, platform, cloud... or product
   manager and product owner) and whose **location** is in a target country, or that are remote for
   EMEA or worldwide, and drops jobs already sent (DynamoDB).
3. Reads each remaining ad sentence by sentence and labels it *mentions visa or relocation
   support*, *unclear*, *not mentioned* or *excludes sponsorship*. Some feeds only list titles, so
   their full ads are fetched at this point, for these few jobs only. Ads that exclude sponsorship,
   require an existing work permit or are written in German are dropped. Ads that ask for German,
   Dutch, French and so on are flagged.
4. Scores each ad against your skills: of the tools the ad names, how many you have, and which
   ones you don't.
5. Sends each search its own email, sponsorship-friendly ads first and then the best fits, and only
   then records them, so a failed email is retried on the next run.

## What it costs

| Service | Use per month | Cost |
|---|---|---|
| Lambda | ~120 runs of about 40 seconds at 1 GB (~4,800 GB-seconds) | Always-free tier: 1M requests, 400,000 GB-seconds |
| DynamoDB | a few hundred reads and writes | 5 RCU / 5 WCU provisioned, inside the always-free 25 / 25 |
| EventBridge Scheduler | ~120 invocations | Priced per million, rounds to $0.00 |
| SSM Parameter Store | 2 standard SecureString parameters | No charge for standard parameters; AWS managed KMS key |
| Gmail SMTP | up to 120 emails (none when nothing is new) | Free |
| CloudWatch | 4 custom metrics, 1 alarm, a few MB of logs (14-day retention) | Always-free tier: 10 metrics, 10 alarms, 5 GB of logs |
| S3 (Terraform state) | a few KB | Fractions of a cent |

Things that would cost money were left out on purpose: no VPC (it would need a NAT gateway, about
$32 a month), no customer-managed KMS keys ($1 a month each), no point-in-time recovery.

## Security

- **No AWS keys in GitHub.** The deploy workflow signs in with GitHub's OIDC token. Only jobs in
  the `production` environment of this repository can assume the deploy role.
- **The deploy role cannot escalate.** It can only touch resources whose names start with
  `job-radar`, can only create or change roles that carry the `job-radar-workload-boundary`
  permissions boundary, and is explicitly denied any change to itself or to that boundary.
- **Least-privilege runtime.** The Lambda can write its own logs, read and write one table, and
  read two parameters. Nothing else.
- **Secrets never touch code, plans or state.** The email settings are GitHub environment secrets.
  The deploy passes them to Terraform as ephemeral variables, which feed write-only SSM arguments
  (`value_wo`), so they never land in a plan file or the state. Mail goes out over TLS with
  certificate checks, using a Gmail app password that can be revoked on its own.
- **No long-lived keys for the one-time setup either.** The bootstrap signs in with `aws login`,
  which gives the CLI short-lived credentials from your console session.
- **Scanned on every change.** On every pull request and push to `main`, Checkov checks the
  Terraform (every skipped check has a written reason next to the resource), and Trivy scans the
  repository for secrets and vulnerable dependencies.

## Setup

You need an AWS account, a Gmail account with 2-Step Verification, and on your laptop Terraform
1.11 or newer, Python 3.11 or newer and AWS CLI 2.32 or newer. Every service used here is available
on AWS's free account plan.

Only the one-time bootstrap runs on your laptop. It creates the role GitHub deploys with, so GitHub
can't create it, and by design GitHub can't change it later either. Everything else is deployed by
GitHub Actions.

### 1. Create a Gmail app password

1. Turn on 2-Step Verification for your Google account if it isn't on already, with a phone or an
   authenticator app as a second step. Until then, the App passwords page says "The setting you
   are looking for is not available for your account". Work or school accounts may not offer app
   passwords at all, so use a personal Gmail.
2. Open [App passwords](https://myaccount.google.com/apppasswords), create one called `job-radar`
   and copy the 16 characters. Treat it like a password: it gives mail access to the account. You
   can revoke it on the same page at any time.
3. Send yourself a test email, without putting the password in your shell history:

   ```bash
   export EMAIL_ADDRESS=you@gmail.com
   read -rs EMAIL_APP_PASSWORD && export EMAIL_APP_PASSWORD
   make test-email
   ```

### 2. Try it locally (no AWS needed)

```bash
make install
make check-boards   # every board should answer OK
make dry-run        # prints what would be sent right now
```

### 3. Bootstrap AWS (once, from your laptop)

1. In the AWS console, create an IAM user with console access and MFA, and attach the
   `AdministratorAccess` and `SignInLocalDevelopmentAccess` policies. Don't use the root user.
2. Sign the CLI in through your browser. No access keys are created; the credentials last a few
   hours at most. The second line hands them to Terraform (run it again if they expire):

   ```bash
   aws login
   eval "$(aws configure export-credentials --format env)"
   ```

3. Create the Terraform state bucket, the GitHub OIDC provider, the deploy role and the
   permissions boundary:

   ```bash
   terraform -chdir=infra/bootstrap init
   terraform -chdir=infra/bootstrap apply
   ```

   For a repository other than `Faozil/Job-Radar`, add `-var="github_repository=owner/name"`
   with the exact case GitHub shows, plus `-var="github_owner_id=..."` and
   `-var="github_repository_id=..."` from `https://api.github.com/repos/owner/name`. GitHub's
   token for repositories created after July 2026 names both ids, so a deleted and recreated
   repository with the same name can't deploy.

4. Follow the steps the output prints. The first backs up this stack's state, which lives in
   `infra/bootstrap/terraform.tfstate` (git-ignored) because this stack creates the bucket:

   ```bash
   aws s3 cp infra/bootstrap/terraform.tfstate s3://<state_bucket>/bootstrap/terraform.tfstate
   ```

### 4. Connect GitHub

1. **Settings > Environments > New environment**, named `production`: the deploy role only trusts
   that name. Add yourself as a required reviewer if you want to approve each deploy.
2. In that environment, add these secrets:

   | Secret | Value |
   |---|---|
   | `EMAIL_ADDRESS` | the Gmail address that sends and receives the digest |
   | `EMAIL_APP_PASSWORD` | the app password from step 1 |
   | `EMAIL_RECIPIENTS` | optional: other addresses per search, as `search=address` entries separated by `;`, for example `product=name@example.com`. Searches left out go to `EMAIL_ADDRESS`. |
   | `ALERT_EMAIL` | optional: where AWS emails you if a run fails |

3. **Settings > Secrets and variables > Actions > Variables**, add:

   | Variable | Value |
   |---|---|
   | `AWS_REGION` | `eu-west-1` |
   | `AWS_DEPLOY_ROLE_ARN` | `deploy_role_arn` from the bootstrap output |
   | `TF_STATE_BUCKET` | `state_bucket` from the bootstrap output |

Workflow logs are public on a public repository. GitHub masks secrets in them, so anything personal
is a secret; the role ARN and bucket name are not secret.

### 5. Deploy

Open **Actions > Deploy > Run workflow**. It runs the tests, signs in to AWS with OIDC, plans and
applies the main stack, and writes the email settings to SSM. If you set `ALERT_EMAIL`, AWS emails
you a link to confirm the subscription.

The radar then runs at 00:00, 06:00, 12:00 and 18:00 Lagos time. To try it straight away, signed in
as in step 3:

```bash
aws lambda invoke --region eu-west-1 --function-name job-radar \
  --cli-binary-format raw-in-base64-out --payload '{}' response.json && cat response.json
```

From now on, every push to `main` that changes `src/`, `config/` or `infra/main/` deploys itself.

To change the Gmail address, app password or recipients later, update the secrets, increase
`email_settings_version` in [`infra/main/variables.tf`](infra/main/variables.tf) by one, and push.

## Configuration

Everything lives in [`config/job-radar.toml`](config/job-radar.toml): the boards, the feeds, the
searches, the locations, the remote regions and the languages to flag. Edit it, check it with
`make check-boards` and `make dry-run`, then push.

Each `[searches.<name>]` table is one email: its own `title_include` and `title_exclude` patterns,
an optional `skills` list for the fit score, and a `title` for the subject line ("Job Radar: 12 new
product roles"). The locations, remote regions, languages and visa rules in `[filters]` apply to
every search. A search goes to `EMAIL_ADDRESS` unless the `EMAIL_RECIPIENTS` secret names other
addresses for it, so no address ends up in this public file (for local runs, export
`EMAIL_RECIPIENTS` the same way). The repository has two searches: `devops`, and `product` for
product managers and product owners, junior to senior.

To add a company, open its careers page and look at where the job links go:

| Job links go to | Add |
|---|---|
| `job-boards.greenhouse.io/<id>` or `boards.greenhouse.io/<id>` | `source = "greenhouse"`, `id = "<id>"` |
| `jobs.lever.co/<id>` | `source = "lever"`, `id = "<id>"` |
| `jobs.eu.lever.co/<id>` | `source = "lever"`, `id = "<id>"`, `region = "eu"` |
| `jobs.ashbyhq.com/<id>` | `source = "ashby"`, `id = "<id>"` |
| `jobs.smartrecruiters.com/<id>` | `source = "smartrecruiters"`, `id = "<id>"` |

The feeds each have a `[feeds.<name>]` section and can be switched off with `enabled = false`:

| Feed | What it adds |
|---|---|
| `bundesagentur` | Germany's federal job board, without recruitment and temp agencies. Not an official API: it is the one the agency's own site uses, [documented by bundesAPI](https://github.com/bundesAPI/jobsuche-api). |
| `arbeitnow` | A German job board aggregator |
| `weworkremotely` | Remote jobs by category (RSS): `devops` and `product` |
| `jobicy` | Remote jobs by tag |

`skip_german_ads = true` drops ads written in German, which is most of what the federal job board
lists. That is also why the federal job board, like the SmartRecruiters boards, is only searched
with DevOps keywords: product roles come from the other company boards and the remote feeds.

A search's `skills` list your tools, by the names in
[`src/jobradar/skills.py`](src/jobradar/skills.py) (61 common DevOps tools, with aliases such as k8s
and EKS for Kubernetes; other names match as whole words). Each email entry then shows a fit score,
the tools you have that the ad names (most mentioned first, so you know what to put forward in your
CV) and the ones it asks for that you don't list. A company's own product is ignored, so Datadog
ads don't all ask for Datadog.

A few rules worth knowing:

- Junior, mid and senior roles pass. Staff level and above, managers, interns and freelance roles
  don't.
- `max_age_days` only applies to the feeds. Company boards only list open jobs, and some keep a
  role open for years, so an age limit there would hide real openings.
- "Systems Engineer" only counts with an IT word in the title, because on its own it is often
  aerospace or medical-device work.
- Some place names are left out because they exist in other countries too, such as Cambridge
  (Massachusetts), Wales (New South Wales) and Victoria (Australia). Jobs there still match
  through the country name.
- Canada has no Blue Card equivalent: an employer needs an LMIA or the Global Talent Stream to
  hire from abroad, so ads that mention either count as sponsorship. Ads limited to citizens or
  permanent residents are dropped.

### Why not LinkedIn, Indeed or Glassdoor?

None of them has a public job search API. Indeed closed its publisher API to new developers, Glassdoor
closed its API to new partners, and LinkedIn's job APIs are for approved partners posting jobs, not
for reading them. All three forbid scraping in their terms. Their own email alerts cover them better
than a scraper would.

## Running without AWS

[`.github/workflows/radar.yml`](.github/workflows/radar.yml) runs the same code on GitHub
Actions, free for public repositories. Start it from the Actions tab for a dry run, or uncomment its
schedule and add `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD` and, if you use it, `EMAIL_RECIPIENTS` as
repository secrets to use it instead of AWS. It keeps the list of jobs already sent in the Actions
cache.

## Observability

Each run prints one JSON line, with totals and counts per search, so CloudWatch Logs Insights can
query it directly:

```text
fields @timestamp, fetched, matched, new, notified, failed
| filter event = "run_complete"
| sort @timestamp desc
```

It also publishes `JobsFetched`, `Matches`, `NewJobs` and `BoardErrors` in the `JobRadar` namespace
through the Embedded Metric Format, which costs no API calls. A failed run raises the
`job-radar-errors` alarm, which emails you through SNS. That path doesn't use Gmail, so a revoked
app password still gets reported.

## Development

| Command | What it does |
|---|---|
| `make test` | Unit tests (no network needed) |
| `make lint` | Ruff and `terraform fmt -check` |
| `make format` | Fix formatting |
| `make scan` | Checkov on the Terraform |
| `make dry-run` | Print what would be sent right now |
| `make check-boards` | Check every board and feed answers, and count its candidates |
| `make test-email` | Send a test email with your settings |

On Windows, run these inside WSL, or run the commands from the `Makefile` directly with
`PYTHONPATH=src` set.

```text
src/jobradar/
  sources/        one adapter per board or feed
  filters.py      title, location, freshness, sponsorship and language rules
  skills.py       known DevOps tools and the fit score against your skills
  pipeline.py     fetch -> filter -> skip seen -> read ads -> classify -> notify -> remember
  store.py        DynamoDB, file and in-memory stores
  notify.py       email (SMTP) and console notifiers
  handler.py      Lambda entry point
  cli.py          local commands
infra/bootstrap/  state bucket, GitHub OIDC, deploy role, permissions boundary
infra/main/       Lambda, Scheduler, DynamoDB, SSM, alarm
config/           job-radar.toml
tests/            unit tests
```

## Roadmap

- More sources: Workday boards, and EURES (the EU job portal) if it gets a public API
- A weekly summary of how many matching roles each company posted
- `terraform test` coverage for the IAM boundary rules

## Author

Built by [Abdul-Faozil Majekodunmi](https://linkedin.com/in/abdul-faozil), DevOps engineer.
MIT licensed.
