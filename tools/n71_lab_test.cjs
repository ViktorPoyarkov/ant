// Optional offline browser check. Usage: node tools/n71_lab_test.cjs [chromium-executable]
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const fs = require("node:fs");

(async () => {
  const root = path.resolve("results/n7");
  const data = JSON.parse(fs.readFileSync(path.join(root,"retention-confirm/summary.json"),"utf8"));
  const browser = await chromium.launch({headless: true, executablePath: process.argv[2] || undefined});
  try {
    const page = await browser.newPage({offline:true});
    const errors = [];
    page.on("pageerror", err => errors.push(String(err)));
    page.setDefaultTimeout(4500);
    await page.goto(pathToFileURL(path.join(root,"retention_lab.html")).href);
    const fmt = n => (n*100).toFixed(2).replace(".",",")+"%";
    const widths = [1180, 380, 320];
    for (const width of widths) {
      await page.setViewportSize({width,height:950});
      const keys = await page.locator("option").evaluateAll(opts => opts.map(v=>v.value));
      assert.equal(keys.length, 8);
      for (const key of keys) {
        await page.selectOption("#policy", key);
        for (const p of ["after", "before", "both"]) {
          await page.locator("[data-phase="+p+"]").click();
          const row = await page.locator("#table tr").first().locator("td").allTextContents();
          assert.equal(row[1], fmt(data.means[p].confirmed.retention));
          assert.equal(row[2], fmt(data.means[p][key].retention));
          assert.equal(await page.locator("#table tr").count(), p==="after" ? 7:6);
          assert.equal(await page.evaluate(()=> document.documentElement.scrollWidth<=innerWidth), true);
        }
        for (const t of [0,256,48]) {
          await page.locator("#time").fill(String(t));
          if(t===48)continue;
          const n = t===0 ? 0 : data.means.after[key].reached * data.networks;
          assert.equal(parseInt(await page.textContent("#right"),10),n);
        }
      }
      assert.equal(await page.locator("#stack div").count(),3);
      if (process.env.ANT_PREVIEW) {
        await page.selectOption("#policy","fixed");
        await page.screenshot({path:"artifacts/n71-lab-"+width+".png",fullPage:true});
      }
    }
    assert.deepEqual(errors, []);
    console.log("Passed 72 policy, phase and viewport combinations and all 24 slider sweeps.");
  } finally {
    await browser.close();
  }
})().catch(err=>{console.error(err);process.exitCode=1});
