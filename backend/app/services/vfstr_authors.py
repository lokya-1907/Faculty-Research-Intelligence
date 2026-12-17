import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
import httpx
from app.services import db


SORT_OPTIONS = {'name_az','name_za','google_scholar_citations','scopus_citations','google_scholar_h_index','scopus_h_index','google_scholar_i10_index','publications','citations','h_index'}
OFFICIAL_CSE_URL = 'https://vignan.ac.in/departments/deptpeople.php?deptid=sch3_dept1&school=sch3&deptnm=CSE'
OFFICIAL_SOURCE_NAME = 'Official VFSTR CSE faculty directory'
VFSTR_INSTITUTION = "Vignan's Foundation for Science, Technology and Research"


class DirectorySourceError(RuntimeError):
    pass


class _FacultyCardParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.records=[]
        self.unparsed_cards=0
        self._div_depth=0
        self._card_depth=None
        self._card=None
        self._capture=None

    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=='div':
            self._div_depth+=1
            classes=(attrs.get('class') or '').split()
            if 'faculty-card' in classes:
                self._card_depth=self._div_depth
                self._card={'name':[],'designation':[],'interests':[],'photo_url':None}
        if self._card is not None and tag=='img' and not self._card.get('photo_url'):
            self._card['photo_url']=attrs.get('src')
        elif self._card is not None and tag=='p':
            classes=(attrs.get('class') or '').split()
            self._capture={
                'aboutus-div-56':'name',
                'faculty-branch':'designation',
                'faculty-interest':'interests',
            }.get(next((item for item in classes if item in {'aboutus-div-56','faculty-branch','faculty-interest'}),''))
        elif self._card is not None and tag=='br' and self._capture=='interests':
            self._card['interests'].append('\n')

    def handle_data(self, data):
        if self._card is not None and self._capture:
            self._card[self._capture].append(data)

    def handle_endtag(self, tag):
        if tag=='p':
            if self._capture=='interests':
                self._card['interests'].append('\n')
            self._capture=None
        if tag=='div':
            if self._card is not None and self._div_depth==self._card_depth:
                self._finish_card()
            self._div_depth=max(0,self._div_depth-1)

    def _finish_card(self):
        text=lambda field: re.sub(r'\s+',' ',''.join(self._card[field])).strip()
        name=text('name')
        if name:
            interests=[]
            for value in re.split(r'[\n;]+',''.join(self._card['interests'])):
                value=re.sub(r'(?i)^\s*(?:e-?mail)\s*:\s*','',value).strip()
                value=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}','',value)
                value=re.sub(r'\s+',' ',value).strip(' ,;:-')
                if value and value.casefold() not in {interest.casefold() for interest in interests}:
                    interests.append(value)
            self.records.append({
                'raw_name':name,
                'designation':text('designation'),
                'research_interests':interests,
                'photo_url':self._card.get('photo_url'),
            })
        else:
            self.unparsed_cards+=1
        self._card=None
        self._card_depth=None
        self._capture=None


class OfficialVFSTRCSERosterProvider:
    source_url=OFFICIAL_CSE_URL

    def __init__(self, http_get=None):
        self.http_get=http_get or httpx.get
        self.unparsed_cards=0

    @staticmethod
    def _display_name(raw_name):
        cleaned=re.sub(r'\s+',' ',raw_name).strip()
        match=re.match(r'(?i)^(dr|mr|mrs|ms)\s*\.\s*(.*)$',cleaned)
        if match:
            prefix=match.group(1).capitalize()+'.'
            cleaned=match.group(2).lstrip(' .')
        else:
            prefix=''
        display=cleaned.title()
        return (prefix+' '+display).strip()

    @staticmethod
    def _display_designation(value):
        if not value:
            return None
        designation=re.sub(r'\s+',' ',value).strip().title()
        return re.sub(r'\bCse\b','CSE',designation)

    def fetch_authors(self):
        try:
            response=self.http_get(self.source_url,timeout=45,follow_redirects=True,headers={'User-Agent':'ResearchPulse/1.0 (VFSTR directory import)'})
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise DirectorySourceError(f'Official VFSTR CSE directory request failed: {error}') from error
        parser=_FacultyCardParser()
        parser.feed(response.text)
        self.unparsed_cards=parser.unparsed_cards
        if not parser.records:
            raise DirectorySourceError('Official VFSTR CSE directory returned no parseable faculty cards; existing records were left unchanged.')
        return [{
            'name':self._display_name(record['raw_name']),
            'institution':VFSTR_INSTITUTION,
            'department':'CSE',
            'designation':self._display_designation(record['designation']),
            'campus':'Vadlamudi',
            'research_interests':record['research_interests'] or None,
            'photo_url':urljoin(self.source_url,record.get('photo_url') or '') or None,
            'source':OFFICIAL_SOURCE_NAME,
            'source_url':self.source_url,
            'verified':True,
        } for record in parser.records]


