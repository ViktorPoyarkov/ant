import csv
import json
from collections import Counter
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

from ant.legacy.text import Source, interpret, manual, random_layout
from ant.pilot import counts, run, summarize, validate
from tools.verify import checks


class TestText(unittest.TestCase):
    def test_stream_preserves_position(self):
        s = Source("A\ufffdc!DxyzAqB")
        self.assertEqual(s.step(), [("a", 0), ("c", 2), ("d", 4)])
        self.assertEqual(s.step(), [("x", 5), ("y", 6), ("z", 7), ("a", 8), ("q", 9)])
        self.assertEqual(s.step(2), [("z", 7), ("a", 8), ("q", 9), ("b", 0), ("a", 1)])

    def test_manual(self):
        self.assertEqual(manual("A_b.c"), [("b", 2), ("c", 4)])
        with self.assertRaises(KeyError):
            manual("..........a")
        self.assertEqual(manual("."*25+"a"), [])

    def test_codebook_and_map(self):
        book, layout = random_layout(42, 10)
        self.assertEqual((book, layout), random_layout(42, 10))
        self.assertEqual(len(book), 270)
        self.assertEqual({v.bit_count() for v in book.values()}, {8})
        self.assertTrue(all(f.bit_count() == 32 and 0 <= out < 256 for f, out in layout))

    def test_contexts_or_and_wrap(self):
        book = {(c, i): (1 << i) | 1024 for c in "ab" for i in range(10)}
        codes = interpret([("a", 9), ("b", 0)], book)
        self.assertEqual(len(codes), 10)
        self.assertEqual(codes[:2], (1537, 1027))
        self.assertEqual(interpret([], book), (0,)*10)

    def test_disjoint(self):
        cfg = dict(steps=1000, create_until=1000, checkpoints=[0, 1000],
                   validation_offset=4999, validation_windows=1)
        with self.assertRaises(ValueError):
            validate(cfg, 6000)
        cfg["validation_offset"] = 5000
        validate(cfg, 5005)
        with self.assertRaises(ValueError):
            validate(cfg, 5004)

    def test_bit_metrics(self):
        t = Counter(counts(7, 10))
        self.assertEqual(t, dict(tp=1, fp=1, fn=2, tn=252, exact=0))
        self.assertEqual(summarize(t, 1)["f1"], .4)
        empty = summarize(Counter(counts(0, 0)), 1)
        self.assertEqual((empty["f1"], empty["exact_rate"]), (0, 1))

    def test_small_replay(self):
        cfg = dict(steps=24, create_until=18, checkpoints=[0, 12, 24],
                   points=120, validation_offset=125, validation_windows=5, lvl=2)
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            args = [cfg, "abcde"*30, 12]
            out = Path(tmp)/"original"
            a = run(*args, out, "synthetic")
            b = run(*args, Path(tmp)/"repeat", "synthetic")
            self.assertEqual(a, b)
            self.assertEqual(len({r["probe_sha256"] for r in a}), 1)
            self.assertEqual(json.loads((out/"summary.json").read_text())["results"], a)
            self.assertEqual(len((out/"metrics.csv").read_text().splitlines()), 25)
            with self.assertRaises(FileExistsError):
                run(*args, out, "synthetic")

    def test_resume_rolls_back_uncommitted_log_rows(self):
        from ant.legacy.space import CombinatorialSpace

        cfg = dict(steps=24, create_until=18, checkpoints=[0, 12, 24],
                   points=120, validation_offset=125, validation_windows=5, lvl=2)
        original_step = CombinatorialSpace.step_supervised

        def interrupt(space, *args, **kwargs):
            if space.time == 15:
                raise InterruptedError()
            return original_step(space, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            full, resumed = (Path(tmp) / name for name in ("full", "resumed"))
            args = (cfg, "abcde" * 30, 12)
            expected = run(*args, full, "synthetic")
            with patch.object(CombinatorialSpace, "step_supervised", interrupt):
                with self.assertRaises(InterruptedError):
                    run(*args, resumed, "synthetic", checkpoint_every=12)
            with self.assertRaisesRegex(ValueError, "does not match"):
                run(*args, resumed, "other-source", resume=True)
            result = run(*args, resumed, "synthetic", resume=True)
            self.assertEqual(expected, result)
            with (resumed / "resources.csv").open(newline="") as file:
                samples = list(csv.DictReader(file))
            self.assertEqual([int(s["step"]) for s in samples], [0, 12, 24])
            self.assertEqual([int(s["input_history"]) for s in samples], [0, 12, 24])
            for name in ("metrics.csv", "events.jsonl", "summary.json",
                         "predictions-0.json", "predictions-12.json", "predictions-24.json"):
                self.assertEqual((full / name).read_bytes(), (resumed / name).read_bytes())

    def test_verify_transition_to_no_creation(self):
        config = dict(steps=6, create_until=3, checkpoints=[0, 3, 6], points=12,
                      validation_offset=30, validation_windows=1, lvl=2)
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            out = Path(tmp) / "seed-1"
            text = "abcde" * 7
            run(config, text, 1, out, "source")
            checks(out, text, "source")
            path = out / "metrics.csv"
            path.write_text(path.read_text().replace("\n4,0,", "\n4,1,"))
            with self.assertRaisesRegex(ValueError, "creation phase at 4"):
                checks(out, text, "source")
