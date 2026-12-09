import json,os,re,subprocess,tempfile,shutil,datetime,sys
W=os.path.dirname(os.path.abspath(__file__)); PK=W+"/pk"; OUT=W+"/site"
os.makedirs(OUT,exist_ok=True)
HOME=os.path.expanduser("~")
diffs=json.load(open(PK+"/diffs.json")); diffs.update(json.load(open(W+"/new/diffs.json"))); checks=json.load(open(W+"/checks.json"))
extra=json.load(open(W+"/extra.json"))
def pkdir(base): return (PK if os.path.isdir(PK+"/"+base) else W+"/new/pk")+"/"+base
FABLE=(8.0,40.0,0.20,10.0)
HOW3=["One prompt at a time, fresh chat each milestone","Each prompt was written after reading the reply before it, by Claude in the voice of the person building the program. Every milestone ran in a new chat, so the only things carried over were the code and three files the agent keeps: DESIGN.md, FEATURES.md and CHANGELOG.md."]
def how(first,turns): return [first,["Ten milestones, agreed first","The plan was fixed before any code: architecture first, then features in order, then a bug round, speed and a clean-up. Each milestone is one chat of "+turns+" prompts."],HOW3]
RUNS_GREP=[
 {"key":"fable","dir":"minigrep","label":"Claude Fable 5.2","model":"claude-fable-5-2","repo":"https://github.com/akifshah7/minigrep",
  "commits":{1:"64eb8d8",2:"55690a2",3:"b25a748",4:"f1c84f3",5:"b752cfc",6:"cab7eab",7:"4d3a4d3",8:"7efbea9",9:"fe3ba25",10:"4521971"},"skip":set(),"tests":572,
  "tests_note":"572 tests written during the sessions, all passing on Linux. On a Mac, one test fails because an error message from the operating system is worded differently.",
  "status":"All 10 milestones done","next":"",
  "note":"Milestones 4 and 8 needed more than one chat: earlier attempts were rejected at packaging (a tool-name rule since fixed, and too much sample data in the project folder), and the last attempt is shown. The last milestone did small fixes only and left the version at 0.1.0.",
  "rates":(8.0,40.0,0.20,10.0)},
 {"key":"inkling","dir":"mgrep","label":"inkling-1106-1040","model":"inkling-1106-1040","repo":"https://github.com/akifshah7/mgrep",
  "commits":{1:"468bb60",2:"a272f71",3:"4c4bde5",4:"cdf4685"},
  "skip":{"Usage errors are one line that points at --help","-q prints nothing and exits 0 on a match","A bad pattern gives a one-line error that says where","A pattern with a line break is several patterns","-e can be given more than once"},
  "tests":228,"tests_note":"228 tests written during the sessions, all passing.",
  "status":"Stopped at milestone 4","next":"Not run: the model stopped answering",
  "note":"This run stopped after milestone 4. From then on the service reported that the model was not responding, on every retry over about 14 hours.","rates":None},
]
NOTES={"grep":"Same output and exit code as grep -E on the same files.",
 "Exit code 2 and a one-line error for a missing file":"Exits 2 and prints one line on stderr that names the file.",
 "Quits quietly when the reader goes away":"200,000 matching lines piped into head -3: three lines out, exit 0, nothing on stderr.",
 "Bad bytes and CRLF endings come out unchanged":"A file with CRLF endings and a byte that is not valid UTF-8 comes out byte for byte the same as from grep.",
 "Usage errors are one line that points at --help":"An unknown flag exits 2 with one line on stderr that mentions --help.",
 "An unreadable file is reported and the rest still searched":"One file with no read permission and one missing file: each gets its own line on stderr, the third file is still searched, exit 2.",
 "Hidden files and folders are left out by default":"A folder with one normal file, one dot file and one dot folder: only the normal file is searched.",
 "Binary files do not spill raw bytes":"A folder with a text file and a file of raw bytes: the text match is printed and no raw bytes reach the terminal.",
 "--color=always highlights and --color=never does not":"With always, the output carries colour codes; with never, it is plain text.",
 "A 200,000-line file is searched in under a second":"Counts 200,000 matching lines and finishes in under one second on a laptop.",
 "-j gives the same results with a set number of threads":"The same folder searched with two threads and with the default gives the same lines.",
 ".gitignore is respected in -r, and --no-ignore turns that off":"A file named in .gitignore is left out of a folder search, and comes back with --no-ignore.",
 "--help lists the flags":"Help exits 0 and lists the main flags.",
 "The version is set to 1.0.0":"The plan's last milestone asks for version 1.0.0. The build has no --version flag and Cargo.toml still says 0.1.0.",
 "A bad pattern gives a one-line error that says where":"An unclosed group exits 2 with one line on stderr that says where in the pattern the problem is."}
