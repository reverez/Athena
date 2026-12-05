import argparse
import collections
import json
import math
import pathlib
import re
import struct

ROOT = pathlib.Path(__file__).resolve().parents[1]
FORMATS = {0:"B",1:"b",2:"H",3:"h",4:"I",5:"i",6:"f",7:"?",10:"Q",11:"q",12:"d"}

def inspect(path):
    size=path.stat().st_size
    with path.open("rb") as f:
        def read(n):
            if n<0 or n>64*1024*1024 or f.tell()+n>size:
                raise ValueError("truncated or invalid header")
            b=f.read(n)
            if len(b)!=n:
                raise EOFError()
            return b
        def u32(): return struct.unpack("<I",read(4))[0]
        def u64(): return struct.unpack("<Q",read(8))[0]
        def skip(n):
            if n<0 or f.tell()+n>size:
                raise ValueError("truncated header field")
            f.seek(n,1)
        def string(keep=True):
            n=u64()
            if n>64*1024*1024:
                raise ValueError("string length limit")
            if keep: return read(n).decode("utf-8",errors="replace")
            skip(n)
        def value(kind, keep=False, depth=0):
            if depth>2:
                raise ValueError("nested arrays limit")
            if kind in FORMATS:
                fmt="<"+FORMATS[kind]
                return struct.unpack(fmt,read(struct.calcsize(fmt)))[0]
            if kind==8:
                return string(keep)
            if kind==9:
                itemtype=u32()
                n=u64()
                if n>100000000:
                    raise ValueError("array count limit")
                if itemtype in FORMATS:
                    skip(n*struct.calcsize("<"+FORMATS[itemtype]))
                else:
                    for _ in range(n):
                        value(itemtype,False,depth+1)
                return {"array_type":itemtype,"length":n}
            raise ValueError(f"unsupported GGUF metadata type {kind}")
        if read(4)!=b"GGUF":
            raise ValueError("not GGUF")
        version=u32()
        if version not in (2,3):
            raise ValueError(f"unsupported version {version}")
        tensors=u64()
        count=u64()
        if tensors>1000000 or count>100000:
            raise ValueError("unreasonable header count")
        meta={}
        for _ in range(count):
            key=string()
            kind=u32()
            keep=not key.startswith("tokenizer.") and ("expert" in key or "context" in key or "embedding" in key or "block_count" in key or key.startswith("general.") or key.startswith("split.") or "attention" in key)
            val=value(kind,keep)
            if keep and val is not None:
                meta[key]=val
        tensor_types=collections.Counter()
        expert_tensors=0
        params=0
        expert_params=0
        expert_axes=set()
        expert_layers=set()
        examples=[]
        for _ in range(tensors):
            name=string()
            dims_count=u32()
            if not 1<=dims_count<=4:
                raise ValueError("unexpected dimension count")
            dims=[u64() for _ in range(dims_count)]
            kind=u32()
            offset=u64()
            tensor_types[str(kind)]+=1
            params+=math.prod(dims)
            if "_exps" in name or "expert" in name.lower():
                expert_tensors+=1
                expert_params+=math.prod(dims)
                expert_axes.add(dims[-1])
                layer=re.search(r"blk\.(\d+)\.",name)
                if layer: expert_layers.add(int(layer.group(1)))
                if len(examples)<6: examples.append({"name":name,"shape":dims,"type":kind})
        return {"file":path.name,"partial":path.suffix==".partial","available_bytes":size,"version":version,"tensor_count":tensors,"header_bytes":f.tell(),"metadata":meta,"tensor_type_counts":dict(tensor_types),"parameter_count_from_shapes":params,"expert_parameters":expert_params,"expert_axis_sizes":sorted(expert_axes),"expert_tensor_count":expert_tensors,"expert_layer_count":len(expert_layers),"example_expert_tensors":examples}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--shard",type=int,choices=(1,2),default=1)
    args=ap.parse_args()
    meta=json.loads((ROOT/"config"/"model-Qwen3.8-Flash-Next-GSQ-RCO-GGUF.json").read_text(encoding="utf-8-sig"))
    name=meta["files"][args.shard-1]["rfilename"]
    path=ROOT/"models"/"qwen-flash-next"/name
    if not path.exists(): path=path.with_name(path.name+".partial")
    report=inspect(path)
    (ROOT/"config"/f"qwen-shard-{args.shard}-header.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__":
    main()

