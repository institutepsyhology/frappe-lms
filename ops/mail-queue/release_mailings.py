"""Add a versioned read-only overlay without replacing previous runtime work."""
import argparse
import fcntl
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from deploy import (HERE, RUNTIME, COMPOSE, IMAGE, OVERLAYS, BENCH, SERVICES, DOCKER, read, digest,
                    run, require, replace_config, preserve, ping)

INITIAL = "52e4f8eb10a4fe08625b045973f25fdb784cab53709e1ff33f84f2ff90ea460b"
NAMES = ("mail_content.py","mail_links.py","mail_audience.py","school_mail.py")
PATH = BENCH+"apps/lms/lms/lms/"
MARKER = b"    - /opt/company-lms/overlays/mail-queue-eccc1b033b0389dc9bd2/mail_open.py:"
DATA = {n:read(HERE/n) for n in NAMES}
STAMP = digest(b"".join(DATA.values()))[:20]
DEST = OVERLAYS/("school-mail-"+STAMP)
LINUX_PYTHON = BENCH+"env/bin/python"


def normalize(config, directory):
    with NamedTemporaryFile(dir=RUNTIME,suffix=".yaml") as tmp:
        tmp.write(config)
        tmp.flush()
        meta=json.loads(run(*DOCKER,"-f",tmp.name,"config","--format","json"))
    for service in SERVICES:
        spec=meta["services"][service]
        require(run("docker","image","inspect","-f","{{.Id}}",spec["image"]).decode().strip()==IMAGE,"Image changed")
        for module in NAMES:
            hits=[v for v in spec["volumes"] if v["target"]==PATH+module]
            require(len(hits)==int(bool(directory)),"Unexpected binding")
            if hits:
                vol=hits[0]
                require(vol.get("read_only") and vol.get("type")=="bind" and vol["source"]==str(directory/module),"Wrong volume")
                spec["volumes"].remove(vol)
    return meta


def running(svc, directory):
    cid=run(*DOCKER,"ps","-q",svc).decode().strip()
    require(re.fullmatch("[0-9a-f]{12,64}",cid),"Missing service")
    state=json.loads(run("docker","inspect",cid))[0]
    require(state["Image"]==IMAGE and state["State"]["Running"],"Unexpected runtime")
    expected=run(*DOCKER,"config","--hash",svc).decode().split()[-1]
    require(state["Config"]["Labels"]["com.docker.compose.config-hash"]==expected,"Runtime drift "+svc)
    for module in NAMES:
        if directory:
            require(run("docker","exec",cid,"cat",PATH+module)==read(directory/module),"Unexpected file content")
        else:
            run("docker","exec",cid,"test","!","-e",PATH+module)
    if directory:
        run("docker","exec","-w",BENCH+"sites",cid,LINUX_PYTHON,"-B","-c","from lms.lms import school_mail")
    return cid


def switch(directory,sites):
    for svc in SERVICES:
        run(*DOCKER,"up","-d","--no-deps","--pull","never","--no-build",svc)
        if svc=="backend":
            ping(sites,18)
        running(svc,directory)
        print(svc,"verified",flush=True)
    ping(sites)


def deploy(mode,sites):
    require(len(set(sites))==3 and all(re.fullmatch(r"[a-zA-Z0-9.-]+\.[a-zA-Z]+",s) for s in sites),"Site names")
    live=read(COMPOSE)
    old=None
    baseline=live
    if digest(live)!=INITIAL:
        hit=re.search(rb"    - (/opt/company-lms/overlays/school-mail-[a-f0-9]{20})/mail_content\.py:",live)
        require(hit,"Review later changes to compose.yaml first")
        old=Path(hit.group(1).decode())
        require(old.resolve()==old and read(old/"active.yaml")==live,"Runtime snapshot mismatch")
        baseline=read(old/"baseline.yaml")
    require(digest(baseline)==INITIAL and baseline.count(MARKER)==4,"Review runtime baseline")
    delta=b"".join(f"    - {DEST/n}:{PATH+n}:ro\n".encode() for n in NAMES)
    target=baseline.replace(MARKER,delta+MARKER)
    normal=normalize(baseline,None)
    require(normal==normalize(live,old)==normalize(target,DEST),"Unexpected changes")
    for svc in SERVICES:
        cid=running(svc,old)
        if svc=="backend":
            for code in DATA.values():
                run("docker","exec","-i",cid,LINUX_PYTHON,"-B","-c","import sys; compile(sys.stdin.buffer.read(),'<release>','exec')",data=code)
    ping(sites)
    print("Preflight OK", STAMP, "active",old==DEST,flush=True)
    if mode=="check" or (mode=="install" and old==DEST):
        return
    if mode=="rollback":
        require(DEST==old,"Wrong rollback version")
        target=read(DEST/"previous.yaml")
        prior=re.search(rb"    - (/opt/company-lms/overlays/school-mail-[a-f0-9]{20})/mail_content\.py:",target)
        new=Path(prior.group(1).decode()) if prior else None
        require(normal==normalize(target,new),"Rollback mismatch")
    else:
        new=DEST
        require(DEST.resolve()==DEST,"Overlay path changed")
        DEST.mkdir(mode=0o700,exist_ok=True)
        for filename,content in DATA.items():
            preserve(DEST/filename,content,0o644)
        for filename,content in (("active.yaml",target),("previous.yaml",live),("baseline.yaml",baseline)):
            preserve(DEST/filename,content,0o600)
    replace_config(live,target)
    try:
        switch(new,sites)
    except BaseException:
        replace_config(target,live)
        switch(old,sites)
        raise


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["check","install","rollback"])
    parser.add_argument("sites",nargs=3)
    args=parser.parse_args()
    with (RUNTIME/".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        deploy(args.mode,args.sites)
