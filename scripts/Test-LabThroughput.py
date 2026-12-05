import argparse
import datetime
import json
import pathlib
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=18080)
    p.add_argument("--tokens",type=int,choices=(128,256,512,1024),default=256)
    p.add_argument("--timeout",type=int,default=180)
    p.add_argument("--label",default="default")
    args=p.parse_args()
    base=f"http://127.0.0.1:{args.port}/v1"
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(base+"/models",timeout=10) as resp:
        model=json.load(resp)["data"][0]["id"]
    body={"model":model,"messages":[{"role":"user","content":"Explain the principles of a reproducible scientific experiment in a detailed, numbered tutorial. Continue until the explanation is complete."}],"temperature":0,"max_tokens":args.tokens,"stream":True,"stream_options":{"include_usage":True},"chat_template_kwargs":{"enable_thinking":False}}
    req=urllib.request.Request(base+"/chat/completions",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    start=time.perf_counter()
    first=None
    chunks=0
    chars=0
    usage=None
    timings=None
    candidates=[]
    finish=None
    complete=False
    error=None
    try:
        with opener.open(req,timeout=args.timeout) as resp:
            for raw in resp:
                line=raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                data=line[5:].strip()
                if data=="[DONE]":
                    complete=True
                    break
                event=json.loads(data)
                if event.get("usage"):
                    usage=event["usage"]
                if event.get("timings"):
                    timings=event["timings"]
                for choice in event.get("choices",[]):
                    delta=choice.get("delta",{})
                    content=(delta.get("content") or "")+(delta.get("reasoning_content") or "")+(delta.get("reasoning") or "")
                    if content:
                        candidates.append(content)
                        if first is None:
                            first=time.perf_counter()-start
                        chunks+=1
                        chars+=len(content)
                    finish=choice.get("finish_reason") or finish
                if time.perf_counter()-start>args.timeout:
                    raise TimeoutError("wall-time limit reached")
    except Exception as exc:
        error=str(exc)
    elapsed=time.perf_counter()-start
    timestamp=datetime.datetime.now(datetime.timezone.utc)
    report={"schema":1,"label":args.label,"timestamp":timestamp.isoformat(),"model":model,"max_tokens":args.tokens,"wall_seconds":elapsed,"first_content_seconds":first,"content_chunks":chunks,"content_characters":chars,"usage":usage,"engine_timings":timings,"finish_reason":finish,"completed_stream":complete,"error":error,"generated_text":"".join(candidates)}
    if usage and usage.get("completion_tokens"):
        report["end_to_end_completion_tokens_per_second"]=usage["completion_tokens"]/elapsed
    path=ROOT/"experiments"/("throughput-"+timestamp.strftime("%Y%m%d-%H%M%S-%f")+".json")
    path.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
    if error or not complete:
        raise SystemExit(1)

if __name__=="__main__":
    main()
