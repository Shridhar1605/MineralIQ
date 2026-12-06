"""EPO OPS client. API requests only; no developer-portal scraping.

Search returns publication identifiers; biblio returns abstracts when available.
All transports, time and sleeps are injectable for offline protocol tests.
"""
import base64
import datetime as dt
import email.utils
import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from defusedxml import ElementTree as ET

BASE = 'https://ops.epo.org/3.2'
NS = {'ops':'http://ops.epo.org', 'ex':'http://www.epo.org/exchange'}
PILOTS = ('LI','REE','GRA','CO','NI')
ROOT = pathlib.Path(__file__).resolve().parents[3]


class OPSError(RuntimeError):
    pass


class Deferred(OPSError):
    def __init__(self, reason, until):
        super().__init__(reason)
        self.until = until


class HTTPFailure(OPSError):
    def __init__(self, status, code=None):
        super().__init__(f'OPS HTTP {status}' + (f' ({code})' if code else ''))
        self.status, self.code = status, code


def credentials():
    key, secret = os.getenv('EPO_OPS_KEY'), os.getenv('EPO_OPS_SECRET')
    if key and secret:
        return key, secret
    path = pathlib.Path(os.getenv('EPO_OPS_CREDENTIALS', '~/.config/mineraliq/epo_ops.json')).expanduser()
    if not path.is_file():
        raise OPSError('OPS credentials missing; configure EPO_OPS_KEY/EPO_OPS_SECRET or EPO_OPS_CREDENTIALS')
    data = json.loads(path.read_text())
    if not data.get('key') or not data.get('secret'):
        raise OPSError('OPS credentials file requires key and secret')
    return data['key'], data['secret']


def week_start(now):
    return (now - dt.timedelta(days=now.weekday())).date()


def transport(method, url, headers, body, max_bytes, sleep=time.sleep):
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        response = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as error:
        response = error
    with response as r:
        chunks, size, started = [], 0, time.monotonic()
        while True:
            chunk = r.read(min(16384, max_bytes - size + 1))
            if not chunk:
                break
            size += len(chunk)
            # Remain below EPO's approximate 1 Mbit/s fair-use transfer rate.
            sleep(max(0, size / 100000 - (time.monotonic() - started)))
            chunks.append(chunk)
            if size > max_bytes:
                return 413, {**dict(r.headers),'X-MineralIQ-Response-Limit':'1'}, b''.join(chunks)
        return r.code, dict(r.headers), b''.join(chunks)


def xml(body):
    try:
        return ET.fromstring(body)
    except Exception as exc:
        raise OPSError('OPS returned malformed or unsafe XML') from exc


def text(node):
    return ' '.join(''.join(node.itertext()).split()) if node is not None else ''


def docid(ref, fmt='docdb'):
    if ref is None:
        return None
    node = ref.find(f'ex:document-id[@document-id-type="{fmt}"]', NS)
    if node is None:
        return None
    return {'country':text(node.find('ex:country',NS)),
            'number':text(node.find('ex:doc-number',NS)),
            'kind':text(node.find('ex:kind',NS)),
            'date':text(node.find('ex:date',NS))}


def identifier(parts):
    return '.'.join(parts[k] for k in ('country','number','kind') if parts.get(k))


def iso_date(s):
    try:
        return dt.datetime.strptime(s,'%Y%m%d').date().isoformat()
    except ValueError:
        return None


