/* Optional, offline DOM test. No platform calls or actual processes. */
const {JSDOM,VirtualConsole}=require("jsdom");
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const base=fs.existsSync(path.join(__dirname,'CP33-CPP-Helper'))?__dirname:path.dirname(__dirname);
const html=fs.readFileSync(path.join(base,"CP33-CPP-Helper/repos/RanaRun/webui/templates/index.html"),"utf8");
const file='environment_offline.json';
const start=Date.now()+300000;
async function check(changed){
  const events=[], errors=[], posts=[];
  const consoleMock=new VirtualConsole();
  consoleMock.on('jsdomError',err=>errors.push(err.message));
  const dom=new JSDOM(html,{
    url:'http://127.0.0.1:5000/#cp33=7454&profile='+file+'&count=2&ticket=345&price=10800&start='+start,
    runScripts:'dangerously',virtualConsole:consoleMock,
    beforeParse(w){
      w.alert=s=>events.push(s);
      w.confirm=()=>false;
      w.fetch=async (url,opts={})=>{
        let data=[];
        if(opts.method==='POST')posts.push([url,JSON.parse(opts.body)]);
        if(url==='/api/env/list')data=[{file,name:'offline',has_login:true,device_info:{}}];
        if(url.includes('event_tickets'))data={tickets:[{id:345,name:'单日普通票',square:'D1',price:changed?18800:10800,sell_start_time:start,remainder:3}]};
        if(url==='/api/process/create')data={process_id:'offline'};
        return {json:async()=>({success:true,data})};
      };
    }
  });
  const w=dom.window,id=x=>w.document.getElementById('presale-'+x);
  try {
    await new Promise(r=>setTimeout(r,80));
    assert.deepEqual(errors,[]);
    assert.equal(id('event-id').value,'7454');
    assert.equal(id('count').value,'2');
    assert.equal(id('ticket-id').value,changed?'':'345');
    assert.equal(posts.length,0);
    if(!changed){
      id('purchaser-ids').value='1,2';
      await w.createPresaleProcess();
      assert.equal(posts.length,0);
      w.confirm=()=>true;
      await w.createPresaleProcess();
      assert.equal(posts[0][0],'/api/process/create');
      assert.equal(posts[0][1].config.event_id,'7454');
      assert.equal(posts[0][1].config.sell_start_time_ms,start);
      assert.equal(posts[1][0],'/api/process/start');
      id('event-id').value='222';
      await w.createPresaleProcess();
      assert.equal(posts.length,2);
    }
  }finally{await new Promise(r=>setTimeout(r,25));w.close();}
}
check(false).then(()=>check(true)).then(()=>console.log("Offline handoff OK")).catch(e=>{console.error(e);process.exitCode=1});

