"""Drive the real Reclaim window on test data and save WebKit snapshots.
usage: xvfb-run -a -s "-screen 0 1400x960x24" /usr/bin/python3 scripts/screenshots.py OUTDIR
Runs in test mode on testdata/main; run scripts/reset_testdata.sh first."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["GDK_BACKEND"] = "x11"
from reclaim import app as A  # noqa: E402

OUT = sys.argv[1]
HOME = os.path.join(ROOT, "testdata", "main")
os.makedirs(OUT, exist_ok=True)

# (name, js to run, wait ms before the shot)
STEPS = [
    ("clean-home", "1", 9000),
    ("clean-browsers", "R.go('clean',{cat:'Browser & app caches'})", 1500),
    ("clean-privacy", "R.go('clean',{cat:'Privacy'}); setTimeout(()=>{const r=document.querySelector('#cv-list .li'); r&&r.click();},300)", 1600),
    ("confirm-privacy", "R.state.selected.add('browser-cookies:chrome'); R.state.selected.add('browser-history:firefox'); R.pages.clean.confirmClean(R.state.scan.items.filter(i=>i.category==='Privacy' && R.state.selected.has(i.id)))", 1200),
    ("files-similar", "document.querySelector('.scrim')&&document.querySelector('.scrim').remove(); R.go('files',{tab:'similar'}); R.pages.similar.start()", 4000),
    ("files-clutter", "R.go('files',{tab:'clutter'})", 2500),
    ("files-clutter-links", "R.pages.clutter.kind='broken_links'; R.pages.clutter.show()", 800),
    ("apps", "R.go('apps')", 6000),
    ("apps-appimage", "R.pages.apps.kind='appimage'; R.pages.apps.draw()", 800),
    ("apps-apt", "R.pages.apps.kind='apt'; R.pages.apps.draw()", 800),
    ("apps-startup", "R.pages.apps.kind='all'; R.go('apps',{tab:'startup'})", 2000),
    ("settings", "R.go('settings'); setTimeout(()=>{const s=document.querySelector('.scroll'); s.scrollTop=s.scrollHeight;},200)", 1200),
    ("palette", "R.go('clean'); R.palette(); const i=document.querySelector('.palette input'); i.value='similar'; i.dispatchEvent(new Event('input'))", 1200),
]


def main():
    app = A.Adw.Application(application_id="io.github.reclaim.Shoot")
    state = {"i": 0}

    def on_activate(a):
        w = A.Window(a, HOME, True)
        w.present()
        wv = w.webview

        def errors_then(next_fn):
            def got(obj, res):
                try:
                    v = obj.evaluate_javascript_finish(res)
                    errs = v.to_string()
                    if errs and errs != "[]":
                        print("JS errors:", errs)
                except Exception as e:
                    print("eval error", e)
                next_fn()
            wv.evaluate_javascript("JSON.stringify(window.__errs)", -1, None, None, None, got)

        def shoot():
            name, _js, _wait = STEPS[state["i"]]

            def done(obj, res):
                try:
                    tex = obj.get_snapshot_finish(res)
                    tex.save_to_png(os.path.join(OUT, name + ".png"))
                    print("saved", name)
                except Exception as e:
                    print("snapshot failed", name, e)
                state["i"] += 1
                errors_then(step)
            wv.get_snapshot(A.WebKit.SnapshotRegion.VISIBLE, A.WebKit.SnapshotOptions.NONE, None, done)
            return False

        def step():
            if state["i"] >= len(STEPS):
                a.quit()
                return False
            name, js, wait = STEPS[state["i"]]
            wv.evaluate_javascript(f"try{{ {js} }}catch(e){{window.__errs.push('step {name}: '+e.message)}}", -1, None, None, None, None, None)
            A.GLib.timeout_add(wait, shoot)
            return False

        A.GLib.timeout_add(1500, step)

    app.connect("activate", on_activate)
    app.run([])


main()