def parse_biblio(body, fetched_at):
    root = xml(body)
    docs = root.findall('.//ex:exchange-document',NS)
    if root.tag == f'{{{NS["ex"]}}}exchange-document':
        docs = [root]
    if not docs:
        raise OPSError('OPS bibliography response contains no exchange documents')
    out = []
    for doc in docs:
        bib = doc.find('ex:bibliographic-data',NS)
        if bib is None:
            continue
        pub = docid(bib.find('ex:publication-reference',NS)) or {
            'country':doc.get('country',''), 'number':doc.get('doc-number',''), 'kind':doc.get('kind',''), 'date':''}
        # IN publication scope is enforced again after search.
        if pub['country'] != 'IN' or not pub['number']:
            continue
        app_ref = bib.find('ex:application-reference',NS)
        app = docid(app_ref)
        if not app and app_ref is not None:
            # Some records offer EPODOC/original application references only.
            candidate = docid(app_ref,'epodoc')
            if candidate:
                match = re.fullmatch(r'([A-Z]{2})([0-9]+)',candidate['number'])
                if match:
                    app = dict(candidate,country=match[1],number=match[2])
        original = docid(app_ref,'original')
        if app and app['country']=='IN' and original:
            number = re.sub(r'[^A-Z0-9]','',original['number'].upper())
            number = number.removeprefix('IN')
            if re.fullmatch(r'[0-9]{12}',number):
                app = dict(app,number=number)
        titles = [{'language':n.get('lang',''), 'text':text(n)} for n in bib.findall('ex:invention-title',NS)]
        abstracts = []
        for node in doc.findall('ex:abstract',NS):
            paras = node.findall('ex:p',NS)
            abstracts.append({'language':node.get('lang',''),
                              'text':'\n\n'.join(text(p) for p in paras) if paras else text(node)})
        pick = lambda items: next((x for x in items if x['language']=='en'), items[0] if items else {'text':'','language':None})
        combined = {}
        for item in abstracts:
            combined.setdefault(item['language'],[]).append(item['text'])
        abstracts = [{'language':lang,'text':'\n\n'.join(parts)} for lang,parts in combined.items()]
        title, abstract = pick(titles), pick(abstracts)
        def names(role):
            nodes = bib.findall(f'ex:parties/ex:{role}s/ex:{role}',NS)
            preferred = [n for n in nodes if n.get('data-format') == 'epodoc'] or nodes
            return list(dict.fromkeys(text(n.find('ex:applicant-name/ex:name' if role=='applicant' else 'ex:inventor-name/ex:name',NS))
                                      for n in preferred if text(n)))
        ipcs = [text(n) for n in bib.findall('.//ex:classification-ipc/ex:text',NS)]
        ipcs += [' '.join(filter(None,(text(n.find('ex:section',NS))+text(n.find('ex:class',NS))+text(n.find('ex:subclass',NS)),
                                      text(n.find('ex:main-group',NS))+'/'+text(n.find('ex:subgroup',NS)))))
                 for n in bib.findall('.//ex:classification-ipcr',NS)]
        pid = identifier(pub)
        out.append({'source_id':'epo_ops','source_url':f'{BASE}/rest-services/published-data/publication/docdb/{pid}/biblio',
                    'fetched_at':fetched_at,'kind':'patent','publication_id':pid,
                    'application_reference':app,'application_references':{fmt:docid(app_ref,fmt) for fmt in ('docdb','epodoc','original')},'appl_no':f"{app['country']}{app['number']}" if app else None,
                    'publication_date':iso_date(pub.get('date','')),'filing_date':iso_date(app.get('date','')) if app else None,
                    'title':title['text'],'title_language':title['language'],'abstract':abstract['text'],
                    'abstract_language':abstract['language'],'titles':titles,'abstracts':abstracts,
                    'applicants':names('applicant'),'inventors':names('inventor'),
                    'ipc_codes':sorted(set(filter(None,ipcs))), 'legal_status':None,
                    'raw_payload':ET.tostring(doc, encoding='unicode')})
    return out


def mineral_queries():
    tax = json.loads((ROOT / 'taxonomy/taxonomy_v1.json').read_text())
    # Symbols are too ambiguous for discovery (C, Co, Ni); use taxonomy lexicon.
    return {m['id']: '('+' or '.join(f'ta="{term}"' for term in m['lexicon'])+')'
            for m in tax['minerals'] if m['id'] in PILOTS}