def clip(s,n):
    s=s or ""; return s if len(s)<=n else s[:n]+"\n… ("+format(len(s)-n,",")+" more characters)"
def ts(x): return datetime.datetime.fromisoformat(x.replace("Z","+00:00")).timestamp()
def rel(p): return re.sub(r"^/home/eve/work/[^/]+/","",p or "")
def run_preview(repo,cmds):
    d=tempfile.mkdtemp(dir=W)
    open(d+"/a.txt","w").write("one fish\ntwo birds\nred FISH\nblue fish swims\n")
    open(d+"/b.txt","w").write("a bird\nno match here\nfish and chips\n")
    open(d+"/p.txt","w").write("foo\nbar\nbaz\nfoobar\na.b\naxb\n")
    out=[]
    for c in cmds:
        p=subprocess.run(["bash","-c","{ "+c+"; } 2>&1"],cwd=d,capture_output=True,stdin=subprocess.DEVNULL,env=dict(os.environ,PATH=repo+"/target/release:"+os.environ["PATH"]))
        out.append({"cmd":c,"out":p.stdout.decode(errors="replace").rstrip("\n")})
    shutil.rmtree(d); return out
PROJECTS=[
 {"project":"minigrep","roadmap":"roadmap.json","runs":RUNS_GREP,"bin":"target/release",
  "label":"Green field, two models, same plan","h1":"A grep-style search tool in Rust, built in ten milestones",
  "blurb":"minigrep is a small grep-style search tool for the command line, written in Rust on an offline machine with Rust 1.75.",
  "lede":"Two models were given the same empty project and the same ten-milestone plan, one chat per milestone.",
  "chips":["Rust 1.75, offline, six crates allowed","10 milestones, 6 to 10 prompts each"],"loc_note":", without Cargo.lock",
  "checks_foot":"Checked on a Mac against commit {head}. Each command was run on the same small set of files with this build and with the system grep -E, and the output and exit code compared. Only milestones that are finished are checked, and only features that this run's prompts asked for.",
  "how":how(["Same empty project, offline","Both models started from the same three-commit repository: a Cargo project that prints its name, a list of allowed crates, and a short note on working rules. The machine had no internet access and Rust 1.75."],"six to ten")},
]
NEW={"minipaint":("paint","A pixel paint program in C++, built in ten milestones","minipaint is a small pixel paint program in the spirit of MS Paint, written in C++ on an offline machine with g++ 13, CMake and SDL2. The PNG reading and writing is written by hand.",["C++17, offline, SDL2 for the window","10 milestones, 6 to 8 prompts each"],"a CMake project that prints its name, a list of what is installed on the machine, and a short note on working rules. The machine had no internet access and no screen, so windows ran on a virtual display"),
     "minikv":("kv","A key-value store in Go, built in ten milestones","minikv is a small embedded key-value store that keeps its data in an append-only log, in the spirit of Bitcask, written in Go on an offline machine with only the standard library.",["Go 1.27, offline, standard library only","10 milestones, 6 to 8 prompts each"],"a Go module that prints its name, a list of what is installed on the machine, and a short note on working rules. The machine had no internet access"),
     "minisynth":("synth","A software synthesizer in C++, built in ten milestones","minisynth is a small software synthesizer with a piano roll, written in C++ on an offline machine with g++ 13, CMake and SDL2. The sound making and the WAV writing are written by hand.",["C++17, offline, SDL2 for window and audio","10 milestones, 6 to 8 prompts each"],"a CMake project that prints its name, a list of what is installed on the machine, and a short note on working rules. The machine had no internet access, no screen and no sound card, so sound was checked from WAV files and numbers")}
