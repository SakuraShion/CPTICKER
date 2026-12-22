/* Optional, offline DOM test. No platform calls or actual processes. */
const {JSDOM,VirtualConsole}=require("jsdom");
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const base=fs.existsSync(path.join(__dirname,'CP33-CPP-Helper'))?__dirname:path.dirname(__dirname);
const picker=fs.readFileSync(path.join(base,"cpp_web/static/event-picker.js"),"utf8");
const html=fs.readFileSync(path.join(base,"CP33-CPP-Helper/repos/RanaRun/webui/templates/index.html"),"utf8").replace('<script src="/cp-events/event-picker.js"></script>',()=>"<script>"+picker+"</script>");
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
async function catalogTest(){
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const pages=[],errors=[],posts=[];
  let release;
  const slow=new Promise(resolve=>{release=resolve});
  const consoleMock=new VirtualConsole();
  consoleMock.on('jsdomError',err=>errors.push(err.message));
  const dom=new JSDOM(html,{
    url:'http://127.0.0.1:5000/',runScripts:'dangerously',virtualConsole:consoleMock,
    beforeParse(w){
      w.alert=err=>errors.push(err);
      w.fetch=async (url,opts={})=>{
        let data=[];
        if(opts.method==='POST')posts.push(url);
        if(url==='/api/env/list')data=[{file,name:'offline',has_login:true,device_info:{}}];
        if(url.startsWith('/api/ticket/events?')){
          const page=Number(url.split('=')[1]);
          pages.push(page);
          if(pages.length===2)return {json:async()=>({success:false,error:'稍后重试'})};
          const first={id:'7454',name:'COMICUP 33',city:'上海'};
          data={page,total:3,events:page===1?[first]:[first,{id:'62',name:'<img>',city:'南京'}]};
        }
        if(url.includes('event_tickets')){
          const event=new URL(url,w.location.href).searchParams.get('event_id');
          if(event==='7454')await slow;
          data={tickets:[{id:123,name:event,price:10800}]};
        }
        return {json:async()=>({success:true,data})};
      };
    }
  });
  const w=dom.window,id=x=>w.document.getElementById('order-'+x);
  function set(key,value,type='change'){
    id(key).value=value;
    id(key).dispatchEvent(new w.Event(type));
  }
  try{
    await wait(50);
    w.document.querySelector('.nav-tab[data-section="order"]').click();
    id('event-load').click();
    await wait(25);
    assert.equal(id('event-id').options.length,2);
    set('env-select',file);
    set('event-id','7454');
    await wait(1100);
    assert.equal(id('event-load').textContent,'继续查询');
    id('event-load').click();
    await wait(25);
    assert.deepEqual(pages,[1,2,2]);
    for(const mode of ['order','presale','resale']){
      const select=w.document.getElementById(mode+'-event-id');
      assert.equal(select.options.length,3);
      assert.equal(select.value,mode==='order'?'7454':'');
      assert.equal(select.querySelector('img'),null);
    }
    set('event-id','62');
    await wait(20);
    release();
    await wait(20);
    const ticket=id('ticket-list').querySelector('.ticket-item');
    assert.equal(ticket.dataset.event,'62');
    ticket.click();
    assert.equal(id('ticket-id').value,'123');
    set('event-filter','上海','input');
    assert.equal(id('event-id').value,'');
    assert.equal(id('ticket-id').value,'');
    for(const [term,value] of [['南京','62'],['comicup33','7454'],['7454','7454']]){
      set('event-filter',term,'input');
      assert.equal(id('event-id').options.length,2);
      assert.equal(id('event-id').options[1].value,value);
    }
    set('event-filter','999','input');
    id('event-filter').dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter'}));
    await wait(20);
    assert.equal(id('event-id').value,'999');
    assert.equal(id('ticket-list').querySelector('.ticket-item').dataset.event,'999');
    assert.deepEqual(posts,[]);
    assert.deepEqual(errors,[]);
  }finally{w.close();}
}
check(false).then(()=>check(true)).then(catalogTest).then(()=>console.log("Offline handoff and catalogue OK")).catch(e=>{console.error(e);process.exitCode=1});
