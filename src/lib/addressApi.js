export async function searchAddresses(query) {
  if (!query || query.length < 3) return []
  try {
    const url = `https://ws.geonorge.no/adresser/v1/sok?sok=${encodeURIComponent(query)}&fuzzy=true&treffPerSide=6`
    const res = await fetch(url)
    if (!res.ok) return []
    const data = await res.json()
    return (data.adresser || []).map(a => `${a.adressetekst}, ${a.postnummer} ${a.poststed}`)
  } catch {
    return []
  }
}
