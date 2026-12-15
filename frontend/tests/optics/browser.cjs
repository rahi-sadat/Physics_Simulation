// SPDX-License-Identifier: AGPL-3.0-only
const assert = require('node:assert/strict');
const {chromium} = require(process.env.OPTICS_BROWSER_MODULE);
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try {
 const page=await browser.newPage({viewport:{width:1380,height:780}});
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto(process.env.OPTICS_URL || 'http://127.0.0.1:8765');
 await page.locator('#file').setInputFiles(process.env.OPTICS_SAMPLE || 'optics_images/5.png');
 await page.waitForFunction(()=>!document.querySelector('#kind').disabled,{},{timeout:180000});
 assert.equal(await page.locator('#kind').inputValue(),'convex_lens');
 const results=page.locator('#results');
 const original=await results.innerText();
 assert.match(original,/Magnification/);
 assert.match(original,/15 cm/);
 await page.screenshot({path:'evaluation/browser.png'});
 const values = page.locator('#inputs input');
 const initial=Number(await values.nth(0).inputValue());
 assert.ok(initial>0);
 await values.nth(0).fill(String(initial*2));
 await page.waitForFunction(old=>document.querySelector('#results').innerText!==old,original);
 const changed=await results.innerText();
 const evidence=JSON.parse(await page.locator('#evidence').textContent());
 const element=evidence.scene.elements[0];
 const rect=await page.locator('#canvas').boundingBox();
 const tipX=element.object_arrow.x;
 const tipY=element.y+element.slope*(tipX-element.x)+element.object_arrow.height;
 const x=rect.x+rect.width*tipX/evidence.scene.width;
 const y=rect.y+rect.height*tipY/evidence.scene.height;
 await page.mouse.move(x,y); await page.mouse.down(); await page.mouse.move(x+24,y-7,{steps:8}); await page.mouse.up();
 await page.waitForFunction(old=>document.querySelector('#results').innerText!==old,changed);
 await page.locator('#reset').click();
 await page.waitForFunction(old=>document.querySelector('#results').innerText===old,original);
 assert.deepEqual(errors,[]);
 console.log('Real upload, focal edit, pointer drag and reset passed\n'+original);
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
