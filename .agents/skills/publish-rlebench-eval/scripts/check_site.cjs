// Browser acceptance for the task02 multi-subtask review schema.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs = require('node:fs');
const path = require('node:path');
(async () => {
  const [urlArg, receipt] = process.argv.slice(2);
  if (!urlArg || !receipt) throw Error('Usage: check_site.cjs URL RECEIPT.json');
  const url = urlArg.replace(/\/?$/, '/');
  const prefix = process.env.DATASET_RESOLVE_PREFIX;
  const localDataset = process.env.LOCAL_DATASET_URL;
  const browser = await chromium.launch({headless:true, ...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {}), args:['--no-sandbox']});
  const page = await browser.newPage({viewport:{width:1440,height:1000}});
  page.setDefaultTimeout(90000);
  const errors = [], checked = [], seen = new Set();
  page.on('pageerror', e => errors.push(e.message));
  const response = await page.request.get(url+'data.json');
  if (!response.ok()) throw Error('Missing data.json');
  const data = await response.json();
  await page.goto(url, {waitUntil:'domcontentloaded',timeout:90000});
  await page.waitForSelector('[data-id]');
  if (await page.locator('[data-id]').count() !== data.episodes.length) errors.push('Episode selector count');
  if (!(await page.title()).includes(`Kinex(v${data.kinex_version})`)) errors.push('Version label');
  for (const e of data.episodes) {
    await page.locator(`[data-id="${e.id}"]`).click();
    await page.waitForFunction(() => {const v=document.querySelector('video');return v&&v.readyState>=2&&v.duration>0;});
    const video = await page.evaluate(async()=>{
      const v=document.querySelector('video');await v.play();
      await new Promise(resolve=>v.addEventListener('timeupdate',resolve,{once:true}));v.pause();
      await new Promise(resolve=>{v.addEventListener('seeked',resolve,{once:true});v.currentTime=v.duration/2;});
      return {width:v.videoWidth,height:v.videoHeight,duration:v.duration,error:v.error?.code??null};
    });
    if (video.width!==1536||video.height!==896||video.error) errors.push('Video '+e.id);
    if (e.execution?.status==='interrupted' && !(await page.locator('#detail').innerText()).includes('中断')) errors.push('Missing interruption label');
    const links = [...Object.values(e.links).flat(),...(e.resources||[]).map(r=>r.file)];
    async function checkLink(link) {
      let target = new URL(link,url).href;
      if (prefix&&localDataset&&target.startsWith(prefix)) target=target.replace(prefix,localDataset);
      if (seen.has(target)) return;
      seen.add(target);
      const r=await page.request.head(target,{timeout:90000});
      if(!r.ok()) errors.push('Link '+link+' '+r.status());
    }
    if(e.resources?.length){await page.selectOption('#resource',e.resources[0].file);await page.waitForFunction(()=>document.querySelector('#resource-content').textContent!=='选择文件查看内容。');}
    for(let start=0;start<links.length;start+=6)await Promise.all(links.slice(start,start+6).map(checkLink));
    let gallery = new URL(e.links.images,url).href;
    if(prefix&&localDataset&&gallery.startsWith(prefix))gallery=gallery.replace(prefix,localDataset);
    const tab=await browser.newPage();await tab.goto(gallery,{waitUntil:'domcontentloaded',timeout:90000});
    const imgs=await tab.locator('img').count();
    if(imgs){await tab.locator('img').first().scrollIntoViewIfNeeded();await tab.waitForFunction(()=>document.images[0].complete&&document.images[0].naturalWidth>0);}
    await tab.close();
    checked.push({id:e.id,video,images:imgs});console.log('checked',e.id);
  }
  const interrupted=data.episodes.find(e=>e.execution?.status==='interrupted')||data.episodes[0];
  await page.locator(`[data-id="${interrupted.id}"]`).click();
  await page.waitForFunction(()=>document.querySelector('video')?.readyState>=2);
  const base=receipt.replace(/\.json$/,'');
  await page.screenshot({path:base+'-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:base+'-mobile.png',fullPage:true});
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))errors.push('Mobile overflow');
  await browser.close();
  fs.mkdirSync(path.dirname(receipt),{recursive:true});fs.writeFileSync(receipt,JSON.stringify({passed:!errors.length,url,checked_at:new Date().toISOString(),episodes:checked,links:seen.size,errors},null,2));
  console.log(JSON.stringify({passed:!errors.length,episodes:checked.length,links:seen.size,errors}));
  if(errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1);});
