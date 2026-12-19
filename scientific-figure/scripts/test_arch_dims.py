"""Run from scripts/ with python -B -m unittest test_arch_dims."""

import unittest

from architecture.dims import attention, concat, conv1d, flatten, linear, residual, shape


class DimensionTests(unittest.TestCase):
    def test_dsf(self):
        months, variables = shape([[0.0] * 13 for _ in range(24)])
        tokens = linear((variables, months), 24, 182)
        self.assertEqual(tokens, (13, 182))
        self.assertEqual(attention(tokens[-1], 7), 26)
        for _ in range(4):
            tokens = residual(tokens, tokens)
            ffn = linear(linear(tokens, 182, 477), 477, 182)
            tokens = residual(tokens, ffn)
        dynamic = tokens[1:]  # Select one variable token after the final norm.
        soil = (4, 6)
        for channels, stride, length in [(388, 1, 6), (776, 2, 3), (776, 1, 3), (776, 2, 2)]:
            soil = conv1d(soil, channels, stride=stride, padding=1)
            self.assertEqual(soil, (channels, length))
        soil = linear(flatten(soil), 1552, 776)
        site = linear(linear((5,), 5, 185), 185, 185)
        features = concat([dynamic, soil, site])
        self.assertEqual(features, (1143,))
        for source, target in [(1143, 128), (128, 64), (64, 1)]:
            features = linear(features, source, target)
        self.assertEqual(features, (1,))

    def test_data(self):
        self.assertEqual(shape(0.5), ())
        self.assertEqual(shape([((1, 2, 3),), [[4.0, -2, 3]]]), (2, 1, 3))
        for data in [[], [()], [[1], [1, 2]], [[1], 2], None, ["1"], [True],
                     [1j], [[float("nan")]], [float("inf")], [float("-inf")]]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                shape(data)

    def test_other_networks(self):
        self.assertEqual(conv1d([8, 20], 16, 5, 3, 2, 2, 8), (16, 6))
        self.assertEqual(conv1d((2, 3), 4), (4, 1))
        self.assertEqual(linear([7, 16, 512], 512, 256), (7, 16, 256))
        self.assertEqual(attention(512, 8), 64)
        self.assertEqual(residual((3, 4), [3, 4]), (3, 4))
        self.assertEqual(flatten([7, 8, 9]), (504,))
        self.assertEqual(concat([(3, 8), (5, 8)], axis=0), (8, 8))
        self.assertEqual(concat(([i, 8] for i in [3, 5]), axis=-2), (8, 8))
        self.assertEqual(concat([(2, 3, 4), (2, 5, 4)], axis=1), (2, 8, 4))

    def test_invalid_conv(self):
        for kwargs in [dict(kernel=0), dict(kernel=8), dict(stride=0), dict(stride=1.5),
                       dict(padding=-1), dict(dilation=0), dict(dilation=4), dict(groups=0),
                       dict(groups=3), dict(groups=4), dict(groups=True)]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                conv1d((4, 6), 6, **kwargs)
        with self.assertRaises(ValueError):
            conv1d((4, 6, 8), 16)

    def test_invalid_shapes(self):
        cases = [
            (flatten, ((),)), (flatten, ((2, 0),)), (flatten, ([-1, 2],)),
            (flatten, ((1, True),)), (flatten, (3,)), (attention, (128, 3)),
            (attention, (128, 0)), (residual, ((3, 4), (1, 4))),
            (linear, ((2, 3), 8, 4)), (linear, ((2, 3), 3, -1)),
            (concat, (None,)), (concat, ([],)), (concat, ([(1, 8), (8,)],)),
            (concat, ([(3, 4), (2, 4)], 1)), (concat, ([(2, 3)], -3)),
            (concat, ([(2, 3)], 2)), (concat, ([(2, 3)], False)),
        ]
        for operation, args in cases:
            with self.subTest(operation=operation.__name__, args=args), self.assertRaises(ValueError):
                operation(*args)


if __name__ == "__main__":
    unittest.main()
