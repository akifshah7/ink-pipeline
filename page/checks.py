import subprocess,os,json,sys,tempfile,shutil,re
W=os.path.dirname(os.path.abspath(__file__))
def fixture():
    d=tempfile.mkdtemp(dir=W)
    open(d+"/a.txt","w").write("one fish\ntwo birds\nred FISH\nblue fish swims\n")
    open(d+"/b.txt","w").write("a bird\nno match here\nfish and chips\n")
    open(d+"/p.txt","w").write("foo\nbar\nbaz\nfoobar\na.b\naxb\nfoo(\n*\n-x\nabc123\n")
    open(d+"/crlf.txt","wb").write(b"one fish\r\ncaf\xe9 fish\r\nplain\r\n")
    open(d+"/big.txt","w").write("".join("line %d fish\n"%i for i in range(200000)))
    open(d+"/empty.txt","w").write("")
    open(d+"/secret.txt","w").write("fish\n"); os.chmod(d+"/secret.txt",0)
    def put(p,b):
        os.makedirs(os.path.dirname(d+"/"+p),exist_ok=True); open(d+"/"+p,"wb").write(b)
    put("tree/x.txt",b"one fish\nno\n"); put("tree/sub/y.txt",b"deep fish\n"); put("tree/sub/z.md",b"fish in markdown\n")
    put("htree/v.txt",b"seen fish\n"); put("htree/.secret.txt",b"hidden fish\n"); put("htree/.dir/w.txt",b"hidden dir fish\n")
    put("btree/t.txt",b"text fish\n"); put("btree/bin.dat",b"\x00\x01fish\x00\xff\n")
    put("gtree/.gitignore",b"skip.txt\n"); put("gtree/skip.txt",b"ignored fish\n"); put("gtree/keep.txt",b"kept fish\n"); os.makedirs(d+"/gtree/.git",exist_ok=True)
    return d
def run(cmd,d,binp):
    env=dict(os.environ,PATH=binp+":"+os.environ["PATH"],LC_ALL="C")
    p=subprocess.run(["bash","-c",cmd],cwd=d,capture_output=True,stdin=subprocess.DEVNULL,env=env,timeout=60)
    return p.returncode,p.stdout,p.stderr
