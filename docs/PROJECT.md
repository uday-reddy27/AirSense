# Project synopsis

**Problem statement:** Air pollution data is distributed across sources, making it difficult to interpret environmental conditions and anticipate changes. AirSense integrates environmental measurements and machine learning into an accessible dashboard for monitoring and forecasting.

**Objective:** Predict the 0–500 AQI label 24 hours ahead from six pollutant and four weather features; provide current measurements, prediction history and model performance information through an interactive web application.

**Methodology:** Data acquisition → schema validation and preprocessing → timestamp-aligned target creation → chronological training and evaluation → model serialization → FastAPI inference → PostgreSQL history → React visualization.

**Stack:** Python, JavaScript, React.js, FastAPI, XGBoost, Scikit-learn, Pandas, NumPy, PostgreSQL, Tailwind CSS, Recharts, REST APIs, OpenWeather API, Docker, AWS (deployment guide).

**Database:** `predictions` table stores id, city, created_at, target_at, aqi, category, source, model_source, measurements (JSON). `created_at` and city are indexed. A timestamp-based model target is distinguished from the generation timestamp.

**Demonstration sequence:** Start the app; search Delhi; compare its forecast and pollutants with Hyderabad; refresh twice to populate a chart; run a manual prediction; view history; inspect model metrics; show `/docs`; explain the synthetic dataset limitation and real-data retraining path.

**Resume description (only claim verified work):** Developed a full-stack AQI forecasting and monitoring prototype using React, FastAPI and XGBoost. Integrated a weather/pollution API adapter, input validation, 24-hour model inference, persistent prediction history and interactive analytics. Configured Docker Compose with PostgreSQL and documented AWS EC2 deployment. Replace prototype wording only after training and validating on real data and successfully deploying.
