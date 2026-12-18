from dataclasses import replace
import json
from pathlib import Path
from statistics import fmean
import unittest

from ant.n2.cell import Cell, Rule
from ant.n2.controls import Comparisons, DelayedN0, F
from ant.n2.diagnose import replay
from ant.n2.experiment import evaluate, paired_interval, recovery, scores, stream


CONFIG = json.loads((Path(__file__).parents[1] / "configs/n2-pilot.json").read_text())
RULE = Rule(**CONFIG["cell"])


class TestCell(unittest.TestCase):
    def test_next_outcome_only(self):
        cell = Cell(RULE, 7)
        with self.assertRaises(RuntimeError):
            cell.observe(1)
        first = cell.forecast(1)
        self.assertEqual((first.tick, first.winner, first.probability), (0, None, 0.5))
        self.assertEqual(cell.clusters[1].observations, 0)
        with self.assertRaises(RuntimeError):
            cell.forecast(2)
        cell.observe(1)
        second = cell.forecast(1)
        self.assertEqual((second.tick, second.winner, second.probability), (1, None, 2 / 3))
        cell.observe(0)
        self.assertEqual((cell.clusters[1].observations, cell.clusters[1].successes), (2, 1))
        self.assertEqual(first.probability, 0.5)

    def test_evicted_pending_id_is_not_reused(self):
        cell = Cell(replace(RULE, capacity=1, proposals=1), 13)
        original = cell.forecast(1).active[0][1]
        cell.observe(1)
        cell.forecast(3)
        cell.observe(0)
        self.assertEqual((cell.evictions, cell.cancelled), (1, 1))
        cell.forecast(1)
        self.assertGreater(cell.clusters[1].uid, original)
        self.assertEqual(cell.clusters[1].observations, 0)
        cell.observe(0)
        self.assertEqual(cell.clusters[1].successes, 0)

    def test_support_and_id_tie_break(self):
        cell = Cell(RULE, 0, fixed=[2, 1])
        for tick in range(8):
            forecast = cell.forecast(3)
            self.assertIsNone(forecast.winner)
            cell.observe(1)
        cell.forecast(0)
        cell.observe(0)
        forecast = cell.forecast(3)
        self.assertEqual((forecast.winner, forecast.support), (0, 8))
        self.assertEqual(forecast.probability, 0.9)

    def test_frozen_copy_and_delayed_n0(self):
        controls = Comparisons(CONFIG, 2)
        controls.forecast(63)
        self.assertEqual(controls.n0.space.time, 0)
        controls.observe(1)
        controls.freeze()
        for _ in range(10):
            controls.forecast(63)
            controls.observe(0)
        self.assertEqual(controls.frozen.background.observations, 1)
        self.assertEqual(controls.cell.background.observations, 11)
        self.assertEqual(controls.n0.space.time, 11)
        adapter = DelayedN0()
        for _ in range(17):
            self.assertEqual(adapter.predict(63), 0)
            adapter.learn(63, 1)
        self.assertEqual(adapter.predict(63), 1)


class TestProtocol(unittest.TestCase):
    def test_shared_stream_and_one_tick_lag(self):
        for noise in (0, 0.1):
            aba = list(stream(23, noise, "ABA", 80))
            cba = list(stream(23, noise, "CBA", 80))
            self.assertEqual(len(aba), 241)
            self.assertEqual(aba[81:], cba[81:])
            self.assertTrue(all((a ^ b) & ~(1 << F) == 0 for a, b in zip(aba, cba)))
            if noise == 0:
                for i in range(80):
                    self.assertEqual((aba[i + 1] >> F) & 1, int(aba[i] & 5 == 5))

    def test_metrics_recovery_and_intervals(self):
        self.assertEqual(scores([1.0, 0.5], [1, 0])["brier"], 0.125)
        self.assertEqual(scores([1.0, 0.5], [1, 0])["f1"], 2 / 3)
        self.assertEqual(recovery([0, 0, 1, 1] + [0] * 6, 0.1, 2, 3), 10)
        self.assertIsNone(recovery([0] * 5, 0.1, 2, 3))
        interval = paired_interval([0.25] * 4, 100, 9)
        self.assertEqual((interval["low"], interval["high"]), (0.25, 0.25))

    def test_replay_does_not_change_forecasts(self):
        config = dict(CONFIG, phase_steps=80, start_window=10, end_window=50)
        scores_by_model, phases = evaluate(config, 23, 0, "CBA", 0.2)
        frames = list(replay(config, 23, "CBA"))
        self.assertEqual(len(frames), 50)
        self.assertEqual({r["inputs"] for r in frames}, {0, 1, 2})
        self.assertTrue(all(r["inputs"] == 2 for r in frames if r["winner_has_pair"]))
        for name in ("cell", "frequency", "frozen"):
            end = next(r for r in scores_by_model
                       if r["phase"] == 2 and r["window"] == "end" and r["model"] == name)
            self.assertAlmostEqual(end["brier"], fmean(r[name] for r in frames))
        for phase in phases:
            self.assertEqual(phase["low_steps"] + phase["high_steps"] + phase["background_steps"], 80)
