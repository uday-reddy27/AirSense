import os
from datetime import datetime,timezone
import math
import hashlib
import httpx
from fastapi import HTTPException
from .model import CITIES
from .schemas import Measurements
from .provider_cache import ProviderFailure, cache_key, provider_cache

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
    if not KEY:
        raise HTTPException(503, 'Live mode requires OPENWEATHER_API_KEY')
    city = ','.join(' '.join(part.split()) for part in city.split(','))
    if not city or not city.split(',')[0]:
        raise HTTPException(422, 'City cannot be blank')
    cache = provider_cache()
    normalized = city.casefold()

    async def load():
        async with httpx.AsyncClient(timeout=12) as client:
            async def fetch(path, params):
                return await cache.fetch_async(client, path, {**params, 'appid': KEY})

            async def geocode():
                places = await fetch('/geo/1.0/direct', {'q': city, 'limit': 1})
                if isinstance(places, list) and not places:
                    raise HTTPException(404, 'City not found; try city,country code')
                try:
                    loc = places[0]
                    lat, lon = float(loc['lat']), float(loc['lon'])
                    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                        raise ValueError('Invalid coordinates')
                    if not isinstance(loc['name'], str) or not isinstance(loc['country'], str):
                        raise ValueError('Invalid location')
                    return {'lat': lat, 'lon': lon, 'name': loc['name'], 'country': loc['country']}
                except (KeyError, IndexError, TypeError, ValueError):
                    raise ProviderFailure(502, 'Invalid OpenWeather location', True) from None

            loc = await cache.geocode(cache_key('geo', normalized), geocode)
            coords = {k: loc[k] for k in ('lat', 'lon')}
            # Sequential calls avoid orphaned upstream requests after a failure.
            w = await fetch('/data/2.5/weather', {**coords, 'units': 'metric'})
            a = await fetch('/data/2.5/air_pollution', coords)
            try:
                item = a['list'][0]; p = item['components']; main = w['main']
                m = Measurements(pm25=p['pm2_5'],pm10=p['pm10'],no2=p['no2'],so2=p['so2'],co=p['co'],o3=p['o3'],temperature=main['temp'],humidity=main['humidity'],wind_speed=w['wind']['speed'],pressure=main['pressure'])
                aqi = item['main']['aqi']
                if aqi not in (1, 2, 3, 4, 5) or not isinstance(w['weather'][0]['description'], str):
                    raise ValueError('Invalid weather values')
                return dict(city=f"{loc['name']}, {loc['country']}",coordinates=coords,source='openweather',observed_at=datetime.fromtimestamp(item['dt'],timezone.utc).isoformat(),measurements=m.model_dump(),provider_aqi=aqi,weather=w['weather'][0]['description'])
            except (KeyError,IndexError,TypeError,ValueError,OverflowError,OSError):
                raise ProviderFailure(502,'Incomplete or invalid OpenWeather measurements', True) from None

    return await cache.observation(cache_key('observation', normalized), load)

async def get_observation(city):
    if MODE=='demo': return demo(city)
    if MODE=='live': return await live(city)
    raise HTTPException(503,'DATA_MODE must be demo or live')
