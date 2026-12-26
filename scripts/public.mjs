import assert from "node:assert/strict";
import {chromium} from "playwright";
import {readFile, mkdir} from "node:fs/promises";

const base=process.argv[2]||"http://127.0.0.1:8311/runfettle/";
const out=process.env.RUNFETTLE_BROWSER_OUTPUT||"artifacts/public";
const demoOnly=process.argv.includes("--demo-only");
const axe=await readFile(new URL("../node_modules/axe-core/axe.min.js",import.meta.url),"utf8");
const browser=await chromium.launch();
const errors=[];
async function audit(page, name) {
  await page.addScriptTag({content:axe});
  const problems=await page.evaluate(async()=> (await window.axe.run({runOnly:{type:"tag",values:["wcag2a","wcag2aa","wcag21a","wcag21aa"]}})).violations.map(x=>[x.id,x.nodes.map(n=>n.target)]));
  assert.deepEqual(problems,[],name);
}
try{
  await mkdir(out,{recursive:true});
  const page=await browser.newPage({baseURL:base,reducedMotion:"reduce",bypassCSP:true});
  page.setDefaultTimeout(8000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("response",r=>{if(r.status()>=400)errors.push(r.url()+" "+r.status())});
  const click=async name=>page.getByRole("button",{name,exact:typeof name==="string"}).click();
  const visible=async text=>page.getByText(text,{exact:typeof text==="string"}).first().waitFor();
  const widths=[375,768,1024,1440,1920];
  const times=[];
  for(const width of widths){
    await page.setViewportSize({width,height:width<600?844:960});
    for(const route of demoOnly?["./"]:["./","docs/","install/","demo/"]){
      const response=await page.goto(route);
      assert.ok(response.ok());
      if(demoOnly||route==="demo/")await visible("Simulate approval");
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width,route+" overflow");
      await audit(page,route);
      await page.screenshot({path:out+"/"+(route==="./"?(demoOnly?"demo":"home"):route.slice(0,-1))+"-"+width+".png"});
    }
    await page.reload();
    await visible("Simulate approval");
    await click("Simulate approval");
    await visible(/Simulated approval/);
    await click("Reset demo");
    await click("Simulate rejection");
    await visible(/Simulated rejection/);
    await click("Reset demo");
    await click("Replay from start");
    await visible(/1 .*enqueued/);
    await click("Next");
    await click("Previous");
    await click("prediction");
    await visible(/"model_label"/);
    await click("evidence");
    await visible(/"TCK-304"/);
    const start=performance.now();
    await click(/Interrupted delivery/);
    await visible("Recovered receipt");
    times.push(Math.round(performance.now()-start));
    await click("effect receipt");
    await visible(/"changed": true/);
    await click(/attempt .*recovered/);
    await click(/Invoice extraction/);
    await visible(/126050/);
    await click(/Stock investigation/);
    await visible(/Physical count/);
    await click(/Missing document/);
    await visible(/rejected the object/);
    await click(/Recommendation only/);
    assert.equal(await page.getByText("Simulate approval").count(),0);
    await page.getByLabel("Agent",{exact:false}).first().selectOption("ticket");
    await page.locator("#version").selectOption("2");
    await page.locator("#state").selectOption("waiting");
    assert.equal(await page.locator("#list button").count(),1);
    await page.locator("#version").selectOption("1");
    await visible(/No matching runs/);
    await click("Reset demo");
    await click("Compare versions");
    await visible(/deployment comparison/);
    await audit(page,"Comparison");
    await click("Back to runs");
    await page.getByRole("button",{name:/Invoice extraction/}).focus();
    await page.keyboard.press("Enter");
    await visible(/126050/);
    await click("Reset demo");
    await visible("Simulate approval");
  }
  const normal=await browser.newPage({baseURL:base});
  normal.on("pageerror",e=>errors.push(e.message));
  await normal.goto("./");
  if(!demoOnly) {
    await normal.getByRole("link",{name:"Install",exact:true}).click();
    await normal.getByRole("heading",{name:"Install Runfettle 1.0.0"}).waitFor();
    await normal.getByRole("link",{name:"Overview"}).click();
    await normal.getByRole("link",{name:"Try Demo"}).click();
  }
  await normal.getByRole("button",{name:"Simulate approval"}).click();
  await normal.getByText(/Simulated approval/).waitFor();
  assert.deepEqual(errors,[]);
  console.log("Five viewport and interaction passes. Recovery selection ms including automation:",times);
} finally {await browser.close()}
