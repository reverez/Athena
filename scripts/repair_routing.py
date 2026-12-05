"""Fail-closed, persistent repair routing state machine. No generated code execution."""
from dataclasses import dataclass, replace, asdict
from enum import Enum
import json
import hashlib
from pathlib import Path

class Stage(str, Enum):
    SPECIALIST="specialist"
    REVIEW="review_required"
    RETRY="specialist_retry"
    PRIMARY="primary"
    ACCEPTED="accepted_benchmark"
    STOPPED="stopped_for_review"

@dataclass(frozen=True)
class Job:
    task: str
    stage: Stage=Stage.SPECIALIST
    tier: str="specialist"
    attempts: int=0
    candidate_sha256: str|None=None
    last_score: dict|None=None
    request_seconds: float=0.0

def submitted(job, digest, seconds):
    if job.stage not in (Stage.SPECIALIST,Stage.RETRY,Stage.PRIMARY):
        raise ValueError("Not awaiting generation")
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid digest")
    if isinstance(seconds,bool) or not isinstance(seconds,(int,float)) or not 0<=seconds<=3600:
        raise ValueError("Invalid latency")
    return replace(job,stage=Stage.REVIEW,attempts=job.attempts+1,candidate_sha256=digest,last_score=None,request_seconds=job.request_seconds+seconds)

def reviewed(job, candidate, score):
    if job.stage!=Stage.REVIEW:
        raise ValueError("Job not awaiting review")
    if hashlib.sha256(candidate).hexdigest()!=job.candidate_sha256:
        raise ValueError("Candidate modified")
    if score.get("task")!=job.task or score.get("sha256")!=job.candidate_sha256:
        raise ValueError("Mismatched score")
    counts=[score.get(k) for k in ("checks","passed","failed")]
    if any(type(n) is not int for n in counts):
        raise ValueError("Invalid counts")
    n,p,f=counts
    if n<=0 or p<0 or f<0 or p+f!=n or type(score.get("pass")) is not bool or score["pass"]!=(f==0):
        raise ValueError("Inconsistent score")
    if f==0:
        return replace(job,stage=Stage.ACCEPTED,last_score=score)
    if job.tier=="primary":
        return replace(job,stage=Stage.STOPPED,last_score=score)
    if job.attempts==1:
        if not score.get("failure_examples"):
            return replace(job,stage=Stage.STOPPED,last_score=score)
        return replace(job,stage=Stage.RETRY,last_score=score)
    if job.attempts==2:
        return replace(job,stage=Stage.PRIMARY,tier="primary",last_score=score)
    raise ValueError("Retry budget exhausted")

def save(job,path):
    path=Path(path)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(asdict(job),indent=2,allow_nan=False),encoding="utf-8")
    temp.replace(path)
