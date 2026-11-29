import os
from datetime import datetime,timezone
import math
import hashlib
import httpx
from fastapi import HTTPException
from .model import CITIES
from .schemas import Measurements

BASE='https://api.openweathermap.org'
KEY=os.getenv('OPENWEATHER_API_KEY','').strip()
MODE=os.getenv('DATA_MODE','demo').lower()

def demo(city):
    matches=[(k,v) for k,v in CITIES.items() if k.casefold()==city.strip().casefold()]
    if not matches: raise HTTPException(404,'Demo cities: '+', '.join(CITIES))
    name,(lat,lon,base)=matches[0]
    now=datetime.now(timezone.utc)
    phase=now.timestamp()/3600
    offset=int(hashlib.sha256(name.encode()).hexdigest()[:4],16)%50
    pm=max(5,base+14*math.sin(phase/9+offset))
    m=Measurements(pm25=round(pm,1),pm10=round(pm*1.65+15,1),no2=round(pm*.48+6,1),so2=round(pm*.18+3,1),co=round(pm*12+150,1),o3=round(35+12*math.sin(phase/4),1),temperature=round(27+5*math.sin(phase/4),1),humidity=62,wind_speed=2.5,pressure=1010)
    return dict(city=name,coordinates=dict(lat=lat,lon=lon),source='demo',observed_at=now.isoformat(),measurements=m.model_dump(),provider_aqi=None,weather='Simulated conditions')

async def live(city):
    if not KEY: raise HTTPException(503,'Live mode requires OPENWEATHER_API_KEY')
    async with httpx.AsyncClient(timeout=12) as client:
        async def fetch(path,params):
            try:
                r=await client.get(BASE+path,params={**params,'appid':KEY}); r.raise_for_status(); return r.json()
            except httpx.HTTPStatusError as e:
                raise HTTPException(503 if e.response.status_code in (401,403,429) else 502,'OpenWeather request failed; check API key, access and quota') from None
            except (httpx.RequestError,ValueError): raise HTTPException(502,'OpenWeather unavailable or invalid response') from None
        import asyncio
        places=await fetch('/geo/1.0/direct',{'q':city,'limit':1})
        if not places: raise HTTPException(404,'City not found; try city,country code')
        try:
            loc=places[0]; coords={k:loc[k] for k in ('lat','lon')}
            w,a=await asyncio.gather(fetch('/data/2.5/weather',{**coords,'units':'metric'}),fetch('/data/2.5/air_pollution',coords))
            item=a['list'][0]; p=item['components']; main=w['main']
            m=Measurements(pm25=p['pm2_5'],pm10=p['pm10'],no2=p['no2'],so2=p['so2'],co=p['co'],o3=p['o3'],temperature=main['temp'],humidity=main['humidity'],wind_speed=w['wind']['speed'],pressure=main['pressure'])
            return dict(city=f"{loc['name']}, {loc['country']}",coordinates=coords,source='openweather',observed_at=datetime.fromtimestamp(item['dt'],timezone.utc).isoformat(),measurements=m.model_dump(),provider_aqi=item['main']['aqi'],weather=w['weather'][0]['description'])
        except (KeyError,IndexError,TypeError,ValueError): raise HTTPException(502,'Incomplete or invalid OpenWeather measurements') from None

async def get_observation(city):
    if MODE=='demo': return demo(city)
    if MODE=='live': return await live(city)
    raise HTTPException(503,'DATA_MODE must be demo or live')
