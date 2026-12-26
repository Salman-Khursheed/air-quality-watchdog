# Deploy, refresh and repair

## Parts

| Part | Where |
|---|---|
| Code | the GitHub repository, branch `main` |
| Data the app reads | release `app-data` of the same repository: five `.parquet` files and `status.json` |
| Daily refresh | `.github/workflows/refresh.yml` |
| App | Streamlit Community Cloud, [air-quality-watchdog.streamlit.app](https://air-quality-watchdog.streamlit.app) |

No secret is needed anywhere. The refresh uses the token that GitHub gives each run.

## Deploy the app

1. Open [share.streamlit.io](https://share.streamlit.io) and choose **Continue with GitHub**.
2. Choose **Create app**, then **Deploy a public app from GitHub**.
3. Fill in: repository `Salman-Khursheed/air-quality-watchdog`, branch `main`, main file
   `streamlit_app.py`, app URL `air-quality-watchdog`.
4. Open **Advanced settings** and choose Python **3.12**. Leave the secrets empty.
5. Choose **Deploy**. The first start takes a few minutes.

A push to `main` updates the app by itself. After a change in `aqwatch/` the running app can keep the old
code in memory: open the app from [share.streamlit.io](https://share.streamlit.io), then **Manage app**,
**Reboot app**. It also loads the new code when it wakes from sleep.
 After 12 hours without visitors the app goes to sleep, and
any visitor can wake it with one click.

## Refresh the data

It is scheduled every day at 03:17 UTC. GitHub often starts it hours later. Most runs end with "The source
has not changed", because the source publishes at irregular times: its recent file changed in January and
then in December 2026. To run it by hand:

```powershell
gh workflow run refresh.yml
```

- `-f force=true` runs even if the source has not changed. Use it after changing the method.
- `-f from_history=true` starts again from the full history. Use it if the stored files are damaged.

What a run does: stops if the source is unchanged, joins the new hours to the stored 210 days, runs the
detector, checks the result, uploads it, and commits `data/live/status.json`. The app picks it up within
an hour.

## Go back

**Code:** `git revert <commit>` and push.

**Data:** every refresh keeps the files from before it for 30 days, as `files-before-this-run`.

```powershell
gh run list --workflow refresh.yml
```

```powershell
gh run download <run id> --name files-before-this-run --dir old
```

```powershell
gh release upload app-data (Get-ChildItem old\*.parquet).FullName old\status.json --clobber
```

## Common failures

| What you see | Why | What to do |
|---|---|---|
| "The source file has lost these columns" | the source was changed | update `aqwatch/clean.py`; the app keeps the old data |
| The download fails, or the file is too small | the source moved or is incomplete | check the addresses in `config/settings.toml`, run again later |
| "Only N stations report, down from M" | many stations are missing from the source | look at the source; if it is right, run with `from_history=true` |
| "The new data ends at ..., before the old data" | the source went back in time | wait for the next update |
| The app shows a small built-in sample | the release cannot be read | check that the release `app-data` has all six files; the app tries again after five minutes |
| The date in the app is old | the source has published nothing newer, or the refresh failed | look at the latest run of "Refresh data" |
| The schedule stopped | GitHub pauses schedules in repositories without activity for 60 days, which happens when the source is quiet for long | choose **Enable workflow** on the Actions page |
