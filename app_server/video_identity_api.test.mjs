import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createAppServer } from './server.mjs'
import { createFirstAdmin } from './create-admin.mjs'

function groupFor(prefix, wanted, seed) {
  for (let i=0;i<1000;i++) {
    const group = prefix+i
    const bucket = BigInt('0x'+createHash('sha256').update(`${seed}:${group}`).digest('hex')) % 100n
    const split = bucket<70n?'train':bucket<85n?'val':'test'
    if (split===wanted) return group
  }
  throw new Error('No group')
}

test('API freeze combines SHA-256 aliases before assigning splits', async t => {
  const root = await mkdtemp(join(tmpdir(),'ri-video-split-'))
  const dbPath = join(root,'test.sqlite')
  const credentials = {email:'synthetic@example.invalid',password:'TestPassword123!',fullName:'Synthetic Tester'}
  await createFirstAdmin({dbPath,...credentials})
  const app = createAppServer({dbPath,storageDir:join(root,'uploads'),allowedOrigins:['http://localhost:5173']})
  await new Promise((resolve,reject)=>{app.server.once('error',reject);app.server.listen(0,'127.0.0.1',resolve)})
  t.after(async()=>{await app.close();await rm(root,{recursive:true,force:true})})
  let cookie=''
  const api=async(path,method='GET',body=undefined,raw=false)=>{
    const headers = {cookie, origin:'http://localhost:5173'}
    if(body!==undefined) headers['content-type']=raw?'image/jpeg':'application/json'
    const res=await fetch(`http://127.0.0.1:${app.server.address().port}${path}`,{method,headers,body:body===undefined?undefined:raw?body:JSON.stringify(body)})
    if(res.headers.get('set-cookie')) cookie=res.headers.get('set-cookie').split(';')[0]
    const data=await res.json()
    assert.ok(res.ok,data.error)
    return data
  }
  await api('/api/auth/login','POST',credentials)
  const seed=20260820
  const {dataset}=await api('/api/datasets','POST',{name:'synthetic',semanticVersion:'1.0',sourceFingerprint:'test',splitSeed:seed,trainingSeed:42,classMap:{0:'stikkledning',1:'retningsendring'}})
  const groups=Object.fromEntries(['train','val','test'].map(split=>[split,groupFor('G-'+split+'-',split,seed)]))
  const alias=groupFor('RPT-alias-','test',seed)
  const sha='a'.repeat(64)
  let serial=0
  const classNames=['stikkledning','retningsendring','normal']
  for(const cls of classNames) for(const [split,n] of Object.entries({train:14,val:3,test:3})) for(let i=0;i<n;i++){
    serial++
    const {file}=await api('/api/uploads?kind=dataset_image&filename=test-'+serial+'.jpg','POST',Buffer.from('synthetic-'+serial),true)
    const group=serial===2?alias:groups[split]
    const identity=serial===1?{videoId:'V-0000000000000001',videoSha256:sha}:serial===2?{videoSha256:sha}:{}
    await api(`/api/datasets/${dataset.id}/items`,'POST',{
      clientEntryId:'s-'+serial,imageFileId:file.id,inspectionGroup:group,sourceImagePath:'synthetic-'+serial,
      isNegative:cls==='normal',reviewStatus:'approved',annotations:cls==='normal'?[]:[{className:cls,bbox:{cx:.5,cy:.5,w:.2,h:.2}}],...identity,
    })
  }
  const {file:unknownFile}=await api('/api/uploads?kind=dataset_image&filename=unknown.jpg','POST',Buffer.from('unmapped-source'),true)
  const unresolved = {
    clientEntryId:'unmapped',imageFileId:unknownFile.id,inspectionGroup:'RPT-0001',
    reportGroup:'RPT-0001',videoLinkStatus:'ukjent',videoLinkConfirmed:true,
    isNegative:false,reviewStatus:'approved',annotations:[{className:'stikkledning',bbox:{cx:.5,cy:.5,w:.2,h:.2}}],
  }
  await assert.rejects(() => api(`/api/datasets/${dataset.id}/items`,'POST',unresolved), /Uavklart videoidentitet/)
  await api(`/api/datasets/${dataset.id}/items`,'POST',{...unresolved,reviewStatus:'excluded',annotations:[]})
  // The existing provenance cannot be cleared to turn an unknown row into approved.
  const {reportGroup,videoLinkStatus,...withoutProvenance}=unresolved
  await assert.rejects(() => api(`/api/datasets/${dataset.id}/items`,'POST',withoutProvenance), /Uavklart videoidentitet/)
  const {manifest}=await api(`/api/datasets/${dataset.id}/freeze`,'POST',{confirmed:true})
  assert.equal(manifest.groupAliases[alias],groups.train)
  assert.deepEqual(manifest.videoIdentity,{imagesWithIdentity:2,imagesWithoutIdentity:58})
  const {items}=await api(`/api/datasets/${dataset.id}/items`)
  const shared=items.filter(item=>item.videoSha256===sha)
  assert.equal(shared.length,2)
  assert.deepEqual([...new Set(shared.map(item=>item.split))],['train'])
  assert.equal(manifest.classCounts.stikkledning,20)
  assert.equal(manifest.classCounts.retningsendring,20)
  assert.equal(manifest.confirmedNegatives,20)
})
