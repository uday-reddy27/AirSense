import json
import tempfile
import unittest

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from app.model import (
    CITIES,
    FEATURES,
    category,
    synthetic_data,
    train
)


class CategoryTests(unittest.TestCase):

    def test_category_boundaries(self):

        expected = {
            0: "Good",
            50: "Good",
            51: "Satisfactory",
            100: "Satisfactory",
            101: "Moderate",
            200: "Moderate",
            201: "Poor",
            300: "Poor",
            301: "Very poor",
            400: "Very poor",
            401: "Severe",
            500: "Severe"
        }

        for value, name in expected.items():

            with self.subTest(aqi=value):

                self.assertEqual(
                    category(value),
                    name
                )


class SyntheticDataTests(unittest.TestCase):

    def test_schema_and_ranges(self):

        data = synthetic_data(hours=24 * 10)

        self.assertEqual(
            set(data.city),
            set(CITIES)
        )

        for column in FEATURES + ["aqi"]:

            self.assertTrue(
                np.isfinite(data[column]).all(),
                column
            )

        self.assertTrue(
            data.aqi.between(0, 500).all()
        )

        self.assertTrue(
            data.humidity.between(0, 100).all()
        )

        self.assertFalse(
            data.duplicated(
                ["city", "timestamp"]
            ).any()
        )

    def test_same_seed_is_reproducible(self):

        first = synthetic_data(hours=24 * 5, seed=7)

        second = synthetic_data(hours=24 * 5, seed=7)

        self.assertTrue(first.equals(second))


class TrainingTests(unittest.TestCase):

    def setUp(self):

        self.directory = tempfile.TemporaryDirectory()

        self.addCleanup(self.directory.cleanup)

        self.root = Path(self.directory.name)

    def write_csv(self, frame, name="data.csv"):

        path = self.root / name

        frame.to_csv(path, index=False)

        return path

    def test_training_writes_model_and_report(self):

        csv = self.write_csv(
            synthetic_data(hours=24 * 20)
        )

        output = self.root / "model.joblib"

        info = train(csv, output)

        self.assertEqual(
            info["features"],
            FEATURES
        )

        self.assertEqual(
            info["training_source"],
            "user_csv"
        )

        self.assertEqual(
            info["horizon_hours"],
            24
        )

        for key in (
            "mae",
            "rmse",
            "r2",
            "persistence_mae"
        ):

            self.assertTrue(
                np.isfinite(info["metrics"][key]),
                key
            )

        bundle = joblib.load(output)

        self.assertEqual(
            bundle["info"]["features"],
            FEATURES
        )

        report = json.loads(
            output.with_suffix(".json").read_text()
        )

        self.assertEqual(
            report["metrics"],
            info["metrics"]
        )

    def test_missing_columns_are_rejected(self):

        csv = self.write_csv(
            synthetic_data(hours=48).drop(
                columns=["pm25"]
            )
        )

        with self.assertRaisesRegex(
            ValueError,
            "Missing columns"
        ):

            train(csv, self.root / "m.joblib")

    def test_duplicate_rows_are_rejected(self):

        data = synthetic_data(hours=48)

        csv = self.write_csv(
            pd.concat([data, data.iloc[[0]]])
        )

        with self.assertRaisesRegex(
            ValueError,
            "Duplicate"
        ):

            train(csv, self.root / "m.joblib")

    def test_out_of_range_labels_are_rejected(self):

        data = synthetic_data(hours=48)

        data.loc[data.index[0], "aqi"] = 900

        csv = self.write_csv(data)

        with self.assertRaisesRegex(
            ValueError,
            "0–500"
        ):

            train(csv, self.root / "m.joblib")

    def test_negative_measurements_are_rejected(self):

        data = synthetic_data(hours=48)

        data.loc[data.index[0], "pm25"] = -1

        csv = self.write_csv(data)

        with self.assertRaisesRegex(
            ValueError,
            "Invalid environmental"
        ):

            train(csv, self.root / "m.joblib")


if __name__ == "__main__":

    unittest.main()