def _is_vfstr_affiliation(value):
    normalized=re.sub(r'[^a-z0-9]+',' ',(value or '').lower()).strip()
    return 'vfstr' in normalized or all(token in normalized for token in ('vignan', 'foundation', 'technology', 'research'))


def _validate_source_record(record):
    name=(record.get('name') or '').strip()
    institution=(record.get('institution') or '').strip()
    source=(record.get('source') or '').strip()
    source_url=(record.get('source_url') or '').strip()
    parsed=urlparse(source_url)
    if not name or not institution:
        raise DirectorySourceError('Directory records require a name and institution.')
    if not _is_vfstr_affiliation(institution):
        raise DirectorySourceError('Directory records must have a verifiable VFSTR institution association.')
    if not record.get('verified') or not source or parsed.scheme not in {'http', 'https'} or not parsed.netloc:
        raise DirectorySourceError('Directory records require a verified flag, named source, and source URL.')
    if record.get('faculty_id') and not db.get_faculty(record['faculty_id']):
        raise DirectorySourceError('Linked ResearchPulse faculty profile does not exist.')


def upsert_verified_author(record):
    """Persist an author only when an upstream provider supplies verifiable provenance."""
    _validate_source_record(record)
    scopus_id=(record.get('scopus_author_id') or '').strip()
    stable_key=scopus_id or '|'.join((record['name'].strip().casefold(),record['institution'].strip().casefold(),record['source_url'].strip()))
    author_id='vfstr_'+hashlib.sha256(stable_key.encode()).hexdigest()[:20]
    values={**record,'id':author_id,'name':record['name'].strip(),'institution':record['institution'].strip()}
    for field in ('faculty_id','department','designation','school','campus','scopus_author_id','orcid','profile_url'):
        value=values.get(field)
        values[field]=value.strip() or None if isinstance(value,str) else value
    return db.upsert_vfstr_author(values)


def open_profile(author_id):
    author=db.vfstr_author(author_id)
    if not author:
        return None
    faculty_id=author.get('faculty_id')
    linked=bool(faculty_id and db.get_faculty(faculty_id))
    external_matches=[]
    for field in ('scopus_author_id','google_scholar_url'):
        value=author.get(field)
        if value:
            matches=db.matching_faculty_ids(field,value)
            if len(matches)>1:
                raise DirectorySourceError(f'Multiple faculty profiles match this verified {field}.')
            external_matches.extend(matches)
    if len(set(external_matches))>1:
        raise DirectorySourceError('Verified Scopus and Google Scholar identifiers point to different faculty profiles.')
    if linked and external_matches and external_matches[0]!=faculty_id:
        raise DirectorySourceError('A verified provider identifier points to a different linked faculty profile.')
    if not linked:
        if external_matches:
            faculty_id=external_matches[0]
        else:
            matches=db.faculty_ids_by_name_and_institution(author['name'],author['institution'])
            if len(matches)>1:
                raise DirectorySourceError('Multiple faculty profiles match this verified directory author.')
            faculty_id=matches[0] if matches else 'fac_vfstr_'+hashlib.sha256(author['id'].encode()).hexdigest()[:16]
    db.upsert_faculty({
        'id':faculty_id,
        'name':author['name'],
        'institution':author['institution'],
        'department':author.get('department') or '',
        'designation':author.get('designation') or '',
        'orcid':author.get('orcid'),
        'scopus_author_id':author.get('scopus_author_id'),
        'scopus_profile_url':author.get('scopus_profile_url'),
        'google_scholar_url':author.get('google_scholar_url'),
        'research_interests':author.get('research_interests'),
        'photo_url':author.get('photo_url'),
    })
    db.link_vfstr_author_profile(author['id'],faculty_id)
    return faculty_id

def current_faculty_ids():
    return db.current_vfstr_faculty_ids(OFFICIAL_SOURCE_NAME)


