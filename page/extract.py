import zipfile,sys,os,hashlib,json
os.makedirs("/root/pk",exist_ok=True)
for p in sys.argv[1:]:
    base=os.path.basename(p)[:-4]; d="/root/pk/"+base; os.makedirs(d,exist_ok=True)
    z=zipfile.ZipFile(p)
    for n in z.namelist():
        for want,out in (("atif/trajectory.json","atif_trajectory.json"),("turns.json","turns.json"),("run.json","run.json"),("manifest.json","manifest.json")):
            if n.endswith("/"+want) or n==want:
                if want!="atif/trajectory.json" and n.count("/")>1: continue
                open(d+"/"+out,"wb").write(z.read(n))
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for b in iter(lambda:f.read(1<<20),b""): h.update(b)
    open(d+"/zip.txt","w").write("%s %d"%(h.hexdigest(),os.path.getsize(p)))
    print(base,os.listdir(d))