class OPSClient:
    def __init__(self, repository, *, auth=None, send=transport, sleep=time.sleep,
                 now=lambda:dt.datetime.now(dt.timezone.utc), budget=None):
        self.repository, self.auth, self.send, self.sleep, self.now = repository, auth, send, sleep, now
        self.budget = budget if budget is not None else int(os.getenv('OPS_WEEKLY_BUDGET_BYTES','3500000000'))
        self.token, self.expires = None, None
        self.next_request = 0
        self.spacing = {'search':12.0, 'retrieval':1.0, 'auth':1.0}

    def _defer(self, reason, seconds=3600):
        until = self.now()+dt.timedelta(seconds=seconds)
        self.repository.account_usage(week_start(self.now()),0,deferred_until=until)
        raise Deferred(reason, until)

    def _token(self):
        if self.token and self.expires and self.now() < self.expires:
            return self.token
        key, secret = self.auth or credentials()
        basic = base64.b64encode(f'{key}:{secret}'.encode()).decode()
        _, _, body = self._request('POST','/auth/accesstoken',{'Authorization':f'Basic {basic}',
                     'Content-Type':'application/x-www-form-urlencoded'},b'grant_type=client_credentials',service='auth')
        try:
            data = json.loads(body)
            self.token = data['access_token']
            self.expires = self.now()+dt.timedelta(seconds=max(1,int(data['expires_in'])-60))
        except (ValueError,KeyError,TypeError) as exc:
            raise OPSError('OPS returned an invalid token response') from exc
        return self.token

    def _request(self, method, path, headers=None, body=None, service='retrieval'):
        for attempt in range(4):
            now = self.now()
            week = week_start(now)
            state = self.repository.quota_state(week)
            if state.get('deferred_until') and state['deferred_until'] > now:
                raise Deferred('OPS deferred by previous quota/throttle response',state['deferred_until'])
            used = max(state.get('bytes_used',0),state.get('server_bytes',0))
            if used >= self.budget:
                next_week = dt.datetime.combine(week+dt.timedelta(days=7),dt.time(),dt.timezone.utc)
                self._defer('OPS weekly budget exhausted',(next_week-now).total_seconds())
            self.sleep(max(0,self.next_request-time.monotonic()))
            self.next_request = time.monotonic()+self.spacing[service]
            try:
                status, response_headers, payload = self.send(method,BASE+path,
                    {'User-Agent':'MineralIQ/0.2 (patent research)', **(headers or {})},body,
                    min(self.budget-used,20_000_000))
            except (urllib.error.URLError,TimeoutError,ConnectionError,OSError):
                if attempt == 3:
                    raise OPSError('OPS transport unavailable') from None
                self.sleep(2**attempt)
                continue
            h = {k.lower():v for k,v in response_headers.items()}
            server_bytes = int(h.get('x-registeredquotaperweek-used','0'))
            self.repository.account_usage(week,len(payload),server_bytes)
            throttle = h.get('x-throttling-control','')
            limits = re.findall(r'(search|retrieval)=(green|yellow|red|black):(\d+)', throttle)
            for name, color, limit in limits:
                self.spacing[name] = max(self.spacing[name],60/max(int(limit),1))
                if color == 'black':
                    self._defer('OPS service temporarily suspended',60)
            self.next_request = max(self.next_request,time.monotonic()+self.spacing[service])
            if h.get('x-mineraliq-response-limit'):
                self._defer('OPS response exceeds remaining budget or response size limit')
            code = None
            if status >= 400:
                try:
                    code = text(xml(payload).find('.//{*}code'))
                    if not re.fullmatch(r'[A-Za-z0-9_.]+',code):
                        code = None
                except OPSError:
                    pass
            if code == 'SERVER.LimitedServerResources':
                raise HTTPFailure(status,code)
            if status == 403:
                # Distinguish quota responses from credential/authorization failures.
                message = payload.decode('utf-8','replace').lower()
                if any(s in message for s in ('quota','fair use','fairuse','throttl','robot')):
                    seconds = 3600
                    if 'week' in message:
                        seconds = (dt.datetime.combine(week+dt.timedelta(days=7),dt.time(),dt.timezone.utc)-now).total_seconds()
                    self._defer('OPS quota exhausted',seconds)
            if status in (429,500,502,503,504):
                retry = h.get('retry-after')
                delay = 2**attempt * 5
                if retry:
                    try:
                        delay = max(delay,float(retry))
                    except ValueError:
                        try:
                            delay = max(delay,(email.utils.parsedate_to_datetime(retry)-now).total_seconds())
                        except (ValueError,TypeError):
                            pass
                if delay > 60 or attempt == 3:
                    self._defer('OPS throttled or temporarily unavailable',max(delay,60))
                self.spacing[service] = max(self.spacing[service],delay)
                self.sleep(delay)
                continue
            if status >= 400:
                raise HTTPFailure(status,code)
            return status,h,payload
        raise OPSError('OPS retry limit reached')

    def request(self, method, path, body=None, service='retrieval', headers=None):
        for attempt in range(2):
            token = self._token()
            try:
                return self._request(method,path,{'Authorization':f'Bearer {token}',
                       'Accept':'application/exchange+xml','Content-Type':'text/plain', **(headers or {})},body,service)[2]
            except HTTPFailure as exc:
                if exc.status != 401 or attempt:
                    raise
                self.token = None
        raise OPSError('OPS authentication failed')

    def search(self, query, start=1, end=100):
        path = '/rest-services/published-data/search?'+urllib.parse.urlencode({'q':query})
        try:
            root = xml(self.request('GET',path,service='search',headers={'X-OPS-Range':f'{start}-{end}'}))
        except HTTPFailure as exc:
            if exc.status == 404 and exc.code == 'SERVER.EntityNotFound':
                return 0, []
            raise
        node = root.find('.//ops:biblio-search',NS)
        if node is None:
            raise OPSError('OPS response is missing search metadata')
        total = int(node.get('total-result-count','0'))
        refs = root.findall('.//ex:publication-reference',NS) + root.findall('.//ops:publication-reference',NS)
        ids = [identifier(parts) for ref in refs if (parts := docid(ref)) and parts['number']]
        return total, list(dict.fromkeys(ids))

    def biblio(self, ids):
        if not ids:
            return [], []
        try:
            body = self.request('POST','/rest-services/published-data/publication/docdb/biblio', '\n'.join(ids).encode())
            records = parse_biblio(body,self.now().isoformat())
        except HTTPFailure as exc:
            if exc.status not in (400,404,413) and exc.code != 'SERVER.LimitedServerResources':
                raise
            if len(ids)==1:
                if exc.code == 'SERVER.LimitedServerResources':
                    self._defer('OPS retrieval resources unavailable',60)
                return [], ids
            mid = len(ids)//2
            a,ua = self.biblio(ids[:mid]); b,ub = self.biblio(ids[mid:])
            return a+b,ua+ub
        returned = {r['publication_id'] for r in records}
        missing = [pid for pid in ids if pid not in returned]
        if missing and len(ids)>1:
            unavailable = []
            for pid in missing:
                extra, absent = self.biblio([pid]); records.extend(extra); unavailable.extend(absent)
            return records, unavailable
        return records, missing

    def abstract(self, publication_id):
        return self.request('GET',f'/rest-services/published-data/publication/docdb/{publication_id}/abstract')
