const { chromium } = require('../../frontend/node_modules/playwright');
const path = require('path');
const fs = require('fs');

(async () => {
  const browser = await chromium.launch({channel:'msedge',headless:true,args:['--disable-gpu','--renderer-process-limit=1']});
  const page = await browser.newPage({viewport:{width:1440,height:1000},deviceScaleFactor:1});
  const errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.goto('file:///'+path.join(__dirname,'report.html').replaceAll('\\','/'));
  await page.locator('img.chart').waitFor({state:'visible'});
  const top=await page.evaluate(()=>({title:document.title,brokenImages:[...document.images].filter(x=>!x.complete||!x.naturalWidth).length,cases:document.querySelectorAll('details[id^="case-"]').length,overflow:document.documentElement.scrollWidth>innerWidth}));
  await page.screenshot({path:path.join(__dirname,'report-desktop.png')});
  await page.locator('#case-05 summary').click();
  await page.locator('#case-05').scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(__dirname,'report-evidence.png')});
  await page.setViewportSize({width:390,height:844});
  await page.evaluate(()=>window.scrollTo(0,0));
  await page.screenshot({path:path.join(__dirname,'report-mobile.png')});
  const mobile=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth}));
  await browser.close();
  const result={desktop:top,mobile,pageErrors:errors};
  fs.writeFileSync(path.join(__dirname,'report-qa.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
  if(top.brokenImages||top.cases!==20||top.overflow||mobile.overflow||errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1});
