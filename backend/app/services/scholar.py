import hashlib
import re, httpx
from app.core.config import settings
from app.services import http_client

class ScholarError(RuntimeError): pass

def fetch(profile_url):
    if not profile_url: raise ScholarError('Google Scholar profile URL is not linked.')
    m=re.search(r'[?&]user=([^&]+)',profile_url)
    if not m: raise ScholarError('Google Scholar profile URL must contain a user= identifier.')
    if not settings.serpapi_api_key: raise ScholarError('SERPAPI_API_KEY is not configured for Google Scholar retrieval.')
    # Transient failures are retried with backoff by the shared client; the error
    # text for a terminal failure is unchanged.
    try:
        data=http_client.get_json(settings.scholar_provider_url,params={'engine':'google_scholar_author','author_id':m.group(1),'api_key':settings.serpapi_api_key},timeout=25,provider='google_scholar')
    except http_client.CircuitOpen as e:
        raise ScholarError(f'Google Scholar provider temporarily unavailable: {e}') from e
    except http_client.RetryExhausted as e:
        cause=e.cause
        response=getattr(cause,'response',None)
        if response is None and hasattr(cause,'status_code'):
            response=cause
        if response is not None:
            raise ScholarError(f'Google Scholar provider returned HTTP {response.status_code}.') from cause
        raise ScholarError(f'Google Scholar provider network error: {cause}') from cause
    if not isinstance(data,dict):
        raise ScholarError('Google Scholar returned an invalid response; existing values were retained.')
    author=data.get('author') or {}
    if not isinstance(author,dict):
        author={}
    cited_by=data.get('cited_by') or {}
    cited=cited_by.get('table',[]) if isinstance(cited_by,dict) else []
    metrics={}
    for item in cited:
        if not isinstance(item,dict):
            continue
        for key in ('citations','h_index','i10_index'):
            values=item.get(key)
            if not isinstance(values,dict) or 'all' not in values:
                continue
            try:
                value=int(values['all'])
            except (TypeError,ValueError):
                continue
            if value>=0:
                metrics[key]=value
    if not metrics:
        raise ScholarError('Google Scholar returned no usable citation metrics; existing values were retained.')
    pubs=[]
    articles=data.get('articles') or []
    if not isinstance(articles,list):
        articles=[]
    for article in articles[:50]:
        if not isinstance(article,dict):
            continue
        year=int(article['year']) if str(article.get('year','')).isdigit() else None
        title=article.get('title','')
        source_id=article.get('result_id') or hashlib.sha1(
            '|'.join((title,str(year or ''),article.get('publication') or '',article.get('link') or '')).encode()
        ).hexdigest()
        citations=article.get('cited_by')
        try:
            citations=int(citations) if citations is not None else None
        except (TypeError,ValueError):
            citations=None
        pubs.append({'id':'scholar:'+str(source_id),'title':title,'year':year,'journal':article.get('publication'),'citations':citations,'source':'google_scholar','url':article.get('link')})
    return {'name':author.get('name',''),'affiliation':author.get('affiliations',''),'metrics':metrics,'publications':pubs,'source_url':profile_url}
