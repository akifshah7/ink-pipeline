import zipfile,sys,json,difflib,re,os
out={}
for p in sys.argv[1:]:
    z=zipfile.ZipFile(p); names=z.namelist()
    envs={}
    for n in names:
        m=re.match(r"docker/(turn-\d+|final)/workspace-[0-9a-f]+/(.+)",n)
        if m and not n.endswith("/"): envs.setdefault(m.group(1),{})[m.group(2)]=n
    keys=sorted(k for k in envs if k!="final")+["final"]
    turns=[]
    def txt(n):
        b=z.read(n)
        try: return b.decode("utf-8")
        except Exception: return None
    for a,b in zip(keys,keys[1:]):
        A,B=envs[a],envs.get(b,{}); files=[]
        for path in sorted(set(A)|set(B)):
            if path.startswith((".ink/","target/","scratch/",".git/")): continue
            ia=z.getinfo(A[path]) if path in A else None; ib=z.getinfo(B[path]) if path in B else None
            if ia and ib and ia.CRC==ib.CRC and ia.file_size==ib.file_size: continue
            ta=txt(A[path]) if ia else ""; tb=txt(B[path]) if ib else ""
            st="added" if not ia else "deleted" if not ib else "modified"
            if ta is None or tb is None: files.append({"path":path,"status":st,"add":0,"del":0,"diff":"","binary":True}); continue
            d=list(difflib.unified_diff(ta.splitlines(),tb.splitlines(),lineterm="",n=3))[2:]
            add=sum(1 for l in d if l.startswith("+")); dl=sum(1 for l in d if l.startswith("-"))
            cut=len(d)>500
            files.append({"path":path,"status":st,"add":add,"del":dl,"diff":"\n".join(d[:500]),"cut":cut})
        turns.append({"turn":int(a.split("-")[1]),"files":files})
    F=envs["final"]; fl=0; fb=0; langs={}
    for path,n in F.items():
        if path.startswith((".ink/","target/","scratch/")): continue
        t=txt(n); fb+=z.getinfo(n).file_size
        if t is None: continue
        c=t.count("\n"); 
        if path=="Cargo.lock": continue
        fl+=c; ext={"rs":"Rust","md":"Markdown","toml":"TOML"}.get(path.rsplit(".",1)[-1],"Other"); langs[ext]=langs.get(ext,0)+c
    tests=sum(len(re.findall(r"#\[test\]",txt(n) or "")) for path,n in F.items() if path.endswith(".rs"))
    out[os.path.basename(p)]={"turns":turns,"final_lines":fl,"final_bytes":fb,"final_files":len([x for x in F if not x.startswith(('.ink/','target/','scratch/'))]),"langs":langs,"tests":tests}
json.dump(out,open("/root/diffs.json","w"))
print({k:(len(v["turns"]),v["final_lines"],v["tests"]) for k,v in out.items()})
