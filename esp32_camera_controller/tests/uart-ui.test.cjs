const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const base=path.resolve(__dirname,'..');
const sketch=fs.readFileSync(path.join(base,'HovedstyrerKabel/HovedstyrerKabel.ino'),'utf8');
const script=sketch.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick=()=>new Promise(setImmediate);
function harness(fetch){
 const elements={};
 for(const id of ['video','status','toggle','on','off','message'])
  elements[id]={textContent:'',removeAttribute(k){delete this[k];}};
 const timers=[],revoked=[],requests=[];let objectCount=0;
 const context=vm.createContext({document:{getElementById:id=>elements[id]},Date,AbortSignal,
  URL:{createObjectURL:()=>`blob:${++objectCount}`,revokeObjectURL:url=>revoked.push(url)},
  setTimeout:fn=>timers.push(fn),fetch:async(...args)=>{requests.push(args);return fetch(...args);}});
 vm.runInContext(script,context);
 return {elements,timers,revoked,requests,context};
}
const success=()=>({ok:true,blob:async()=>({type:'image/jpeg'}),text:async()=> 'OK'});
test('both flashable sketch folders carry the identical wire protocol',()=>{
 assert.equal(fs.readFileSync(path.join(base,'HovedstyrerKabel/CameraLink.h'),'utf8'),
              fs.readFileSync(path.join(base,'KameraKabel/CameraLink.h'),'utf8'));
});
test('frames use the Dev origin, old image URLs are released, and failures recover',async()=>{
 let fail=false;const h=harness(async()=>{if(fail)throw Error('disconnected');return success();});
 await tick();assert.equal(h.elements.video.src,'blob:1');
 assert.match(h.requests[0][0],/^\/frame\?/);
 await h.timers.shift()();assert.equal(h.elements.video.src,'blob:2');
 assert.deepEqual(h.revoked,['blob:1']);
 fail=true;await h.timers.shift()();assert.equal(h.elements.video.src,undefined);
 assert.match(h.elements.status.textContent,/Ingen nye bilder/);
 fail=false;await h.timers.shift()();assert.equal(h.elements.video.src,'blob:3');
});
test('stop discards an in-flight response and does not request more frames until restarted',async()=>{
 let resolve;const h=harness(()=>new Promise(r=>{resolve=r;}));
 h.elements.toggle.onclick();resolve(success());await tick();
 assert.equal(h.elements.video.src,undefined);
 await h.timers.shift()();assert.equal(h.requests.length,1);
 h.elements.toggle.onclick();const pending=h.timers.shift()();resolve(success());await pending;
 assert.equal(h.elements.video.src,'blob:1');
});
test('light failures are shown and commands use POST on the Dev origin',async()=>{
 const h=harness(async url=>url.startsWith('/frame')?success():{ok:false,text:async()=> 'Kamera svarte ikke'});
 await tick();await h.context.light(1);
 assert.equal(h.requests[1][0],'/light?on=1');assert.equal(h.requests[1][1].method,'POST');
 assert.match(h.elements.message.textContent,/Lyskommando feilet/);
});
