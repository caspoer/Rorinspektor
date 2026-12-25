import assert from 'node:assert/strict'
import test from 'node:test'
import { normalizeVideoIdentity, unresolvedVideoLink, videoSplitGroups, assertVideoSplit } from './video_identity.mjs'
import { DatabaseSync } from 'node:sqlite'
import { invalidateCandidates } from '../scripts/invalidate_ml009_candidates.mjs'

const a = 'a'.repeat(64), b = 'b'.repeat(64)
const v1 = 'V-0000000000000001', v2 = 'V-0000000000000002'

test('transitive SHA + alias grouping across sources and permutations', () => {
  const rows = [{group:'RPT-1', videoId:v1, videoSha256:a}, {group:'G-1', videoSha256:a},
    {group:'G-1', videoId:v2, videoSha256:b}, {group:'RPT-2', videoId:v2}, {group:'legacy'}]
  for (const ordered of [rows, [...rows].reverse()]) {
    const groups = videoSplitGroups(ordered)
    for (const group of ['RPT-1','RPT-2','G-1']) assert.equal(groups.get(group), 'G-1')
    assert.equal(groups.get('legacy'), 'legacy')
  }
})
test('hard split gate and one-to-one identity', () => {
  assert.throws(() => assertVideoSplit([{videoSha256:a,split:'train'},{videoSha256:a,split:'test'}]), /Videolekkasje/)
  assert.throws(() => videoSplitGroups([{group:'a',videoId:v1,videoSha256:a},{group:'b',videoId:v1,videoSha256:b}]), /1:1/)
  assert.throws(() => videoSplitGroups([{group:'a',videoId:v1,videoSha256:a},{group:'b',videoId:v2,videoSha256:a}]), /1:1/)
  assert.throws(() => normalizeVideoIdentity({reportGroup:'RPT-001'}), /full videoidentitet/)
  assert.deepEqual(assertVideoSplit([{videoSha256:a,split:'train'},{split:'test'}]), {imagesWithIdentity:1,imagesWithoutIdentity:1})
})
test('old candidates require exact set, hash and queue; dry-run does not mark rows', () => {
  const db = new DatabaseSync(':memory:')
  try {
    db.exec("CREATE TABLE review_queues(id TEXT,source_sha256 TEXT); CREATE TABLE review_queue_items(id TEXT,review_queue_id TEXT,review_id TEXT,source_image_sha256 TEXT,promoted_dataset_item_id TEXT,invalidated_reason TEXT DEFAULT '',revision INTEGER DEFAULT 0); CREATE TABLE dataset_items(id TEXT,invalidated_reason TEXT DEFAULT '')")
    db.prepare('INSERT INTO review_queues VALUES (?,?)').run('old',a)
    db.prepare('INSERT INTO dataset_items (id) VALUES (?)').run('promoted')
    const items = Array.from({length:15}, (_,i)=>({reviewId:`SYN-${i}`,sourceImageSha256:b}))
    for (const [i,item] of items.entries()) db.prepare('INSERT INTO review_queue_items(id,review_queue_id,review_id,source_image_sha256,promoted_dataset_item_id) VALUES (?,?,?,?,?)').run(String(i),'old',item.reviewId,b,i===0?'promoted':null)
    const manifest={sourceCsvSha256:a,items}
    assert.throws(()=>invalidateCandidates(db,'old',{...manifest,items:items.slice(0,14)},true), /15/)
    assert.throws(()=>invalidateCandidates(db,'old',{...manifest,items:[...items.slice(0,14),{...items[14], sourceImageSha256:a}]},true), /avviker/)
    assert.equal(invalidateCandidates(db,'old',manifest).matched,15)
    assert.equal(db.prepare("SELECT count(*) n FROM review_queue_items WHERE invalidated_reason<>''").get().n,0)
    assert.equal(invalidateCandidates(db,'old',manifest,true).promoted,1)
    assert.equal(db.prepare("SELECT count(*) n FROM review_queue_items WHERE invalidated_reason<>''").get().n,15)
    assert.match(db.prepare('SELECT invalidated_reason FROM dataset_items').get().invalidated_reason,/ML-009/)
    assert.equal(invalidateCandidates(db,'old',manifest,true).alreadyInvalidated,15)
  } finally { db.close() }
})

test('unmapped report rows preserve provenance but fail the freeze gate', () => {
  for (const status of ['ukjent', 'mangler', 'entydig', 'tvetydig']) {
    const row = {reportGroup:'RPT-0001', videoLinkStatus:status}
    const identity = normalizeVideoIdentity(row)
    assert.equal(identity.videoLinkStatus,status)
    assert.equal(unresolvedVideoLink(identity),true)
    assert.throws(() => assertVideoSplit([{...row,split:'train'}]), /Uavklart videoidentitet/)
  }
  assert.equal(unresolvedVideoLink(normalizeVideoIdentity({videoLinkStatus:'ukjent',videoId:v1,videoSha256:a})),true)
  assert.equal(unresolvedVideoLink(normalizeVideoIdentity({videoLinkStatus:'entydig',videoId:v1,videoSha256:a})),false)
  assert.equal(unresolvedVideoLink(normalizeVideoIdentity({})),false)
})
