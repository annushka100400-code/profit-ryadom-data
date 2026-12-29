"""Existing delivery-health watchdog: dispatch existing news job only when stale.
The built-in short-lived GITHUB_TOKEN is used only for the same repository."""
import datetime as dt
import json
import os
from pathlib import Path
import urllib.request
from urllib.parse import quote

UTC=dt.timezone.utc
def stamp(x):
    return dt.datetime.fromisoformat(x.replace("Z","+00:00")).astimezone(UTC)
def should_dispatch(feed, runs, now):
    if feed.get("homePolicyVersion")!=2 or feed.get("category")!="news" or not feed.get("items"):
        return "invalid feed; investigate"
    age=now-stamp(feed["checkedAt"])
    if age < dt.timedelta(0): return "invalid timestamp; investigate"
    if age <= dt.timedelta(hours=2,minutes=30): return "fresh"
    for r in runs:
        if r.get("status") in {"queued","in_progress","requested","waiting","pending"}:
            return "existing run active"
        if r.get("event")=="workflow_dispatch" and now-stamp(r["created_at"])<dt.timedelta(minutes=90):
            return "recent recovery already requested"
    return "dispatch"
def main():
    feed=json.loads(Path("news-v2.json").read_text())
    now=dt.datetime.now(UTC)
    # No extra API call in the normal case.
    first=should_dispatch(feed,[],now)
    if first!="dispatch":
        print(first)
        if "investigate" in first: raise SystemExit(1)
        return
    repo=os.environ["GITHUB_REPOSITORY"]
    if repo!="annushka100400-code/profit-ryadom-data":
        raise RuntimeError("Unexpected repository; no dispatch")
    token=os.environ["GH_TOKEN"]
    base="https://api.github.com/repos/"+repo+"/actions/workflows/news-refresh.yml"
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    opener=urllib.request.build_opener(NoRedirect)
    def req(path,body=None):
        data=json.dumps(body).encode() if body is not None else None
        r=urllib.request.Request(base+path,data=data,headers={"Authorization":"Bearer "+token,
            "Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28",
            "Content-Type":"application/json","User-Agent":"ProfitRyadomNewsWatchdog/1.0"})
        with opener.open(r,timeout=20) as res:
            return res.status,res.read(2_000_000)
    _,payload=req("/runs?branch=main&per_page=20")
    runs=json.loads(payload)["workflow_runs"]
    decision=should_dispatch(feed,runs,now)
    print(decision)
    if decision=="dispatch":
        code,_=req("/dispatches",{"ref":"main"})
        if code not in (200,204): raise RuntimeError("Dispatch response not accepted")
        print("Existing news refresh requested; run completion will be checked separately.")
if __name__=="__main__":
    main()
