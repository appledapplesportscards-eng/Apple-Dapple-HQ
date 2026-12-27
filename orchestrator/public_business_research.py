"""Public professional/business research source provenance; no autonomous search."""
import datetime, hashlib, re, urllib.parse

def annotate_source(result, requested_url):
    # No new request: only normalize the existing read-only source preview.
    if not isinstance(result,dict):raise ValueError('Invalid source preview.')
    u=urllib.parse.urlsplit(requested_url)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError('Use an official/public direct HTTPS page URL.')
    excerpt=str(result.get('excerpt',''))[:12000]
    # Limit public preview to source evidence, not scraped personal identifiers or dossier construction.
    # Redact email addresses, long phone-like digit sequences, and IP addresses from excerpts.
    safe=re.sub(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b','[contact omitted]',excerpt)
    safe=re.sub(r'(?<!\w)\+?\d[\d .()\-]{7,}\d(?!\w)','[number omitted]',safe)
    ok=result.get('success') is True and bool(safe.strip())
    source={'url':requested_url,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'http_status':result.get('http_status'),'source_verified_access':ok}
    return {**result,'excerpt':safe,'source_evidence':source,
            'qa':{'reviewer':'Source provenance checker','status':'SOURCE_AVAILABLE' if ok else 'NEEDS_EVIDENCE',
                  'excerpt_sha256':hashlib.sha256(safe.encode()).hexdigest(),
                  'limits':'Retrieval and quote evidence only. Independent truth, identity matches, publication date and claims are not verified. Use public business/official professional sources and corroborate material claims.'}}