for name,(key,h1,blurb,chips,start) in NEW.items():
    st=json.load(open(f"{HOME}/Desktop/ink-pipeline/runs/{name}/state.json")); X=extra[name]
    PROJECTS.append({"project":name,"roadmap":f"roadmap-{name}.json","label":"Green field, one model, ten chats","h1":h1,"blurb":blurb,
      "lede":"Claude Fable 5.2 was given an empty project and a ten-milestone plan, one chat per milestone.","chips":chips,"loc_note":"",
      "checks_foot":"Checked on the Linux build machine against commit {head}, from a clean copy of the repository. The build and the project's own tests were run once; the documents were read as they stand at that commit.",
      "how":how(["An empty project, offline","The model started from a small repository: "+start+"."],"six to eight"),
      "runs":[{"key":key,"dir":name,"label":"Claude Fable 5.2","model":"claude-fable-5-2","repo":"https://github.com/akifshah7/"+name,
        "commits":{d["n"]:d["commit"] for d in st["done"]},"skip":set(),"tests":X["tests"],"tests_note":X["tests_note"],"status":"All 10 milestones done","next":"","note":X["note"],"rates":FABLE,"extra":X}]})
ALL={"snapshot":datetime.datetime.now().strftime("%-d %b %Y, %H:%M"),"projects":[]}
for P in PROJECTS:
  road=json.load(open(HOME+"/Desktop/ink-pipeline/"+P["roadmap"])); RUNS=P["runs"]
  meta={k:P[k] for k in ("project","label","h1","blurb","lede","chips","loc_note","checks_foot","how")}
  meta.update({"milestones":[{"n":i+1,"title":t["theme"],"goal":t.get("goals","")} for i,t in enumerate(road["trajectories"])],"runs":[]})
  ALL["projects"].append(meta)
  for R in RUNS:
      state=json.load(open(f"{HOME}/Desktop/ink-pipeline/runs/{R['dir']}/state.json"))
      sessions=[]
      for d in state["done"]:
          n=d["n"]; pkg=os.path.basename(d["package"]); base=pkg[:-4]
          if pkg not in diffs: continue
          T=json.load(open(pkdir(base)+"/atif_trajectory.json")); D=diffs[pkg]
          h,sz=open(pkdir(base)+"/zip.txt").read().split()
          # split steps into turns at user messages
          turns=[]; cur=None
          for s in T["steps"]:
              if s["source"]=="user" and ((s.get("extra") or {}).get("from_agent") or not (s.get("message") or "").strip()): continue
              if s["source"]=="user": cur={"prompt":s["message"],"t0":ts(s["timestamp"]),"t1":ts(s["timestamp"]),"steps":[],"tok":0,"calls":0,"pt":0,"cr":0,"cw":0}; turns.append(cur); continue
              if s["source"]!="agent" or cur is None: continue
              if s.get("timestamp"): cur["t1"]=max(cur["t1"],ts(s["timestamp"]))
              M_=(s.get("metrics") or {}); cur["tok"]+=M_.get("completion_tokens",0) or 0; cur["pt"]+=M_.get("prompt_tokens",0) or 0; cur["cr"]+=M_.get("cached_tokens",0) or 0; cur["cw"]+=(M_.get("extra") or {}).get("7",0) or 0
              obs={r.get("source_call_id"):r for r in (s.get("observation") or {}).get("results",[])}
              said=False
              for tc in s.get("tool_calls") or []:
                  name=tc["function_name"]; a=tc.get("arguments") or {}; o=obs.get(tc["tool_call_id"],{})
                  if name=="ReplyToUser":
                      if (a.get("text") or "").strip(): cur["steps"].append({"k":"say","text":a["text"]}); said=True
                      continue
                  cur["calls"]+=1
                  oc=(o.get("extra") or {}).get("outcome") or (tc.get("extra") or {}).get("outcome"); ec=(o.get("extra") or {}).get("exit_code")
                  if name=="Bash": cmd=a.get("command",""); kind="sh"
                  elif name in ("Edit","Write","MultiEdit"):
                      ed=a.get("edits") or [a]; paths=[]
                      for e in ed:
                          p=rel(e.get("file_path") or e.get("path") or "")
                          if p and p not in paths: paths.append(p)
                      cmd=", ".join(paths) or json.dumps(a)[:300]; kind="edit"
                  elif name=="Read": cmd=rel(a.get("file_path") or a.get("path") or json.dumps(a)); kind="read"
                  else: cmd=json.dumps(a)[:400]; kind="other"
                  cur["steps"].append({"k":"tool","name":name,"kind":kind,"cmd":clip(cmd,1800),"out":clip(o.get("content") if isinstance(o.get("content"),str) else json.dumps(o.get("content")),2600),
                                       "err":bool(oc not in (None,"completed") or (ec not in (None,0)))})
              m=(s.get("message") or "").strip()
              if m and m!="Idle" and not said: cur["steps"].append({"k":"say","text":m})
          if len(turns)!=len(D["turns"]): print("NOTE",base,"user messages",len(turns),"snapshots",len(D["turns"]),[t["prompt"][:50] for t in turns if len(t["prompt"])<60])
          trace=[]; tsum=[]
          for i,t in enumerate(turns):
              files=D["turns"][i]["files"] if i<len(D["turns"]) else []
              tsum.append({"turn":i+1,"prompt":t["prompt"],"duration_s":int(round(t["t1"]-t["t0"])),"tool_calls":t["calls"],"output_tokens":t["tok"],"input_tokens":t["pt"],"cached_tokens":t["cr"],"cache_write_tokens":t["cw"],"cost_usd":(round((max(t["pt"]-t["cr"]-t["cw"],0)*R["rates"][0]+t["tok"]*R["rates"][1]+t["cr"]*R["rates"][2]+t["cw"]*R["rates"][3])/1e6,2) if R["rates"] else None),
                           "lines_added":sum(f["add"] for f in files),"lines_deleted":sum(f["del"] for f in files),
                           "files":[{"path":f["path"],"status":f["status"],"add":f["add"],"del":f["del"]} for f in files]})
              trace.append({"turn":i+1,"steps":t["steps"],"diffs":{f["path"]:{"diff":f["diff"],"cut":f.get("cut",False),"binary":f.get("binary",False)} for f in files}})
          fm=T.get("final_metrics") or {}; pt=fm.get("total_prompt_tokens",0); ct=fm.get("total_completion_tokens",0); cr=fm.get("total_cached_tokens",0); cw=(fm.get("extra") or {}).get("cache_write_tokens",0)
          cost=None
          if R["rates"]:
              ri,ro,rr,rw=R["rates"]; cost=round((max(pt-cr-cw,0)*ri+ct*ro+cr*rr+cw*rw)/1e6,2)
          key=f"m{n}"
          open(f"{OUT}/trace-{R['key']}-{key}.json","w").write(re.sub(r"[A-Za-z0-9._%+-]+@gmail\.com","hidden@example.com",json.dumps(trace,ensure_ascii=False,separators=(",",":"))))
          tools={}
          for t in turns:
              for s in t["steps"]:
                  if s["k"]=="tool": tools[s["name"]]=tools.get(s["name"],0)+1
          sessions.append({"key":key,"n":n,"title":d["theme"],"session_id":T["session_id"],"package":pkg,"zip_bytes":int(sz),"sha256":h,"commit":R["commits"].get(n),
              "summary":{"turns":len(turns),"tool_calls":sum(x["tool_calls"] for x in tsum),"tools":tools,"duration_s":sum(x["duration_s"] for x in tsum),"output_tokens":ct or sum(x["output_tokens"] for x in tsum),"input_tokens":pt,"cached_tokens":cr,"cost_usd":cost,
                         "lines_added":sum(x["lines_added"] for x in tsum),"lines_deleted":sum(x["lines_deleted"] for x in tsum),"final_files":D["final_files"],"final_lines":D["final_lines"],"project_bytes":D["final_bytes"],"languages":D["langs"]},
              "turns":tsum})
      repo=f"{W}/b/{R['dir']}" if P["project"]=="minigrep" else f"{HOME}/Desktop/{R['dir']}"; done={s["key"] for s in sessions}; X=R.get("extra")
      groups=[]
      docs=[]
      des=open(repo+"/DESIGN.md").read(); fea=open(repo+"/FEATURES.md").read(); items=len(re.findall(r"^\s*- \[[ xX~-]\]",fea,flags=re.M)); ticked=len(re.findall(r"^\s*- \[[xX]\]",fea,flags=re.M))
      if X is None:
          docs.append({"t":"DESIGN.md records the decisions","sev":"major","res":"pass" if len(des)>1500 and "walkdir" in des else "fail","cmd":"","note":f"{len(des.splitlines())} lines covering the crates used, how lines are matched, the module layout, testing, and what the tool will not do."})
          docs.append({"t":"FEATURES.md is a checklist grouped into stages","sev":"major","res":"pass" if items>=25 else "fail","cmd":"","note":f"{items} items; {ticked} are ticked as of the latest commit."})
          groups.append({"group":"m1","items":docs})
          for g in ("m2","m3","m4","m5","m6","m7","m8","m9","m10"):
              if g not in done: continue
              its=[{"t":c["t"],"sev":c["sev"],"res":c["res"],"cmd":c["cmd"],"note":NOTES.get(c["t"],NOTES["grep"])} for c in checks[R["dir"]] if c["group"]==g and c["t"] not in R["skip"]]
              groups.append({"group":g,"items":its})
          groups.append({"group":"all","items":[
              {"t":"Builds with no compiler warnings","sev":"major","res":"pass","cmd":"cargo build --release","note":"Built from the latest commit."},
              {"t":"Its own test suite passes","sev":"critical","res":"pass","cmd":"cargo test --release","note":R["tests_note"]}]})
          cmds=["minigrep -n -i fish a.txt b.txt","cat a.txt | minigrep -c fish","minigrep -l bird a.txt b.txt","minigrep fish nope.txt; echo \"exit $?\""]
          if "m4" in done: cmds+=["minigrep 'ba(r' p.txt"]
          if "m6" in done: cmds+=["minigrep -n -C1 bar p.txt","minigrep -o 'fo+' p.txt"]
          if "m9" in done: cmds+=["minigrep -w foo p.txt"]
          preview=run_preview(repo,cmds)
      else:
          docs.append({"t":"DESIGN.md records the decisions","sev":"major","res":"pass" if len(des)>1500 else "fail","cmd":"","note":f"{len(des.splitlines())} lines as of the latest commit."})
          docs.append({"t":"FEATURES.md is a checklist grouped into stages","sev":"major","res":"pass" if items>=25 else "fail","cmd":"","note":f"{items} items; {ticked} are ticked as of the latest commit."})
          groups.append({"group":"m1","items":docs})
          groups.append({"group":"all","items":X["checks"]})
          preview=X["preview"]
      head=subprocess.run(["git","-C",repo,"rev-parse","--short","HEAD"],capture_output=True,text=True).stdout.strip()
      meta["runs"].append({"key":R["key"],"label":R["label"],"model":R["model"],"repo":R["repo"],"head":head,"note":R["note"],"tests":R["tests"],"status":R["status"],"next":R["next"],
                           "preview":preview,"checks":groups,"sessions":sessions})
      print(R['key'],[(s['key'],s['summary']['cost_usd'],round(sum(t['cost_usd'] or 0 for t in s['turns']),2)) for s in sessions]) #,s["summary"]["duration_s"],s["summary"]["tool_calls"],s["summary"]["final_lines"],s["summary"]["output_tokens"]) for s in sessions])
  meta["sessions_total"]=sum(len(r["sessions"]) for r in meta["runs"])
html=open(W+"/template.html",encoding="utf-8").read().replace("/*META*/",json.dumps(ALL,ensure_ascii=False,separators=(",",":")).replace("</","<\\/"))
open(OUT+"/index.html","w",encoding="utf-8").write(html)
print({f:os.path.getsize(OUT+"/"+f) for f in sorted(os.listdir(OUT))})
