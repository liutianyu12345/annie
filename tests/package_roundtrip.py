"""Validate Windows installer payloads without registering shortcuts or replacing an installed app."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Thread
from http.server import ThreadingHTTPServer

from mock_model_server import Handler

ROOT = Path(__file__).resolve().parents[1]
SEVEN = ROOT / "desktop/node_modules/7zip-bin/win/x64/7za.exe"

PROBE = r"""(async () => {
  const base = window.continuum.backendUrl;
  async function request(path, method='GET', body) {
    const r = await fetch(base+'/api/'+path, {method, headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if (!r.ok) throw new Error(path+' '+r.status);
    return r.json();
  }
  const phase = __PHASE__;
  if (phase === 'baseline') {
    for (const name of ['Alpha','Beta']) {
      const p = await request('projects','POST',{name,root_path:__DIR__+'/'+name});
      const t = await request('projects/'+p.id+'/threads','POST',{});
      await request('threads/'+t.id+'/messages','POST',{request_id:'check-'+name,content:'你好 '+name});
      for (let n=0; n<100; n++) {
        const result = await request('threads/'+t.id+'/messages');
        if (result.messages.length===2 && !state.sending && !state.activeTurn) break;
        await new Promise(resolve=>setTimeout(resolve,120));
      }
    }
    await request('settings','PUT',{send_key:'ctrl_enter'});
  }
  await loadProjects();
  switchView('chat');
  const projects = (await request('projects')).projects;
  const history = [];
  for (const p of projects) {
    for (const t of (await request('projects/'+p.id+'/threads')).threads) {
      const m = (await request('threads/'+t.id+'/messages')).messages;
      if (!m.length) continue;
      await selectProject(p.id,t.id);
      renderChat();
      history.push([p.id,p.name,t.id,m.map(x=>[x.id,x.role,x.content]),!!document.getElementById('msg-'+m[0].id)]);
    }
  }
  if (phase === 'rollback') {
    for (const p of projects) {
      const prefix = 'projects/'+p.id+'/';
      const thread = await request(prefix+'threads','POST',{});
      await request('threads/'+thread.id+'/messages','POST',{request_id:'again-'+p.name,content:'再次发送 '+p.name});
      await request(prefix+'memories','POST',{kind:'task',value:{title:'回退任务 '+p.name}});
      const run = await request(prefix+'reports','POST',{request_id:'weekly-'+p.name,
        start_date:'2026-12-21',end_date:'2026-12-28'});
      for (let i=0; i<150; i++) {
        const msgs = (await request('threads/'+thread.id+'/messages')).messages;
        const runs = (await request(prefix+'reports')).runs;
        if (runs.length!==1 || runs[0].id!==run.id || runs[0].project_id!==p.id) throw Error('report scope');
        if (runs[0].status==='succeeded' && msgs.length===2 && msgs[1].content) break;
        if (i===149) throw Error('rollback send/report: '+runs[0].status+' '+msgs.length);
        await new Promise(resolve=>setTimeout(resolve,150));
      }
    }
    for (const p of projects) {
      const prefix = 'projects/'+p.id+'/';
      const tasks = (await request(prefix+'memories')).items.filter(x=>x.kind==='task');
      const reports = (await request(prefix+'reports')).runs;
      if (!tasks.some(x=>x.value.title==='回退任务 '+p.name) ||
          tasks.some(x=>x.value.title.endsWith(p.name==='Alpha'?'Beta':'Alpha')) ||
          reports.length!==1 || reports[0].project_id!==p.id) throw Error('project isolation');
    }
  }
  if (phase === 'upgrade') {
    state.prefs.palette = 'teal';
    applyPrefs();
    persistPrefs();
  }
  const settings = await request('settings');
  return {version:settings.version, history, projects:projects.map(p=>[p.id,p.name,p.root_path]), send:settings.send_key,
    font:state.prefs.fontScale, theme:state.prefs.theme, palette:state.prefs.palette,
    external:performance.getEntriesByType('resource').filter(e=>/^https?:/.test(e.name) && !e.name.startsWith(base+'/')).length,
    local:location.protocol, ready:!!document.querySelector('#composer-input')};
})()"""


def run(stage, port, phase, exe, profile, model_port):
    result = stage / (phase + ".json")
    probe = PROBE.replace("__PHASE__", json.dumps(phase)).replace("__DIR__", json.dumps(stage.as_posix()))
    env = {k: v for k,v in os.environ.items() if k != 'ELECTRON_RUN_AS_NODE' and not k.startswith('CONTINUUM_')}
    env.update(PERSONAL_AGENT_DATA_DIR=str(stage / "library"),
               PERSONAL_AGENT_BASE_URL=f"http://127.0.0.1:{model_port}/v1",
               PERSONAL_AGENT_MODEL="stub-model", PERSONAL_AGENT_API_KEY="sk-stub-key",
               PERSONAL_AGENT_PORT=str(port), CONTINUUM_IGNORE_DOTENV="1",
               CONTINUUM_EVAL_JS=probe, CONTINUUM_EVAL_RESULT=str(result),
               CONTINUUM_SCREENSHOT=str(stage / (phase + ".png")), CONTINUUM_SCREENSHOT_DELAY="3000",
               CONTINUUM_EVAL_DELAY="700", NO_PROXY="localhost,127.0.0.1")
    with (stage / (phase+".log")).open("w") as log:
        subprocess.run([exe, f"--user-data-dir={profile}", "--disable-gpu", "--disable-background-networking",
                        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"],
                       cwd=exe.parent, env=env, stdout=log, stderr=log, check=True, timeout=150)
    if not result.exists():
        raise RuntimeError((stage / (phase+".log")).read_text(encoding="utf8", errors="replace")[-500:])
    data = json.loads(result.read_text(encoding="utf8"))
    assert data["ready"] and data["local"] == "file:" and data["external"] == 0, data
    assert data["send"] == "ctrl_enter" and data["font"] == 1.1 and data["theme"] == "dark", data
    assert {row[1] for row in data["history"]} == {"Alpha","Beta"}, data
    for _, name, _, messages, visible in data["history"]:
        assert visible and len(messages) == 2 and messages[0][2] == "你好 "+name and messages[1][2], data
    print(phase, "OK", flush=True)
    return data


def main(old, new):
    (ROOT / ".pytest_cache").mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=ROOT / ".pytest_cache", prefix="package-check-"))
    print(stage, flush=True)
    for name in ("Alpha","Beta","profile"):
        (stage / name).mkdir()
    profile = stage / "profile"
    prefs = profile / "preferences.json"
    prefs.write_text(json.dumps(dict(fontScale=1.1,theme="dark",followNew=False)),encoding="utf8")
    for label, installer in [("old",old),("new",new)]:
        subprocess.run([SEVEN,"x",Path(installer).resolve(),"-o"+str(stage / label),"-y"],
                       stdout=subprocess.DEVNULL, check=True)
        for file in ["ANNIE.exe","resources/app.asar","resources/backend/continuum-backend.exe",
                     "resources/backend/_internal/skills/weekly-report/SKILL.md"]:
            assert (stage / label / file).is_file(), file
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as mock:
        Thread(target=mock.serve_forever,daemon=True).start()
        try:
            for phase,label in [("baseline","old"),("upgrade","new"),("restart","new"),("rollback","old")]:
                data = run(stage,port,phase,stage / label / "ANNIE.exe",profile,mock.server_port)
                assert data["version"] == ("0.2.8" if label == "new" else "0.2.7"), data["version"]
                if phase == "baseline":
                    baseline = data
                else:
                    assert data["projects"] == baseline["projects"] and data["history"] == baseline["history"]
                    saved = json.loads(prefs.read_text(encoding="utf8"))
                    assert saved["followNew"] is False and saved["palette"] == "teal"
                    if phase != "rollback":
                        assert data["palette"] == "teal"
        finally:
            mock.shutdown()


if __name__ == "__main__":
    main(*sys.argv[1:])
