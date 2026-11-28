#!/usr/bin/env python3
"""Refresh the RECENT block in README.md from public GitHub activity.

GEMINI_API_KEY optional: when set, Gemini rewrites the bullets, otherwise a
plain formatter is used.
"""
import json
import os
import re
import urllib.request

USER = os.environ.get("GH_USER", "vinay-852")
TOKEN = os.environ.get("GITHUB_TOKEN")
KEY = os.environ.get("GEMINI_API_KEY")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
START, END = "<!-- RECENT:START -->", "<!-- RECENT:END -->"


def get(url, headers=None, data=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def events():
    h = {"Accept": "application/vnd.github+json", "User-Agent": USER}
    if TOKEN:
        h["Authorization"] = f"Bearer {TOKEN}"
    return get(f"https://api.github.com/users/{USER}/events/public?per_page=100", h)


def summarise(raw):
    rows, seen = [], set()
    for e in raw:
        repo, day, p = e["repo"]["name"], e["created_at"][:10], e.get("payload", {})
        kind = e["type"]
        if kind == "PushEvent" and p.get("commits") and (repo, day) not in seen:
            seen.add((repo, day))
            msgs = [c["message"].split("\n")[0][:80] for c in p["commits"][:3]]
            rows.append({"day": day, "repo": repo, "kind": "push", "n": len(p["commits"]), "messages": msgs})
        elif kind == "PullRequestEvent" and p["action"] in ("opened", "closed", "reopened"):
            pr = p["pull_request"]
            if (repo, pr["number"]) in seen:
                continue
            seen.add((repo, pr["number"]))
            rows.append({"day": day, "repo": repo, "kind": "pr", "number": pr["number"],
                         "action": "merged" if p["action"] == "closed" and pr.get("merged") else p["action"],
                         "title": (pr.get("title") or "").strip()})
        elif kind == "ReleaseEvent":
            rows.append({"day": day, "repo": repo, "kind": "release", "tag": p["release"]["tag_name"]})
        elif kind == "CreateEvent" and p.get("ref_type") == "repository":
            rows.append({"day": day, "repo": repo, "kind": "repo"})
    rows.sort(key=lambda r: r["day"], reverse=True)
    return rows[:6]


def plain(rows):
    out = []
    for r in rows:
        if r["kind"] == "push":
            out.append(f"- **{r['repo']}** — {r['n']} commit{'s' if r['n'] != 1 else ''}: " + "; ".join(r["messages"]) + f" <sub>{r['day']}</sub>")
        elif r["kind"] == "pr":
            t = f": {r['title']}" if r["title"] else ""
            out.append(f"- **{r['repo']}** — PR #{r['number']} {r['action']}{t} <sub>{r['day']}</sub>")
        elif r["kind"] == "release":
            out.append(f"- **{r['repo']}** — released `{r['tag']}` <sub>{r['day']}</sub>")
        else:
            out.append(f"- **{r['repo']}** — new repository <sub>{r['day']}</sub>")
    return "\n".join(out)


def gemini(rows):
    prompt = (
        "Write 2-3 one-line bullets for a GitHub profile 'What is new' section. "
        "Start each with '- ', bold the repo, no emoji, no hype, no invented facts, "
        "end with <sub>YYYY-MM-DD</sub>. Use only this data:\n"
        + json.dumps(rows, indent=1)
    )
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.2, "maxOutputTokens": 250}}).encode()
    data = get(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={KEY}",
               {"Content-Type": "application/json"}, body)
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("- ")]
    if not lines:
        raise ValueError("no bullets")
    return "\n".join(lines[:3])


def main():
    text = open("README.md", encoding="utf-8").read()
    if START not in text:
        raise SystemExit("markers missing")
    rows = summarise(events())
    body = plain(rows) if rows else "- nothing public in the last 90 days"
    if rows and KEY:
        try:
            body = gemini(rows)
        except Exception as exc:
            print(f"gemini failed: {exc}")
    new = re.sub(re.escape(START) + r".*?" + re.escape(END), f"{START}\n{body}\n{END}", text, flags=re.S)
    if new != text:
        open("README.md", "w", encoding="utf-8").write(new)
        print("updated")
    else:
        print("no change")


if __name__ == "__main__":
    main()
