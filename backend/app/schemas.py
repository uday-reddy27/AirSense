from pydantic import BaseModel, Field, ConfigDict

class Measurements(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    pm25: float=Field(ge=0,le=5000)
    pm10: float=Field(ge=0,le=10000)
    no2: float=Field(ge=0,le=10000)
    so2: float=Field(ge=0,le=10000)
    co: float=Field(ge=0,le=100000)
    o3: float=Field(ge=0,le=10000)
    temperature: float=Field(ge=-90,le=65)
    humidity: float=Field(ge=0,le=100)
    wind_speed: float=Field(ge=0,le=120)
    pressure: float=Field(ge=300,le=1150)

class ManualPrediction(BaseModel):
    city: str=Field(min_length=1,max_length=100)
    measurements: Measurements
