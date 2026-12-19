"""Offline responsive, keyboard and Python/JavaScript parity tests."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import os,re,shlex,subprocess,sys
import scenarios as s,comparison,trial_report
root=Path(__file__).resolve().parent
live=comparison.report()["live_checkout"]
# Verification must not overwrite the source package's supplied screenshots.
capture_dir=os.getenv("GH_SCREENSHOT_DIR")
if capture_dir:
    capture_dir=Path(capture_dir).resolve()
    capture_dir.mkdir(parents=True,exist_ok=True)
def capture(target,filename,**kwargs):
    if capture_dir:
        target.screenshot(path=str(capture_dir/filename),**kwargs)
with sync_playwright() as api:
    b=api.chromium.launch(executable_path=os.getenv("CHROME_BIN"),args=["--disable-gpu"])
    for name,width,height in [('desktop',1360,950),('phone',390,844),('small',320,720),('tablet',768,1024)]:
        p=b.new_page(viewport={"width":width,"height":height},offline=True)
        issues=[]
        p.on("pageerror",lambda e:issues.append(str(e)))
        p.on("request",lambda r:issues.append(r.url) if not r.url.startswith("file:") else None)
        p.goto((root/"Unanimous.html").as_uri())
        def fit():
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"),(name,p.evaluate("document.documentElement.scrollWidth"))
            assert not issues,issues
            assert p.evaluate("""Array.from(document.querySelectorAll('[aria-controls]')).every(x=>x.getAttribute('aria-controls').split(' ').every(id=>document.getElementById(id)))""")
        def focus_ring():
            p.evaluate("document.activeElement.scrollIntoView({block:'center'})")
            assert p.evaluate("""() => {const x=document.activeElement,s=getComputedStyle(x),r=x.getBoundingClientRect();
            return x.matches(':focus-visible') && s.outlineStyle!=='none' && parseFloat(s.outlineWidth)>=2 &&
            r.top>=0 && r.bottom<=innerHeight && r.left>=0 && r.right<=innerWidth}"""),(name,p.evaluate("document.activeElement.outerHTML.slice(0,160)"))
        fit()
        assert p.locator("#headline").inner_text()=="Requirement mismatch"
        assert "Try four examples with fictional data, right in your browser." in p.locator(".intro").inner_text()
        assert not any(ch in p.locator(".intro").inner_text() for ch in (";","—","–"))
        assert p.evaluate("""() => {
            const ids=[...document.querySelectorAll('[id]')].map(n=>n.id);
            return ids.length===new Set(ids).size &&
                [...document.querySelectorAll('a[href^="#"]')].every(n=>document.getElementById(n.hash.slice(1))) &&
                [...document.querySelectorAll('input,select')].every(n=>n.labels&&n.labels.length>0);
        }""")
        assert p.locator("#suite-count").inner_text()=="6 / 6"
        assert p.locator("#domain-count").inner_text()=="53 / 56"
        assert p.locator("#result-table .focus").count()==3
        if name=="desktop":
            capture(p,"desktop.png",full_page=True)
            for k in s.META:
                for variant in s.VARIANTS:
                    for policy in s.POLICIES:
                        actual=p.evaluate("([key,v,policy])=>assess(key,v,policy)",[k,variant,policy])
                        assert actual==s.assess(k,variant,policy),(k,variant,policy)
            for args in (["bad","fixed","current"],["permissions","bad","current"],["permissions","fixed","bad"],["__proto__","fixed","current"]):
                assert p.evaluate("""args=>{try{assess(...args);return false}catch(e){return e.message==="Unknown scenario, version or policy"}}""",args)
            for conflict in (s.r(s.event("A",1000),s.event("A",2000,"payments")),
                             s.r(s.event("A",1000),s.event("A",1000,"payments",status="voided"))):
                for ordering in (conflict["events"],list(reversed(conflict["events"]))):
                    payload={**conflict,"events":ordering}
                    for v in s.VARIANTS:
                        assert p.evaluate("""([x,v])=>{try{implementation("reporting",x,v);return false}catch(e){return e.message.includes("Conflicting refund records")}}""",[payload,v])
                    for policy in s.POLICIES:
                        assert p.evaluate("""([x,p])=>{try{ruleValue("reporting",x,p);return false}catch(e){return e.message.includes("Conflicting refund records")}}""",[payload,policy])
        p.locator("body").click(position={"x":2,"y":2})
        for href in ["#recording","#check","#approvals","#trial"]:
            p.keyboard.press("Tab");focus_ring()
            assert p.evaluate("document.activeElement.getAttribute('href')")==href
        for i,k in enumerate(s.META):
            p.keyboard.press("Tab")
            assert p.evaluate("document.activeElement.dataset.scenario")==k
            p.keyboard.press("Enter");focus_ring()
            assert p.locator(f'[data-scenario="{k}"]').get_attribute("aria-pressed")=="true"
            assert p.inner_text("#scenario-title")==s.META[k]["question"]
            assert p.locator("#history li").count()==4
            rows=s.assess(k,"current","current")
            assert p.inner_text("#domain-count")==f"{sum(r['passed'] for r in rows)} / {len(rows)}"
            fit()
        # Select each case and every combination via the real controls.
        for k in s.META:
            p.locator(f'[data-scenario="{k}"]').click()
            for policy in s.POLICIES:
                p.select_option("#policy",policy)
                assert s.META[k]["rules"][policy] == p.inner_text("#ruleNote")
                for variant in s.VARIANTS:
                    p.select_option("#code",variant)
                    p.locator("#run").click()
                    rows=s.assess(k,variant,policy);good=sum(r["passed"] for r in rows);old=[r for r in rows if r["existing"]]
                    assert p.inner_text("#domain-count")==f"{good} / {len(rows)}"
                    assert p.inner_text("#suite-count")==f"{sum(r['passed'] for r in old)} / {len(old)}"
                    assert (p.inner_text("#headline")=="All checked cases pass")==(good==len(rows))
                    expected=[[r["label"],s.fmt(k,r["actual"]),s.fmt(k,r["expected"]),"Pass" if r["passed"] else "Fail"] for r in rows if r["show"]]
                    actual=[row.locator("td").all_text_contents() for row in p.locator("#rows tr").all()]
                    assert actual==expected,(k,variant,policy,expected,actual)
                    assert p.locator("#expected-exit").text_content()==f"Expected exit code {int(good!=len(rows))}."
                    fit()
            p.select_option("#policy","current");p.select_option("#code","fixed")
            assert p.inner_text("#headline")=="All checked cases pass"
            p.select_option("#policy","reworded")
            assert p.inner_text("#headline")=="All checked cases pass"
            p.locator("#runner summary").first.click();fit()
            assert p.locator("#code-text").is_visible()
            p.locator("#runner summary").first.click()
            p.locator("#runner summary").last.click();fit()
            cmd=shlex.split(p.locator("#command").text_content())
            assert cmd[:3]==["python3","-B","scenarios.py"]
            if name=="desktop":
                proc=subprocess.run([sys.executable,*cmd[1:]],cwd=root,capture_output=True,text=True)
                assert proc.returncode==0 and proc.stdout.startswith("PASS")
            p.locator("#runner summary").last.click()
        # Reset permissions, then prove withdrawal does not alter code results.
        p.locator('[data-scenario="permissions"]').click()
        baseline=p.locator("#runner").inner_text()
        p.locator('#withdraw').focus();p.keyboard.press("Space")
        assert "0 approvals" in p.inner_text("#count")
        assert "0 independent test runs" in p.inner_text("#sourcecount")
        assert p.locator("#runner").inner_text()==baseline
        p.locator('#control').focus();p.keyboard.press("Space")
        assert "0 approvals backed, 1 hold backed" in p.inner_text("#count")
        assert "1 independent test run cited" in p.inner_text("#sourcecount")
        p.locator("#people button").last.click();assert "AC-T02" in p.inner_text("#chain")
        assert "AC-T01" not in p.inner_text("#chain");assert "held release" in p.inner_text("#chain")
        assert p.locator("#runner").inner_text()==baseline
        p.click("#withdraw")
        assert "6 approvals backed, 1 hold backed" in p.inner_text("#count")
        assert "2 independent test runs cited" in p.inner_text("#sourcecount")
        p.locator("#people button").first.focus();p.keyboard.press("Space");focus_ring()
        assert "AC-T01" in p.inner_text("#chain")
        # Removing the selected independent path must leave a valid reviewer selection.
        p.locator("#people button").last.click()
        p.locator("#control").uncheck()
        assert p.locator("#people button").count()==6
        assert p.locator("#people button[aria-pressed=true]").count()==1
        assert "6 approvals backed" == p.inner_text("#count")
        assert "1 independent test run cited" == p.inner_text("#sourcecount")
        assert "AC-T01" in p.inner_text("#chain")
        assert p.locator("#runner").inner_text()==baseline
        if name=="phone":capture(p,"phone.png",full_page=True)
        # Original actual model recording and comparison still accessible.
        assert trial_report.overview(live) in p.locator("#trial").inner_text()
        assert trial_report.interpretation(live).replace("right; linked retrieval alone","right. Linked retrieval alone") in p.locator("#trial").inner_text()
        assert p.locator("#trial table").first.locator("tbody tr").count()==4
        p.locator("#trial summary").click()
        assert p.locator("#trial table").last.locator("tbody tr").count()==10
        fit()
        p.locator("#trial summary").click()
        p.locator('nav a[href="#recording"]').focus();p.keyboard.press("Enter")
        assert p.evaluate("document.activeElement.id")=="recording"
        # Keyboard replay changes only the simulated policy, never the Git commit.
        commit=p.locator(".git-id").first.inner_text()
        assert "f97df240b813" in commit
        assert p.locator("#git-original-panel").is_visible()
        assert "12/12" in p.inner_text("#git-original-panel") and "58/58" in p.inner_text("#git-original-panel")
        p.keyboard.press("Tab");focus_ring()
        assert p.evaluate("document.activeElement.id")=="git-original"
        p.keyboard.press("Tab");focus_ring()
        assert p.evaluate("document.activeElement.id")=="git-changed"
        p.keyboard.press("Space")
        assert p.locator("#git-changed").get_attribute("aria-pressed")=="true"
        assert p.locator("#git-changed-panel").is_visible() and not p.locator("#git-original-panel").is_visible()
        assert "HOLD: old test result rejected" in p.inner_text("#git-state")
        assert "11/12" in p.inner_text("#git-state") and "cache_count(None, True)" in p.inner_text("#git-state")
        assert p.locator(".git-id").first.inner_text()==commit
        fit()
        p.keyboard.press("Shift+Tab");p.keyboard.press("Space");focus_ring()
        assert p.locator("#git-original-panel").is_visible()
        assert p.locator("#git-original").get_attribute("aria-pressed")=="true"
        p.keyboard.press("Tab");p.keyboard.press("Tab");focus_ring()
        assert p.locator("#git-review summary").evaluate("el=>el===document.activeElement")
        p.keyboard.press("Enter");fit()
        assert "python3 -B base/examples/replay_patch.py --json" in p.locator("#git-review pre").inner_text()
        p.keyboard.press("Enter")
        for i,decision in enumerate(p.locator(".decision").all()):
            p.keyboard.press("Tab");focus_ring()
            assert decision.locator("summary").evaluate("el=>el===document.activeElement")
            p.keyboard.press("Enter");assert decision.locator("li").count()==3
            p.keyboard.press("Tab");focus_ring()
            swap=decision.locator(".swap")
            assert swap.evaluate("el=>el===document.activeElement")
            for state in (False,True,False):
                if (swap.get_attribute("aria-pressed")=="true")!=state:p.keyboard.press("Space")
                focus_ring()
                assert swap.get_attribute("aria-pressed")==str(state).lower()
                assert ("Hold:" if state else "Pass:") in decision.inner_text()
                if state:assert ("Observed zero","East of UTC","Late correction")[i] in decision.inner_text()
                fit()
        assert "H00818" in p.inner_text("#recording")
        if name=="desktop":capture(p.locator("#recording"),"recording.png")
        p.goto((root/"index.html").as_uri())
        assert p.locator("#recording a").count()==3
        for link in p.locator("#recording a").all():assert (root/link.get_attribute("href")).is_file()
        # First skip/jump link and keyboard traversal reach controls.
        # Replay is the first introductory control, and Checks is the second.
        p.keyboard.press("Tab");p.keyboard.press("Enter")
        assert p.evaluate("document.activeElement.id")=="recording"
        assert p.locator("#git-original-panel").is_visible()
        p.locator("#git-changed").click()
        assert p.locator("#git-changed-panel").is_visible()
        p.locator("a.replay-entry").click()
        assert p.locator("#git-original-panel").is_visible()
        p.locator('nav a[href="#check"]').focus();p.keyboard.press("Enter")
        assert p.evaluate("document.activeElement.id")=="check"
        for target in ["policy","code","run"]:
            p.keyboard.press("Tab");focus_ring()
            assert p.evaluate("document.activeElement.id")==target
        p.keyboard.press("Enter")
        assert p.inner_text("#domain-count")=="53 / 56"
        fit();print(name,"PASS",flush=True)
        p.close()
    # The frozen linked reports should open cleanly at desktop and mobile widths.
    for width,height in ((1360,950),(390,844)):
        p=b.new_page(viewport={"width":width,"height":height},offline=True)
        issues=[]
        p.on("pageerror",lambda e:issues.append(str(e)))
        p.on("request",lambda r:issues.append(r.url) if not r.url.startswith("file:") else None)
        for file in ("index.html","workflow.html","replay.html","comparison.html"):
            p.goto((root/"base"/file).as_uri(),wait_until="load")
            assert not issues,(file,issues)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"),(width,file)
        p.close()
    print("Frozen linked pages PASS at desktop and phone widths",flush=True)
    b.close()
