"""Headless public-page preview. No logins, no contact, no cloud service."""
import asyncio, json, socket, ipaddress, urllib.parse, sys, os
from crawl4ai import AsyncWebCrawler, BrowserConfig,CrawlerRunConfig,CacheMode
def public_host(host):
    if not host or host.lower() in ('localhost','localhost.localdomain'):return False
    try:
        addresses={x[4][0] for x in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
        return bool(addresses) and all(ipaddress.ip_address(a.split('%')[0]).is_global for a in addresses)
    except Exception:return False
async def preview(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443) or u.query or u.fragment or not public_host(u.hostname):
        raise ValueError('Enter a direct public HTTPS page URL, without query, login, or private host.')
    async with AsyncWebCrawler(config=BrowserConfig(headless=True,verbose=False)) as crawler:
        async def setup(page,**kwargs):
            async def guard(route):
                p=urllib.parse.urlsplit(route.request.url)
                if p.scheme=='https' and p.hostname==u.hostname and not p.username and not p.password and p.port in (None,443):
                    await route.continue_()
                else:await route.abort()
            await page.route('**/*',guard)
            return page
        crawler.crawler_strategy.set_hook('on_page_context_created',setup)
        r=await crawler.arun(url=url,config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS,check_robots_txt=True))
        text=getattr(r.markdown,'raw_markdown',str(r.markdown or ''))
        return {'url':url,'success':bool(r.success),'http_status':r.status_code,'excerpt':text[:12000],'status':'Read-only public-page preview; no messages, login, or data uploads. Respect robots.txt and site terms.'}
if __name__=='__main__':
    try: print('RESULT:'+json.dumps(asyncio.run(preview(sys.argv[1]))))
    except Exception as e: print('RESULT:'+json.dumps({'success':False,'status':str(e)}));sys.exit(1)
