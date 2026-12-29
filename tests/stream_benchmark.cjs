const {app, BrowserWindow} = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const folder = process.argv[2];
app.setPath('userData',fs.mkdtempSync(path.join(folder,'bench-profile-')));
app.disableHardwareAcceleration();
for (const flag of ['disable-renderer-backgrounding','disable-background-timer-throttling','disable-backgrounding-occluded-windows','disable-frame-rate-limit']) app.commandLine.appendSwitch(flag);
app.whenReady().then(async()=>{
  const win=new BrowserWindow({show:false,width:1280,height:860,webPreferences:{backgroundThrottling:false,contextIsolation:true,nodeIntegration:false}});
  const evalPage = code=>win.webContents.executeJavaScript(code);
  const samples = {};
  for (const v of ['old','new']) {
    await win.loadFile(path.join(folder,v,'index.html'),{hash:'benchmark'});
    const check = await evalPage('new Promise(resolve=>{const timer=setInterval(()=>{if(document.body.dataset.check){clearInterval(timer);resolve(document.body.dataset.check)}},30)})');
    if (check !== 'passed') throw new Error(check);
    samples[v] = {};
    for (const method of ['measureTurn', 'measureFrames']) {
      for (let i = 0; i < 3; i++) await evalPage(method + '()');
      const times = [];
      for (let i = 0; i < 5; i++) times.push(await evalPage(method + '()'));
      samples[v][method] = times;
      console.log(v, method, times);
    }
    await win.loadURL('about:blank');
  }
  fs.writeFileSync(path.join(folder,'metrics.json'),JSON.stringify(samples));
  win.destroy();
  app.quit();
}).catch(err=>{console.error(err);app.exit(1)});
