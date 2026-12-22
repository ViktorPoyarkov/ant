// Optional offline UI test, node tools/n72_lab_test.cjs [path-to-chromium].
const {chromium}=require("playwright");
const {pathToFileURL}=require("node:url");
const path=require("node:path");
const assert=require("node:assert/strict");
const data=require("../results/n7/separation-confirm/summary.json");
(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:process.argv[2]||undefined});
  try{
    const p=await browser.newPage({offline:true});
    const errors=[];
    p.on("pageerror",e=>errors.push(e.message));
    await p.goto(pathToFileURL(path.resolve("results/n7/separation_lab.html")).href);
    let count=0;
    for(const width of [1180,380,320]){
      await p.setViewportSize({width,height:940});
      const out=await p.evaluate(()=>{
        const list=[];
        const el=id=>document.getElementById(id);
        const set=(k,x)=>{el(k).value=x;el(k).dispatchEvent(new Event("change"))};
        for(const c of [...el("scenario").options].map(o=>o.value)){
          set("scenario",c);
          for(const m of [...el("memory").options].map(o=>o.value)){
            set("memory",m);
            for(const s of ["natural","stress"]){
              set("stream",s);
              for(const f of ["0","1","5","10"]){
                set("fee",f);
                const row=el("policies").querySelector('[data-current="true"]');
                list.push([c,m,s,f,row.cells[2].textContent,row.cells[3].textContent,
                   document.documentElement.scrollWidth<=innerWidth,
                   !/NaN|undefined/.test(el("details").textContent+el("metrics").textContent)]);
              }
            }
          }
        }
        return list;
      });
      for(const [c,m,s,f,a,b,fits,clean] of out){
        for(const [key,v] of [["sign",a],["threshold",b]]){
          const col=s+"_"+key+"_"+(f==="0"?"cost":"fee"+f);
          assert.equal(v,data.means[c][m][col].toFixed(4).replace(".",","));
        }
        assert.ok(fits&&clean,[width,c,m,s,f,fits,clean].join("/")); count++;
      }
      await p.selectOption("#scenario","swap");
      await p.selectOption("#stream","natural");
      await p.selectOption("#fee","0");
      for(const i of [0,256,48]){
        await p.locator("#time").fill(String(i));
        assert.equal(await p.textContent("#counter"),i+" / 256");
      }
      if(process.env.ANT_PREVIEW)await p.screenshot({path:"artifacts/n72-lab-"+width+".png",fullPage:true});
    }
    assert.deepEqual(errors,[]);
    assert.equal(count,1152);
    console.log("Verified",count,"offline lab combinations and the deadline control");
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
