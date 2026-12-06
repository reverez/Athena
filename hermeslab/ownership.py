"""Process ownership records. Never act on a PID alone: Windows reuses PIDs quickly."""
import os

import psutil


def identity(proc):
    """(pid, create_time, name) for a psutil.Process. Raises psutil.Error if unreadable."""
    return {"pid": proc.pid, "create_time": proc.create_time(), "name": proc.name()}


def me():
    return identity(psutil.Process(os.getpid()))


def still_ours(record):
    """Live psutil.Process only if pid, create time and name all still match; otherwise None."""
    if not record:
        return None
    try:
        proc = psutil.Process(record["pid"])
        if proc.create_time() == record["create_time"] and proc.name() == record["name"]:
            return proc
    except (psutil.Error, KeyError, TypeError):
        pass
    return None


def alive(record):
    return still_ours(record) is not None


def live_or_unknown(record):
    """For cleanup proof, lack of access does not prove that an owned process exited."""
    try:
        observed = identity(psutil.Process(record["pid"]))
        return all(record[key] == observed[key] for key in observed)
    except psutil.NoSuchProcess:
        return False
    except (psutil.Error, KeyError, TypeError, ValueError):
        return True


def collect_descendants(root_proc, known: dict):
    """Add owner records for all current descendants of root_proc into known (pid -> record)."""
    try:
        children = root_proc.children(recursive=True)
    except psutil.Error:
        return known
    for child in children:
        try:
            rec = identity(child)
        except psutil.Error:
            continue
        known[child.pid] = rec
    return known


def terminate_owned(records, timeout=8):
    """Terminate verified-owned processes (children first), then kill survivors. Returns a report."""
    report = {"terminated": [], "killed": [], "skipped_not_ours": [], "refused": []}
    live = []
    for rec in reversed(list(records)):
        proc = still_ours(rec)
        if proc is None:
            report["skipped_not_ours"].append(rec.get("pid"))
            continue
        try:
            proc.terminate()
            live.append(proc)
            report["terminated"].append(rec["pid"])
        except psutil.NoSuchProcess:
            # A verified child can exit between the ownership check and terminate().
            report["skipped_not_ours"].append(rec["pid"])
        except psutil.Error as e:
            report["refused"].append({"pid": rec["pid"], "error": repr(e)})
    _, survivors = psutil.wait_procs(live, timeout=timeout)
    for proc in survivors:
        try:
            proc.kill()
            report["killed"].append(proc.pid)
        except psutil.NoSuchProcess:
            report["skipped_not_ours"].append(proc.pid)
        except psutil.Error as e:
            report["refused"].append({"pid": proc.pid, "error": repr(e)})
    return report
