---
name: deploy-to-test
description: Deploy the current code to the Railway test environment (never production), wait until healthy, and check it
disable-model-invocation: true
---

Deploy the code in this folder to Wasl's Railway **test** environment and check it works.
Never touch production: every railway command below must include `-e test`.
If anything would affect production, stop and ask.

## 1. Show what will be deployed

Run `git status --short` and `git log --oneline -1`, and tell the user which commit and which
uncommitted changes are about to go to test. `railway up` uploads this folder as it is,
including uncommitted changes (files in `.railwayignore` are left out).

## 2. Deploy to test

```bash
railway up -e test -s wasl_api --ci
```

If the build fails, show the error lines from the build output and stop.

## 3. Wait until it is healthy

Call `https://waslapi-test.up.railway.app/health/database` every 10 seconds, for up to 3 minutes,
until it returns `{"status":"ok"}`. If it never does, go to step 5 and report.

## 4. Smoke checks

- `https://waslapi-test.up.railway.app/health` returns 200.
- `https://waslapi-test.up.railway.app/api/store/products` without a token returns 401
  (the app started and sign-in checks run).

## 5. Read the logs

```bash
railway logs -e test -s wasl_api
```

Look for `ERROR`, `Traceback` or `-> 500` in the latest lines. Quote any you find.

## 6. Confirm production was not touched

```bash
railway deployment list -s wasl_api -e production
```

The newest production deployment must be the same one as before step 2.

## 7. Report

In a few lines: what was deployed, whether test is healthy, any errors from the logs, and that
production is unchanged. Do not push to git and do not deploy anywhere else.