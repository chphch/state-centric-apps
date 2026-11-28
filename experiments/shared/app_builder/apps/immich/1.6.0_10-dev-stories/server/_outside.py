"""The one way the extension's bodies reach a service outside the app (a helper, not a body): every call that would
leave the server goes through send(), which hands it to the minimal code library's way out,
../../../../../exoapp/outside.py, when the process has one (outside.configured(): the deployment names the stand-in
that receives the outside calls of every condition of the experiment, EXOAPP_OUTSIDE_URL), and otherwise reaches
nothing.

    send(kind, request, **about) -> answer | None
        kind "email": request {"to", "subject", "text"}, the email send_email makes, sent as outside.call("email",
                      "send", to=, subject=, text=). The answer is the service's ({"accepted": true}). A call that
                      cannot be made (outside.Unavailable) or that the service refuses (outside.Refused) raises, so
                      send_email's try fails and the worker tries again.
        kind "http":  request {"method", "url", "headers", "body"}, a workflow's web-request step (run_workflow), with
                      about = {"file_name", "date"} of the run's asset (the file name of its original, the day it was
                      taken as YYYY-MM-DD), sent as outside.call("home_assistant", "webhook", url=, file_name=,
                      date=). The answer is {"status", "body"}: the service's status and reply. A call that reaches no
                      service answers None, as a URL the server cannot reach; a refusal is the service's answer,
                      {"status": None, "body": {"refused": <why>}}.

Without a way out, send() reaches nothing and answers None: the bodies record in their row what they would have sent,
as the state spec says (email_outbox.message, workflow_runs.requests), and send_email marks the email sent. With one,
the bodies keep that record as well. Outside services themselves are out of casablanca's reach: the only place a call
can go is the stand-in.
"""
from __future__ import annotations

import json
import time
from typing import Any

from exoapp import outside

KINDS = ("email", "http")
SENT: list[dict[str, Any]] = []  # every call this process made, in order (what a test of the bodies reads)


def send(kind: str, request: dict[str, Any], **about: Any) -> dict[str, Any] | None:
    """One outside call, through the stand-in when the process has one; None when it reaches no service."""
    if kind not in KINDS:
        raise ValueError(f"an outside call is one of {KINDS}, not {kind!r}")
    json.dumps(request)  # a call carries JSON only, as the stand-in takes it
    SENT.append({"kind": kind, "request": request, **({"about": about} if about else {}), "at": time.time()})
    if not outside.configured():
        return None
    if kind == "email":  # Unavailable and Refused fail the try: the email was not sent
        return outside.call("email", "send", to=request.get("to"), subject=request.get("subject"),
                            text=request.get("text"))
    fields = {k: about[k] for k in ("file_name", "date") if about.get(k) is not None}
    try:
        answer = outside.call("home_assistant", "webhook", url=request.get("url"), **fields)
    except outside.Refused as e:
        return {"status": None, "body": {"refused": str(e)}}
    except outside.Unavailable:
        return None
    answer = answer if isinstance(answer, dict) else {"reply": answer}
    return {"status": answer.get("status"), "body": answer.get("reply")}
