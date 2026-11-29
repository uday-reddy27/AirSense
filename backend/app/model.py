"""Train on hourly observations and predict the AQI label 24 hours later."""
import argparse
import json
import os
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from xgboost import XGBRegressor

FEATURES = ['pm25','pm10','no2','so2','co','o3','temperature','humidity','wind_speed','pressure']
MODEL_PATH = Path(os.getenv('MODEL_PATH', str(Path(__file__).resolve().parents[1] / 'models' / 'aqi.joblib')))
CITIES = {'Hyderabad': (17.385,78.4867,55), 'Delhi': (28.6139,77.209,105), 'Mumbai': (19.076,72.8777,39), 'Bengaluru': (12.9716,77.5946,35), 'Chennai': (13.0827,80.2707,32), 'Kolkata': (22.5726,88.3639,68)}

def category(aqi):
    return next(name for limit,name in [(50,'Good'),(100,'Satisfactory'),(200,'Moderate'),(300,'Poor'),(400,'Very poor'),(500,'Severe')] if aqi <= limit)

def synthetic_data(hours=24*180, seed=42):
    """Illustrative simulation, not a real pollution dataset or official AQI."""
    rng=np.random.default_rng(seed)
    rows=[]
    ts=pd.date_range('2024-01-01',periods=hours,freq='h',tz='UTC')
    t=np.arange(hours)
    for city,(_,_,base) in CITIES.items():
        noise=np.zeros(hours)
        for i in range(1,hours): noise[i]=.975*noise[i-1]+rng.normal(0,4)
        wind=np.clip(2.5+1.2*np.sin(t/37)+rng.normal(0,.45,hours),.1,12)
        pm=np.clip(base+noise+15*np.cos(t/115)+9*np.sin(t*2*np.pi/24)-4*wind,3,350)
        pm10=pm*1.65+rng.uniform(5,30,hours)
        no2=np.clip(pm*.48+rng.normal(6,5,hours),1,None)
        so2=np.clip(pm*.18+rng.normal(3,2,hours),1,None)
        co=np.clip(pm*12+rng.normal(150,60,hours),20,None)
        o3=np.clip(35+12*np.sin(t*2*np.pi/24)+rng.normal(0,5,hours),1,None)
        temp=27+5*np.sin(t*2*np.pi/24)+rng.normal(0,1.5,hours)
        hum=np.clip(61-2*(temp-27)+rng.normal(0,5,hours),15,100)
        pressure=1010+5*np.sin(t/70)+rng.normal(0,1,hours)
        rolling=pd.Series(pm).rolling(24,min_periods=24).mean().to_numpy()
        # Demonstration label derived from a PM2.5-only illustrative piecewise scale.
        aqi=np.interp(rolling,[0,30,60,90,120,250,400],[0,50,100,200,300,400,500])
        rows.append(pd.DataFrame(dict(timestamp=ts,city=city,pm25=pm,pm10=pm10,no2=no2,so2=so2,co=co,o3=o3,temperature=temp,humidity=hum,wind_speed=wind,pressure=pressure,aqi=aqi)))
    return pd.concat(rows,ignore_index=True).dropna()

def train(csv=None, output=MODEL_PATH):
    df=pd.read_csv(csv) if csv else synthetic_data()
    required=['timestamp','city','aqi',*FEATURES]
    if missing:=set(required)-set(df.columns): raise ValueError(f'Missing columns: {sorted(missing)}')
    df=df[required].copy(); df['timestamp']=pd.to_datetime(df.timestamp,utc=True,errors='raise')
    for col in ['aqi',*FEATURES]: df[col]=pd.to_numeric(df[col],errors='coerce')
    df=df.replace([np.inf,-np.inf],np.nan).dropna()
    if df.duplicated(['city','timestamp']).any(): raise ValueError('Duplicate city/timestamp rows')
    if not df.aqi.between(0,500).all(): raise ValueError('AQI labels must be within 0–500')
    if (df[['pm25','pm10','no2','so2','co','o3','wind_speed']]<0).any().any() or not df.humidity.between(0,100).all() or (df.pressure<=0).any(): raise ValueError('Invalid environmental measurements')
    future=df[['city','timestamp','aqi']].rename(columns={'aqi':'target'})
    future['timestamp']-=pd.Timedelta(hours=24)
    df=df.merge(future,on=['city','timestamp']).sort_values('timestamp')
    if len(df)<200: raise ValueError('Need at least 200 valid matched 24-hour examples')
    cutoff=df.timestamp.quantile(.8)
    train_df=df[df.timestamp+pd.Timedelta(hours=24)<cutoff]
    test_df=df[df.timestamp>=cutoff]
    if len(train_df)<100 or len(test_df)<30: raise ValueError('Insufficient time coverage for purged holdout')
    model=XGBRegressor(n_estimators=260,max_depth=5,learning_rate=.05,subsample=.85,colsample_bytree=.85,objective='reg:squarederror',random_state=42,n_jobs=2,tree_method='hist')
    model.fit(train_df[FEATURES],train_df.target)
    pred=np.clip(model.predict(test_df[FEATURES]),0,500)
    metrics=dict(mae=float(mean_absolute_error(test_df.target,pred)),rmse=float(mean_squared_error(test_df.target,pred)**.5),r2=float(r2_score(test_df.target,pred)),persistence_mae=float(mean_absolute_error(test_df.target,test_df.aqi)),train_rows=len(train_df),test_rows=len(test_df),test_start=str(cutoff))
    info=dict(training_source='user_csv' if csv else 'synthetic_demo',horizon_hours=24,features=FEATURES,metrics=metrics,feature_importance={k:float(v) for k,v in zip(FEATURES,model.feature_importances_)},label='User-supplied AQI (verify standard and data quality)' if csv else 'Simulated PM2.5-based illustrative AQI, not official CPCB AQI')
    output=Path(output); output.parent.mkdir(parents=True,exist_ok=True)
    joblib.dump({'model':model,'info':info},output)
    output.with_suffix('.json').write_text(json.dumps(info,indent=2))
    return info

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--csv'); p.add_argument('--output',type=Path,default=MODEL_PATH); p.add_argument('--export-demo',type=Path)
    args=p.parse_args()
    if args.export_demo: synthetic_data().to_csv(args.export_demo,index=False)
    print(json.dumps(train(args.csv,args.output),indent=2))
