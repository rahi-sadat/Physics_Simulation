const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');
const project = path.resolve(__dirname,'../..');
const r = createRequire(path.join(project,'frontend/package.json'));
const esbuild = r('esbuild');
const {chromium} = r('@playwright/test');
(async()=>{
 const build = await esbuild.build({entryPoints:[path.join(__dirname,'render_trace.ts')],bundle:true,write:false,platform:'browser',format:'iife',globalName:'ReportTrace',logLevel:'silent',loader:{'.css':'empty'}});
 const browser = await chromium.launch({channel:'msedge',headless:true});
 try {
   const page = await browser.newPage({viewport:{width:1280,height:850},deviceScaleFactor:1});
   await page.setContent('<!doctype html><html><head><meta charset="UTF-8"></head><body></body></html>');
   await page.addScriptTag({content:build.outputFiles[0].text});
   const data = JSON.parse(fs.readFileSync(path.join(__dirname,'analysis.json'),'utf8'));
   const result = await page.evaluate(async d=>await ReportTrace.inspect(d),data);
   for(const [name,url] of Object.entries(result.images)) fs.writeFileSync(path.join(__dirname,name+'.png'),Buffer.from(url.split(',')[1],'base64'));
   delete result.images;
   await page.screenshot({path:path.join(__dirname,'interactive_view.png'),fullPage:true});
   await page.locator('#mass').fill('10');
   await page.locator('#mass').dispatchEvent('input');
   const changedMass=await page.locator('#normal').innerText();
   await page.locator('#reset').click();
   await page.locator('#friction').fill('0.2');
   await page.locator('#friction').dispatchEvent('input');
   const changedFriction=await page.locator('#acceleration').innerText();
   await page.locator('#reset').click();
   await page.locator('#play').click();
   await page.waitForTimeout(220);
   const playTime=await page.locator('#timestamp').innerText();
   await page.locator('#play').click();
   await page.locator('#reset').click();
   const resetTime=await page.locator('#timestamp').innerText();
   result.interactionChecks={changedMass,changedFriction,playTime,resetTime};
   if(!changedMass.includes('84.96')||!changedFriction.includes('3.206')||playTime==='0.00 s'||resetTime!=='0.00 s')throw new Error('Unexpected interaction results '+JSON.stringify(result.interactionChecks));
   fs.writeFileSync(path.join(__dirname,'render_results.json'),JSON.stringify(result,null,2));
   console.log(JSON.stringify({...result,states:result.states.length},null,2));
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
