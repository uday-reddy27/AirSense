
import unittest
import tempfile

from pathlib import Path

import pandas as pd
import numpy as np

from app.historical import (
    proxy,
    pollution_frame
)

from app.train_historical import (
    prepare,
    split,
    HORIZON
)

from app.model import synthetic_data


class HistoricalTests(unittest.TestCase):

    def test_proxy_windows_and_co_units(self):

        index = pd.date_range(
            "2025-01-01",
            periods=48,
            freq="h",
            tz="UTC"
        )

        df = pd.DataFrame(
            {
                "pm25": 30.0,
                "pm10": 50.0,
                "no2": 40.0,
                "so2": 40.0,
                "co": 2000.0,
                "o3": 50.0
            },
            index=index
        )

        result = proxy(df)

        self.assertTrue(
            result.iloc[:23].isna().all()
        )

        self.assertEqual(
            result.iloc[23],
            100.0
        )

        df.loc[index[30], "pm25"] = np.nan

        self.assertTrue(
            np.isnan(proxy(df).iloc[-1])
        )

    def test_pollution_parse(self):

        result = pollution_frame([
            {
                "dt": 1735689600,

                "components": {
                    "pm2_5": 20,
                    "pm10": 40,
                    "no2": 10,
                    "so2": 5,
                    "co": 300,
                    "o3": 30
                }
            }
        ])

        self.assertEqual(
            result.iloc[0].pm25,
            20
        )

    def test_exact_horizon_and_purge(self):

        with tempfile.TemporaryDirectory() as directory:

            path = Path(directory) / "test.csv"

            df = synthetic_data(
                hours=24 * 45
            )

            df = df[
                df.city == "Hyderabad"
            ]

            df.to_csv(
                path,
                index=False
            )

            data = prepare(path)

            train, val, test, a, b = split(data)

            self.assertLess(
                train.timestamp.max() + HORIZON,
                a
            )

            self.assertLess(
                val.timestamp.max() + HORIZON,
                b
            )

            self.assertGreaterEqual(
                test.timestamp.min(),
                b
            )

            original = df.set_index(
                "timestamp"
            ).aqi

            self.assertAlmostEqual(
                data.iloc[0].target,
                original.loc[
                    data.iloc[0].timestamp + HORIZON
                ]
            )


if __name__ == "__main__":

    unittest.main()