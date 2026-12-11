"""Local-only Playwright visual QA. All API responses are synthetic fixtures.
Never point this script at production; no external provider calls are made.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright, expect

PAGES = [('Air quality','Air quality across India'), ('CPCB observations','Official ground-station data'), ('Satellite observations','Satellite observations'), ('Six-city overview','Six-city forecast overview'), ('24-hour forecast','Experimental 24-hour forecast'), ('Saved forecast map','Saved forecast map'), ('Manual prediction','Manual model prediction'), ('Monitoring & alerts','Monitoring & alerts'), ('Analytics','Forecast analytics'), ('History','Prediction history'), ('Model evaluation','Model evaluation')]
SIZES = [(1440,900),(1280,800),(768,1024),(390,844),(320,720)]
CITIES = ['Hyderabad','Delhi','Mumbai','Bengaluru','Chennai','Kolkata']
STAMP = datetime(2026,12,9,9,tzinfo=timezone.utc)


def local_origin(url):
    u = urlsplit(url)
    if u.scheme != 'http' or u.hostname not in ('localhost','127.0.0.1','::1') or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:
        raise ValueError('Use a local HTTP origin, e.g. http://localhost:5173')
    return f'{u.scheme}://{u.netloc}'


def estimate_fixture(stale=False):
    values = {'pm2_5':45,'pm10':72,'nitrogen_dioxide':28,'sulphur_dioxide':12,'carbon_monoxide':420,'ozone':112}
    def point(h,score,band):
        return dict(time=(STAMP+timedelta(hours=h)).isoformat(), aqi=score, range=band, category=('Moderate' if score is not None else 'Very poor to Severe' if band else None), dominant=['ozone'] if band else [], pollutants=[dict(pollutant=k, concentration=v, samples=8 if k in ('carbon_monoxide','ozone') else 24,hours=8 if k in ('carbon_monoxide','ozone') else 24,lower=118 if k=='ozone' else 40,upper=118 if k=='ozone' else 40) for k,v in values.items()])
    points=[(1,119,[119,119]),(3,123,[123,123]),(6,125,[125,125]),(12,110,[110,110]),(24,145,[145,145]),(48,None,[301,500]),(72,None,None)]
    return dict(source='QA FIXTURE — NOT LIVE',type='model-estimated Indian-scale AQI',resolution_km=45,model_grid={'latitude':17.4,'longitude':78.5},cache_status='stale-cache' if stale else 'cached',cache_age_seconds=1800 if stale else 10,current=point(0,118,[118,118]),forecasts=[dict(horizon_hours=h,**point(h,s,r)) for h,s,r in points],current_concentrations=values,missing_pollutants=['ammonia','lead'])


def fixture(path,state):
    if path=='/api/auth/status': return (503,dict(detail='QA fixture: AirSense is not ready.')) if state=='auth-error' else (200,dict(enabled=True,authenticated=False,public_access=True))
    if path=='/api/cities': return 200,dict(cities=CITIES,mode='demo')
    if path=='/api/nationwide/status': return 200,dict(configured=True,storage='shared-postgresql')
    if path=='/api/nationwide/search': return 200,dict(results=[] if state=='empty' else [dict(name='Hyderabad',state='Telangana',latitude=17.385,longitude=78.4867)])
    if path=='/api/nationwide/estimate': return (503,dict(detail='QA fixture: provider temporarily unavailable')) if state=='error' else (200,estimate_fixture(state=='stale'))
    if path=='/api/satellite/status': return 200,dict(configured=False,cloud_enabled=False,mode='prepared-snapshots',products=['NO2','CO','SO2','O3','HCHO'])
    if path=='/api/firms/status': return 200,dict(configured=False,mode='prepared-snapshots',regions=CITIES+['Warangal'])
    if path=='/api/openaq/nearby': return 503,dict(detail='QA fixture: ground-station provider unavailable')
    if path=='/api/openaq/status': return 200,dict(configured=False)
    # Deliberate degraded-state coverage, not successful scientific API tests.
    return 503,dict(detail='QA fixture: endpoint unavailable')


def overflow(page):
    return page.evaluate('''() => ({viewport: document.documentElement.clientWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth})''')


def assert_layout(page):
    metrics=overflow(page)
    assert max(metrics['document'],metrics['body'])<=metrics['viewport']+2, f'Horizontal page overflow: {metrics}'
    return metrics


def heading(page,name):
    expect(page.get_by_role('main').get_by_role('heading',name=name,level=1,exact=True)).to_be_visible(timeout=12000)


def navigate(page,label,title):
    menu=page.get_by_role('button',name='Open navigation',exact=True)
    if menu.is_visible(): menu.click()
    page.get_by_role('navigation',name='Workspace navigation').get_by_role('button',name=label,exact=True).filter(visible=True).click()
    heading(page,title)


def run(base,out,executable=None):
    out.mkdir(parents=True,exist_ok=True)
    report={'mode':'Synthetic local browser fixtures; no live data, no external map tiles.','checks':[]}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable)
        for width,height in SIZES:
            context=browser.new_context(viewport={'width':width,'height':height},device_scale_factor=1,color_scheme='light',reduced_motion='reduce',service_workers='block',locale='en-IN',timezone_id='Asia/Kolkata')
            state={'value':'normal'}
            estimate_requests=[]
            page=context.new_page()
            errors=[]
            page.on('pageerror',lambda exc: errors.append(str(exc)[:500]))
            def route(r):
                u=urlsplit(r.request.url)
                if f'{u.scheme}://{u.netloc}'!=base: return r.abort()
                if u.path.startswith('/api/'):
                    if u.path=='/api/nationwide/estimate': estimate_requests.append(u.query)
                    status,data=fixture(u.path,state['value']) if r.request.method=='GET' else (403,{'detail':'QA fixture: writes blocked'})
                    return r.fulfill(status=status,json=data)
                return r.continue_()
            context.route('**/*',route)
            def check(name,action):
                item={'viewport':f'{width}x{height}','check':name}
                try:
                    action(); item['result']='pass'
                except Exception as exc:
                    item.update(result='fail',error=str(exc)[:1000])
                    try: page.screenshot(path=str(out/f'{width}-{name}-FAIL.png'),animations='disabled',timeout=5000)
                    except Exception: pass
                report['checks'].append(item); print(f"{width} {name}: {item['result']}")
            def shot(name):
                assert_layout(page)
                page.screenshot(path=str(out/f'{width}-{name}.png'),full_page=True,animations='disabled',timeout=15000)
            def start():
                page.goto(base,wait_until='domcontentloaded',timeout=20000)
                heading(page,PAGES[0][1]); expect(page.get_by_role('button',name='Calculate AQI',exact=True)).to_be_visible()
                shot('home-light')
            check('home',start)
            if report['checks'][-1]['result']=='fail':
                context.close(); continue
            def theme():
                page.get_by_label('Color theme').select_option('dark'); expect(page.locator('html')).to_have_attribute('data-theme','dark'); shot('home-dark')
                page.reload(wait_until='domcontentloaded'); heading(page,PAGES[0][1]); expect(page.get_by_label('Color theme')).to_have_value('dark')
                page.get_by_label('Color theme').select_option('system'); expect(page.locator('html')).to_have_attribute('data-theme','light')
            check('theme',theme)
            def palette():
                page.get_by_role('button',name='Search workspaces (Control or Command K)',exact=True).click()
                dialog=page.get_by_role('dialog',name='Navigate AirSense'); expect(dialog).to_be_visible(); expect(dialog.get_by_label('Filter workspaces')).to_be_focused()
                shot('command-palette'); dialog.get_by_label('Filter workspaces').fill('satellite'); expect(dialog.get_by_role('button').filter(has_text='Satellite observations')).to_be_visible()
                page.keyboard.press('Escape'); expect(dialog).not_to_be_visible()
                expect(page.get_by_role('button',name='Search workspaces (Control or Command K)',exact=True)).to_be_focused()
                page.keyboard.press('Control+k'); expect(dialog).to_be_visible(); dialog.get_by_label('Filter workspaces').fill('satellite'); page.keyboard.press('Enter'); heading(page,'Satellite observations')
                expect(page.get_by_text('Satellite observations are unavailable on this server.',exact=False)).to_be_visible(); expect(page.get_by_role('button',name='Load satellite observations')).to_be_disabled(); shot('satellite-unavailable')
                navigate(page,*PAGES[0])
            check('command',palette)
            def latest_location():
                navigate(page,*PAGES[0])
                # Override geolocation only within this fixture page. No permission prompt
                # or real coordinates are requested; deliver an intentionally late result.
                page.evaluate("""() => {window.__qaGpsCallback=null; Object.defineProperty(navigator.geolocation,'getCurrentPosition',{configurable:true,value:success=>{window.__qaGpsCallback=success;}});} """)
                try:
                    page.get_by_role('button',name='Use my location (optional)',exact=True).click()
                    page.locator('.atlas-watchlist').get_by_role('button',name='Delhi',exact=True).click()
                    page.evaluate("""() => window.__qaGpsCallback({coords:{latitude:17.385,longitude:78.4867}})""")
                    expect(page.get_by_label('Latitude')).to_have_value('28.61390')
                    expect(page.get_by_label('Longitude')).to_have_value('77.20900')
                finally:
                    page.evaluate("""() => {delete navigator.geolocation.getCurrentPosition; delete window.__qaGpsCallback;}""")
            check('latest-location-intent',latest_location)
            def data_states():
                navigate(page,*PAGES[0]); search=page.get_by_label('Search an Indian place'); search.fill('Hyderabad'); page.get_by_role('button',name='Search',exact=True).click(); page.get_by_role('button',name='Hyderabad — Telangana').click(); search.fill('Delhi'); expect(page.get_by_role('group',name='Search results')).to_have_count(0); search.fill('Hyderabad')
                page.get_by_role('button',name='Calculate AQI',exact=True).click(); expect(page.locator('.studio-score')).to_have_text('118'); expect(page.get_by_role('heading',name='Model-based forecast')).to_be_visible(); shot('aqi-result')
                watch=page.locator('.atlas-watchlist'); expect(watch.get_by_text('118',exact=True)).to_be_visible(); expect(watch.get_by_text('Not queried',exact=True)).to_have_count(6)
                before=len(estimate_requests); watch.get_by_role('button',name='Delhi',exact=True).click(); expect(page.get_by_label('Latitude')).to_have_value('28.61390'); expect(page.locator('.studio-score')).to_have_text('Unavailable'); assert len(estimate_requests)==before, 'City selection must not fetch estimates automatically'; expect(watch.get_by_text('118',exact=True)).to_be_visible(); watch.get_by_role('button',name='Hyderabad',exact=True).click(); page.get_by_role('button',name='Calculate AQI',exact=True).click(); expect(page.locator('.studio-score')).to_have_text('118'); assert 'latitude=17.4&longitude=78.5' in estimate_requests[-1]; shot('watchlist')
                group=page.get_by_role('group',name='Choose forecast horizon'); group.get_by_role('button',name='+48h 301–500').click(); expect(group.get_by_role('button',name='+48h 301–500')).to_have_attribute('aria-pressed','true'); group.get_by_role('button',name='+48h 301–500').press('ArrowRight'); expect(group.get_by_role('button',name='+72h Unavailable')).to_be_focused(); expect(group.get_by_role('button',name='+72h Unavailable')).to_have_attribute('aria-pressed','true'); shot('forecast-missing'); group.get_by_role('button',name='+72h Unavailable').press('Home'); expect(group.get_by_role('button',name='Now 118')).to_be_focused(); expect(group.get_by_role('button',name='Now 118')).to_have_attribute('aria-pressed','true')
                state['value']='stale'; page.get_by_role('button',name='Calculate AQI',exact=True).click(); expect(page.get_by_text('Older cached provider data;',exact=False)).to_be_visible(); shot('stale-result')
                state['value']='error'; page.get_by_role('button',name='Calculate AQI',exact=True).click(); expect(page.get_by_role('alert').filter(has_text='QA fixture: provider temporarily unavailable')).to_be_visible(); shot('provider-error')
                state['value']='empty'; page.get_by_role('button',name='Search',exact=True).click(); expect(page.get_by_text('No indexed matches. Use map or coordinates.')).to_be_visible(); shot('empty-search'); state['value']='normal'
            check('nationwide-states',data_states)
            if width in (1440,390):
                for index,(label,title) in enumerate(PAGES):
                    def workspace(label=label,title=title,index=index):
                        navigate(page,label,title); shot(f'workspace-{index:02d}')
                    check(f'workspace-{index:02d}',workspace)
            def recovery():
                state['value']='auth-error'; page.reload(wait_until='domcontentloaded'); expect(page.get_by_text('QA fixture: AirSense is not ready.',exact=True)).to_be_visible(); shot('startup-error')
                state['value']='normal'; page.get_by_role('button',name='Retry connection').click(); heading(page,PAGES[0][1]); shot('startup-recovered')
            check('startup-recovery',recovery)
            report['checks'].append({'viewport':f'{width}x{height}','check':'uncaught-javascript-errors','result':'fail' if errors else 'pass','errors':errors})
            context.close()
        browser.close()
    (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    failed=sum(c['result']=='fail' for c in report['checks']); print(f'{len(report["checks"])-failed}/{len(report["checks"])} checks passed. Review screenshots manually; fixture checks do not certify cloud or visual fidelity.')
    return int(failed>0)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--base',default='http://localhost:5173'); parser.add_argument('--output',type=Path,default=Path('artifacts/ui-qa')); parser.add_argument('--chromium-executable',help='Optional local Chromium executable'); args=parser.parse_args()
    raise SystemExit(run(local_origin(args.base),args.output,args.chromium_executable))