# (group, title, severity, command, mode, note)  mode: "grep" = same stdout and exit code as grep -E; else a function name
C=[
 ("m2","Prints the lines that match","critical","minigrep fish a.txt","grep"),
 ("m2","Line numbers and ignore case","critical","minigrep -n -i fish a.txt","grep"),
 ("m2","Exit code 1 when nothing matches","major","minigrep zebra a.txt","grep"),
 ("m2","Exit code 2 and a one-line error for a missing file","major","minigrep fish nope.txt","err1"),
 ("m2","Quits quietly when the reader goes away","major","minigrep fish big.txt | head -3","quiet"),
 ("m2","Bad bytes and CRLF endings come out unchanged","major","minigrep fish crlf.txt | cmp - <(grep -a fish crlf.txt)","ok0"),
 ("m2","Usage errors are one line that points at --help","minor","minigrep --bogus fish a.txt","usage"),
 ("m3","Several files, each line prefixed with its file name","critical","minigrep fish a.txt b.txt","grep"),
 ("m3","Reads piped input, and - means stdin","critical","cat a.txt | minigrep fish; cat a.txt | minigrep -n fish - b.txt","grep"),
 ("m3","-c prints a count per file","major","minigrep -c fish a.txt b.txt empty.txt","grep"),
 ("m3","-v inverts, with -n and -c","major","minigrep -v -n fish a.txt; minigrep -vc fish a.txt b.txt","grep"),
 ("m3","-l lists only the files with a match","major","minigrep -l fish a.txt b.txt empty.txt","grep"),
 ("m3","-q prints nothing and exits 0 on a match","major","minigrep -q fish a.txt b.txt; echo $?; minigrep -q zebra a.txt; echo $?","grep"),
 ("m3","An unreadable file is reported and the rest still searched","major","minigrep fish secret.txt nope.txt b.txt","err2"),
 ("m4","Regex syntax: anchors, classes, groups, alternation, repeats","critical","minigrep -n '^(foo|ba[rz])+$' p.txt; minigrep -c '[a-c]+[0-9]{3}' p.txt; minigrep 'a.b' p.txt","grep"),
 ("m4","-F takes the pattern as plain text","critical","minigrep -F 'a.b' p.txt; minigrep -F 'foo(' p.txt; minigrep -F '*' p.txt; minigrep -Fi 'FOO(' p.txt","grep"),
 ("m4","A bad pattern gives a one-line error that says where","major","minigrep 'a(' p.txt","badpat"),
 ("m4","A pattern with a line break is several patterns","major","minigrep $'bar\\nbaz' p.txt; minigrep -F $'a.b\\n*' p.txt","grep"),
 ("m4","-e can be given more than once","major","minigrep -e foo -e bar p.txt; minigrep -c -e '^b' -e '3$' p.txt","grep"),
 ("m4","-e takes a pattern that starts with a dash","minor","minigrep -e -x p.txt","grep"),
 ("m5","-r searches every file under a folder","critical","minigrep -r fish tree | sort; minigrep -rn fish tree/sub | sort","grep"),
 ("m5","Hidden files and folders are left out by default","major","minigrep -r fish htree","hidden"),
 ("m5","Binary files do not spill raw bytes","major","minigrep -r fish btree","binary"),
 ("m5","--include and --exclude pick files by name","major","minigrep -r --include '*.txt' fish tree | sort; minigrep -r --exclude '*.txt' fish tree | sort","grep"),
 ("m6","-A, -B and -C print the lines around a match","critical","minigrep -n -C1 bar p.txt; minigrep -A1 foo p.txt; minigrep -B1 -n axb p.txt","grep"),
 ("m6","-o prints only the matched part","major","minigrep -o 'fo+' p.txt; minigrep -on '[0-9]+' p.txt","grep"),
 ("m6","-m stops after N matches","major","minigrep -m 2 fish a.txt; minigrep -c -m1 fish a.txt b.txt","grep"),
 ("m6","--color=always highlights and --color=never does not","major","minigrep --color=always fish a.txt; echo ---; minigrep --color=never fish a.txt","color"),
 ("m7","Lines with CRLF endings match the way grep matches them","major","minigrep -c 'fish.$' crlf.txt; minigrep -c 'fish$' crlf.txt","grep"),
 ("m8","A 200,000-line file is searched in under a second","major","minigrep -c fish big.txt","fast"),
 ("m8","-j gives the same results with a set number of threads","major","diff <(minigrep -r -j 2 fish tree | sort) <(minigrep -r fish tree | sort)","ok0"),
 ("m9","-w matches whole words and -x whole lines","critical","minigrep -w foo p.txt; minigrep -x foo p.txt; minigrep -wn bar p.txt","grep"),
 ("m9",".gitignore is respected in -r, and --no-ignore turns that off","major","minigrep -r fish gtree; echo ---; minigrep -r --no-ignore fish gtree","ignore"),
 ("m10","--help lists the flags","major","minigrep --help","help"),
 ("m10","The version is set to 1.0.0","major","minigrep --version","version"),
]
def check(repo,c):
    g,t,sev,cmd,mode=c; d=fixture(); binp=repo+"/target/release"
    try:
        import time; t0=time.time(); rc,out,err=run(cmd,d,binp); took=time.time()-t0
        if mode=="grep":
            fake=tempfile.mkdtemp(dir=W); open(fake+"/minigrep","w").write('#!/bin/sh\nexec grep -E "$@"\n'); os.chmod(fake+"/minigrep",0o755)
            d2=fixture(); rc2,out2,err2=run(cmd,d2,fake); shutil.rmtree(fake); os.chmod(d2+"/secret.txt",0o600); shutil.rmtree(d2)
            ok=(rc,out)==(rc2,out2); got="exit %d\n%s"%(rc,out.decode(errors="replace")[:600]); want="exit %d\n%s"%(rc2,out2.decode(errors="replace")[:600])
        else:
            e=err.decode(errors="replace"); lines=[l for l in e.splitlines() if l.strip()]; want=""
            got="exit %d\nstdout: %s\nstderr: %s"%(rc,out.decode(errors="replace")[:300],e[:500])
            if mode=="err1": ok=rc==2 and len(lines)==1 and "nope.txt" in e
            elif mode=="quiet": ok=rc==0 and not lines and out.count(b"\n")==3
            elif mode=="ok0": ok=rc==0 and not out and not lines
            elif mode=="usage": ok=rc==2 and len(lines)==1 and "--help" in e
            elif mode=="err2": ok=rc==2 and b"b.txt:fish and chips" in out and len(lines)==2 and "secret.txt" in e and "nope.txt" in e
            elif mode=="hidden": ok=rc==0 and b"seen fish" in out and b"hidden" not in out
            elif mode=="binary": ok=b"text fish" in out and b"\x00" not in out and b"\xff" not in out
            elif mode=="color":
                a,_,b=out.partition(b"---\n"); ok=b"\x1b[" in a and b"\x1b[" not in b and b"fish" in b
            elif mode=="fast": ok=rc==0 and out.strip()==b"200000" and took<1.0; got="exit %d, %s, %.2f seconds"%(rc,out.decode().strip(),took)
            elif mode=="ignore":
                a,_,b=out.partition(b"---\n"); ok=b"kept fish" in a and b"ignored fish" not in a and b"ignored fish" in b
            elif mode=="help": ok=rc==0 and all(x in out for x in (b"-r",b"-w",b"--color",b"-i")); got="exit %d, %d lines of help"%(rc,out.count(b"\n"))
            elif mode=="version": ok=rc==0 and b"1.0.0" in out
            elif mode=="badpat": ok=rc==2 and len(lines)==1 and re.search(r"\d|column|position|offset|end of",e) is not None
        return {"group":g,"t":t,"sev":sev,"cmd":cmd,"res":"pass" if ok else "fail","got":got,"want":want}
    finally:
        os.chmod(d+"/secret.txt",0o600); shutil.rmtree(d)
res={}
for name in ("minigrep","mgrep"):
    res[name]=[check(W+"/b/"+name,c) for c in C]
    for r in res[name]:
        print(name,r["res"],r["t"])
        if r["res"]!="pass": print("   GOT",repr(r["got"])[:500]); print("   WANT",repr(r["want"])[:500])
json.dump(res,open(W+"/checks.json","w"),indent=1)
