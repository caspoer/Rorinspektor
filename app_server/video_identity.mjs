// SHA-256 is authoritative; VideoID is a locally supplied pseudonym (not a hash prefix).
// Both representations are aliases when a verified pair is supplied.
export function normalizeVideoIdentity(row = {}) {
  const text = (a, b) => String(row[a] ?? row[b] ?? '').trim()
  const videoId = text('videoId', 'video_id').toUpperCase()
  const videoSha256 = text('videoSha256', 'video_sha256').toLowerCase()
  const videoLinkStatus = text('videoLinkStatus', 'video_link_status')
  const videoLinkNotes = text('videoLinkNotes', 'video_link_notes')
  const reportGroup = text('reportGroup', 'report_group')
  if (videoId && !/^V-[0-9A-F]{16}$/.test(videoId)) throw new Error('Ugyldig VideoID.')
  if (videoSha256 && !/^[0-9a-f]{64}$/.test(videoSha256)) throw new Error('Ugyldig video-SHA-256.')
  if (videoLinkStatus && !['entydig', 'tvetydig', 'ukjent', 'mangler'].includes(videoLinkStatus)) throw new Error('Ugyldig eller manglende videokobling.')
  if (reportGroup && !/^RPT-[A-Z0-9-]+$/i.test(reportGroup)) throw new Error('Ugyldig pseudonymisert rapportgruppe.')
  if (videoLinkNotes.length > 1000 || reportGroup.length > 160) throw new Error('Videoidentitet har for langt tekstfelt.')
  if (reportGroup && !videoLinkStatus) throw new Error('Rapportposten mangler full videoidentitet.')
  return { videoId, videoSha256, videoLinkStatus, videoLinkNotes, reportGroup }
}

// Legacy report rows may be inspected or excluded, but cannot become labels
// until the source has been mapped and the report queue rebuilt.
export function unresolvedVideoLink(row) {
  const status = row.videoLinkStatus ?? row.video_link_status ?? ''
  const report = row.reportGroup ?? row.report_group ?? ''
  const id = row.videoId ?? row.video_id ?? ''
  const sha = row.videoSha256 ?? row.video_sha256 ?? ''
  return Boolean(report || status) && (!['entydig', 'tvetydig'].includes(status) || !id || !sha)
}

export const videoIdentityKeys = identity => [
  identity.videoSha256 && `sha:${identity.videoSha256}`,
  identity.videoId && `id:${identity.videoId}`,
].filter(Boolean)

// Stable, transitive connected components on original groups; compare UTF-8
// bytes so the canonical name agrees with Python's Unicode lexical ordering.
export function videoSplitGroups(rows) {
  const parent = new Map(), owners = new Map(), ids = new Map(), shas = new Map()
  const find = group => {
    let root = group
    while (parent.get(root) !== root) root = parent.get(root)
    while (parent.get(group) !== root) {
      const next = parent.get(group)
      parent.set(group, root)
      group = next
    }
    return root
  }
  for (const row of rows) {
    const group = row.group ?? row.inspection_group
    if (!group) throw new Error('Mangler inspeksjonsgruppe.')
    if (!parent.has(group)) parent.set(group, group)
    const identity = normalizeVideoIdentity(row)
    const { videoId, videoSha256 } = identity
    if (videoId && videoSha256) {
      if ((ids.has(videoId) && ids.get(videoId) !== videoSha256) || (shas.has(videoSha256) && shas.get(videoSha256) !== videoId)) {
        throw new Error('VideoID og SHA-256 er ikke 1:1.')
      }
      ids.set(videoId, videoSha256); shas.set(videoSha256, videoId)
    }
    for (const key of videoIdentityKeys(identity)) {
      if (!owners.has(key)) owners.set(key, group)
      const a = find(group), b = find(owners.get(key))
      if (a !== b) {
        const [small, large] = Buffer.compare(Buffer.from(a), Buffer.from(b)) <= 0 ? [a, b] : [b, a]
        parent.set(large, small)
      }
    }
  }
  return new Map([...parent.keys()].map(group => [group, find(group)]))
}

export function assertVideoSplit(rows) {
  const seen = new Map()
  let missing = 0
  for (const row of rows) {
    const identity = normalizeVideoIdentity(row)
    if (unresolvedVideoLink(identity)) throw new Error('Uavklart videoidentitet kan ikke fryses.')
    const keys = videoIdentityKeys(identity)
    if (!keys.length) missing++
    if (!['train', 'val', 'test'].includes(row.split)) throw new Error('Mangler gyldig datasplitt.')
    for (const key of keys) {
      if (seen.has(key) && seen.get(key) !== row.split) throw new Error('Videolekkasje mellom datasplitter.')
      seen.set(key, row.split)
    }
  }
  return { imagesWithIdentity: rows.length - missing, imagesWithoutIdentity: missing }
}