def list_authors(search='', department='', school='', designation='', research_area='', has_google_scholar=None, has_scopus=None, data_status='', sort='name_az', page=1, page_size=24):
    if sort not in SORT_OPTIONS:
        sort='name_az'
    page=max(1,page)
    page_size=min(max(1,page_size),100)
    rows,total=db.vfstr_authors(search=search,department=department,school=school,designation=designation,research_area=research_area,has_google_scholar=has_google_scholar,has_scopus=has_scopus,data_status=data_status,sort=sort,limit=page_size,offset=(page-1)*page_size)
    # Keep imported spreadsheet values as a dated fallback. Live provider
    # metrics below take precedence whenever a successful sync is available.
    for author in rows:
        snapshot_date=author.get('metrics_date')
        scholar_snapshot={key:author.get(key) for key in (
            'google_scholar_citations','google_scholar_h_index','google_scholar_i10',
        )}
        scopus_snapshot={key:author.get(key) for key in (
            'scopus_citations','scopus_h_index',
        )}
        has_scholar_snapshot=any(value is not None for value in scholar_snapshot.values())
        has_scopus_snapshot=any(value is not None for value in scopus_snapshot.values())
        author['google_scholar_metrics_at']=snapshot_date if has_scholar_snapshot else None
        author['google_scholar_metric_source']='vfstr_cse_dataset' if has_scholar_snapshot else None
        author['scopus_metrics_at']=snapshot_date if has_scopus_snapshot else None
        author['scopus_metric_source']='vfstr_cse_dataset' if has_scopus_snapshot else None
        author['google_scholar_sync_status']=None
        author['google_scholar_sync_message']=None
        author['google_scholar_last_attempt_at']=None
        author['scopus_sync_status']=None
        author['scopus_sync_message']=None
        author['scopus_last_attempt_at']=None
        faculty_id=author.get('faculty_id')
        if not faculty_id:
            continue
        sync_statuses=db.latest_sync_statuses(faculty_id)
        for source, prefix in (('google_scholar','google_scholar'),('scopus_search','scopus')):
            sync=sync_statuses.get(source)
            if sync:
                author[f'{prefix}_sync_status']=sync['status']
                author[f'{prefix}_sync_message']=sync['message']
                author[f'{prefix}_last_attempt_at']=sync['synced_at']
        latest={metric['source']:metric for metric in db.latest_metrics(faculty_id)
                if metric.get('status')=='ok'}
        scholar=latest.get('google_scholar')
        if scholar:
            live={
                'google_scholar_citations':scholar.get('citations'),
                'google_scholar_h_index':scholar.get('h_index'),
                'google_scholar_i10':scholar.get('i10_index'),
            }
            for key,value in live.items():
                if value is not None:
                    author[key]=value
            author['google_scholar_metrics_at']=scholar.get('captured_at')
            used_snapshot=any(value is None and scholar_snapshot[key] is not None for key,value in live.items())
            author['google_scholar_metric_source']='mixed' if used_snapshot else 'google_scholar'
        scopus=latest.get('scopus_search')
        if scopus:
            live={'scopus_citations':scopus.get('citations'),'scopus_h_index':scopus.get('h_index')}
            for key,value in live.items():
                if value is not None:
                    author[key]=value
            author['scopus_metrics_at']=scopus.get('captured_at')
            used_snapshot=any(value is None and scopus_snapshot[key] is not None for key,value in live.items())
            author['scopus_metric_source']='mixed' if used_snapshot else 'scopus_search'
    return {
        'authors':rows,
        'total':total,
        'page':page,
        'page_size':page_size,
        'last_updated':db.vfstr_authors_last_updated(),
    }


def get_author(author_id):
    return db.vfstr_author(author_id)


def departments():
    return db.vfstr_author_departments()


def refresh_from_provider(provider):
    """Provider hook. A failure never clears or overwrites stored directory rows."""
    try:
        records=provider.fetch_authors()
    except Exception as error:
        return {
            'status':'error','records_found':0,'updated':0,'failed_records':[],
            'unparsed_cards':getattr(provider,'unparsed_cards',0),'error_message':str(error),
        }
    updated=0
    profiles_linked=0
    failures=[]
    ids_by_source={}
    failed_sources=set()
    for record in records:
        source=record.get('source') or ''
        try:
            author_id=upsert_verified_author(record)
            updated+=1
            ids_by_source.setdefault(source,[]).append(author_id)
            if open_profile(author_id):
                profiles_linked+=1
            else:
                raise DirectorySourceError('Verified directory profile could not be opened.')
        except Exception as error:
            failed_sources.add(source)
            failures.append({'name':record.get('name') or 'Name unavailable','error':str(error)})
    for source,author_ids in ids_by_source.items():
        if source and source not in failed_sources:
            db.set_vfstr_roster_current(source,author_ids)
    return {
        'status':'partial' if failures else 'ok',
        'records_found':len(records),
        'updated':updated,
        'profiles_linked':profiles_linked,
        'failed_records':failures,
        'unparsed_cards':getattr(provider,'unparsed_cards',0),
        'error_message':None,
    }
