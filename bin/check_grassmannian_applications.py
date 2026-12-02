#!/usr/bin/env python3
"""Check subspace clustering and interpolation from the Applications notebook."""

import argparse
import ast
import json
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import colorcet as cc
import holoviews as hv
import numpy as np
import panel as pn
import param
import plotly.graph_objects as go
from scipy.linalg import qr, svd, subspace_angles
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import SpectralClustering, KMeans
from sklearn.decomposition import PCA
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import adjusted_rand_score, confusion_matrix


class SuppliedBatchChecks(unittest.TestCase):
    @staticmethod
    def find_curve(layout, label):
        return next(curve for pane in layout.select(pn.pane.HoloViews)
                    for curve in pane.object.traverse(lambda x: x, [hv.Curve])
                    if curve.label == label)

    @classmethod
    def setUpClass(cls):
        pn.extension("plotly", "katex")
        hv.extension("bokeh", logo=False)
        notebook = json.loads(cls.notebook.read_text(encoding="utf-8"))
        source = next("".join(c["source"]) for c in notebook["cells"]
                      if "class SubspaceClusteringDemo(" in "".join(c["source"]))
        tree = ast.parse(source)
        definitions = [node for node in tree.body
                       if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
        namespace = globals().copy()
        geometry_source = next("".join(c["source"]) for c in notebook["cells"]
                               if "class SubspaceGeometryDemo(" in "".join(c["source"]))
        geometry = [node for node in ast.parse(geometry_source).body if isinstance(node, ast.ClassDef)]
        exec(compile(ast.Module(body=geometry, type_ignores=[]), str(cls.notebook), "exec"), namespace)
        cls.geometry_class = namespace["SubspaceGeometryDemo"]
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(cls.notebook), "exec"), namespace)
        cls.demo_class = namespace["SubspaceClusteringDemo"]
        cls.projector_features = staticmethod(namespace["_projector_features"])
        cls.projector_coordinates = staticmethod(namespace["_projector_coordinates"])
        source = next("".join(c["source"]) for c in notebook["cells"]
                      if "class BeamformingDemo(" in "".join(c["source"]))
        definitions = [node for node in ast.parse(source).body if isinstance(node, ast.ClassDef)]
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(cls.notebook), "exec"), namespace)
        cls.beamforming_class = namespace["BeamformingDemo"]
        source = next("".join(c["source"]) for c in notebook["cells"]
                      if "class SpectralGapDemo(" in "".join(c["source"]))
        definitions = [node for node in ast.parse(source).body if isinstance(node, ast.ClassDef)]
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(cls.notebook), "exec"), namespace)
        cls.spectral_gap_class = namespace["SpectralGapDemo"]
        source = next("".join(c["source"]) for c in notebook["cells"]
                      if "class GrassmannInterpolationDemo(" in "".join(c["source"]))
        definitions = [node for node in ast.parse(source).body if isinstance(node, ast.ClassDef)]
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(cls.notebook), "exec"), namespace)
        cls.interpolation_class = namespace["GrassmannInterpolationDemo"]

    def batches(self):
        rng = np.random.default_rng(42)
        bases = [np.eye(8)[:, 2*i:2*i+2] for i in range(3)]
        groups, labels = [], []
        for label, basis in enumerate(bases):
            for _ in range(4):
                groups.append((basis @ rng.normal(size=(2, 16))
                               + .002 * rng.normal(size=(8, 16))).T)
                labels.append(label)
        return bases, groups, np.asarray(labels)

    def test_spectral_gap_worked_comparison(self):
        for gap, power, loss in ((5, 31/4, 5/4), (1, 35/4, 1/4)):
            d = self.spectral_gap_class.measure(30, gap)
            np.testing.assert_allclose([d["optimum"], d["power"], d["loss"]],
                                       [9, power, loss], atol=1e-14)
            phase = np.exp(0.7j)
            np.testing.assert_allclose(np.linalg.norm(d["H"] @ (phase*d["u"]))**2,
                                       power, atol=1e-14)

    def test_spectral_gap_limits_and_display(self):
        for gap in (0, 1e-8, 1, 5):
            for angle in (0, 1e-8, 30, 90):
                d = self.spectral_gap_class.measure(angle, gap)
                np.testing.assert_allclose(d["u"] @ d["u"], 1, atol=1e-14)
                np.testing.assert_allclose(d["loss"], gap*np.sin(np.deg2rad(angle))**2, atol=1e-14)
                np.testing.assert_allclose(d["power"]+d["loss"], d["optimum"], atol=1e-14)
                self.assertGreaterEqual(d["loss"], 0)
        demo = self.spectral_gap_class()
        self.assertIsNotNone(pn.panel(demo).get_root())
        for gap in (0, 1, 5):
            demo.param.update(comparison_gap=gap, angle_deg=90)
            plot = demo.view()
            curves = plot.traverse(lambda x: x, [hv.Curve])
            curve = next(c for c in curves if c.label == "Comparison channel")
            np.testing.assert_allclose(curve.dimension_values("Power loss")[-1], gap, atol=1e-14)
            hv.renderer("bokeh").get_plot(plot)

    def test_multistream_power_angle_bounds(self):
        rng = np.random.default_rng(92)
        H = rng.normal(size=(5, 6)) + 1j*rng.normal(size=(5, 6))
        A = H.conj().T @ H
        values, vectors = np.linalg.eigh(A)
        values, vectors = values[::-1], vectors[:, ::-1]
        singular = np.linalg.svd(H, compute_uv=False)
        for k in (1, 2, 4):
            target = vectors[:, :k]
            random_basis = np.linalg.qr(rng.normal(size=(6, k))+1j*rng.normal(size=(6, k)))[0]
            for U in (target, random_basis):
                angles = subspace_angles(target, U)
                s = np.sum(np.sin(angles)**2)
                a = np.sum(np.abs(vectors.conj().T @ U)**2, axis=1)
                np.testing.assert_allclose(np.sum(1-a[:k]), s, atol=1e-14)
                np.testing.assert_allclose(np.sum(a[k:]), s, atol=1e-14)
                loss = np.sum(singular[:k]**2)-np.linalg.norm(H @ U, "fro")**2
                self.assertGreaterEqual(loss+1e-10, (values[k-1]-values[k])*s)
                self.assertLessEqual(loss, (values[0]-values[-1])*s+1e-10)
        # A tied cutoff admits distinct optimal lines with nonzero separation.
        H = 3*np.eye(2)
        U, V = np.eye(2)[:, :1], np.eye(2)[:, 1:]
        self.assertGreater(subspace_angles(U, V)[0], 1)
        np.testing.assert_allclose(np.linalg.norm(H @ U)**2, np.linalg.norm(H @ V)**2)

    def test_reconstruction_and_batch_order(self):
        demo = self.demo_class(n=8, k=2, clusters=3)
        true_bases, groups, labels = self.batches()
        bases, accepted = demo.estimate_subspaces(groups)
        np.testing.assert_array_equal(accepted, np.arange(len(groups)))
        for basis, label in zip(bases, labels):
            reference = true_bases[label]
            np.testing.assert_allclose(basis.T @ basis, np.eye(2), atol=1e-12)
            self.assertLess(np.linalg.norm(basis @ basis.T - reference @ reference.T), .01)
        distances, predictions = demo.cluster_subspaces(bases)
        self.assertEqual(adjusted_rand_score(labels, predictions), 1)

        order = np.random.default_rng(7).permutation(len(groups))
        shuffled, accepted = demo.estimate_subspaces([groups[i] for i in order])
        new_distances, new_predictions = demo.cluster_subspaces(shuffled)
        np.testing.assert_allclose(new_distances, distances[np.ix_(order, order)], atol=1e-12)
        self.assertEqual(adjusted_rand_score(predictions[order], new_predictions), 1)
        self.assertEqual(adjusted_rand_score(labels[order][accepted], new_predictions), 1)

    def test_insufficient_samples_and_rank(self):
        demo = self.demo_class(n=8, k=2, clusters=3)
        _, groups, _ = self.batches()
        supplied = [groups[0], groups[1][:2], np.zeros((8, 8)), groups[-1], np.empty((0, 8))]
        bases, accepted = demo.estimate_subspaces(supplied)
        np.testing.assert_array_equal(accepted, [0, 3])
        self.assertEqual(len(bases), 2)

    def test_default_display_model(self):
        np.random.seed(42)
        demo = self.demo_class()
        result = demo.view()
        self.assertIsInstance(result, hv.Overlay)
        self.assertEqual(sum(len(element) for element in result.values()), 9)
        self.assertIsNotNone(pn.panel(demo).get_root())

    def test_selected_principal_angle(self):
        demo = self.interpolation_class()
        for seed in (0, 1, 42):
            for n, k in ((2, 1), (3, 2), (8, 2), (8, 7), (20, 4)):
                for degrees in (0, 1e-7, 30, 60, 90):
                    with self.subTest(seed=seed, n=n, k=k, degrees=degrees):
                        np.random.seed(seed)
                        U, V = demo._random_unitary_subspaces(n, k, degrees)
                        np.testing.assert_allclose(U.T @ U, np.eye(k), atol=2e-14)
                        np.testing.assert_allclose(V.T @ V, np.eye(k), atol=2e-14)
                        expected = np.r_[np.deg2rad(degrees), np.zeros(k - 1)]
                        cosines = np.linalg.svd(U.T @ V, compute_uv=False)
                        sine_max = np.linalg.norm(V - U @ (U.T @ V), 2)
                        measured = np.arctan2(sine_max, cosines[-1])
                        np.testing.assert_allclose(measured, expected[0], rtol=0, atol=2e-14)
                        np.testing.assert_allclose(cosines, np.sort(np.cos(expected))[::-1], atol=2e-14)
                        np.testing.assert_allclose(np.linalg.norm(U @ U.T - V @ V.T, "fro"),
                                                   np.sqrt(2) * np.sin(expected[0]), atol=2e-14)

    def test_interpolation_endpoints(self):
        demo = self.interpolation_class()
        for degrees in (0, 30, 60, 90):
            with self.subTest(degrees=degrees):
                np.random.seed(42)
                demo.U0, demo.U1 = demo._random_unitary_subspaces(8, 2, degrees)
                for t in (0, .25, .5, .75, 1):
                    frame = demo._geodesic_interpolate(t)
                    np.testing.assert_allclose(frame.T @ frame, np.eye(2), atol=2e-14)
                    if t in (0, 1):
                        target = demo.U0 if t == 0 else demo.U1
                        np.testing.assert_allclose(frame @ frame.T, target @ target.T, atol=2e-14)

    def test_interpolation_control_bounds(self):
        for n, k in ((2, 2), (3, 3), (8, 8)):
            demo = self.interpolation_class(n=n, m=n, k=k)
            self.assertEqual(demo.k, n - 1)
            self.assertEqual(demo.param.k.bounds, (1, n - 1))
        demo = self.interpolation_class()
        demo.n = 2
        self.assertEqual(demo.k, 1)
        self.assertIsNotNone(pn.panel(demo).get_root())

    def test_constant_speed_and_received_power(self):
        demo = self.interpolation_class()
        for degrees in (30, 60, 90):
            with self.subTest(degrees=degrees):
                np.random.seed(42)
                demo.U0, demo.U1 = demo._random_unitary_subspaces(8, 2, degrees)
                # A channel aligned with the initial rotating direction loses power.
                demo.H = np.outer(np.eye(8)[:, 0], demo.U0[:, 0])
                ts, power, shown_angles = demo._calculate_metrics("geodesic")
                theta = np.deg2rad(degrees)
                np.testing.assert_allclose(shown_angles, (1 - ts) * degrees, atol=3e-6)
                np.testing.assert_allclose(power, np.cos(ts * theta)**2, atol=2e-14)
                self.assertLess(power[-1], power[0])
                for t in (0, .25, .5, .75, 1):
                    frame = demo._geodesic_interpolate(t)
                    cosines = np.linalg.svd(frame.T @ demo.U1, compute_uv=False)
                    residual = demo.U1 - frame @ (frame.T @ demo.U1)
                    angle = np.arctan2(np.linalg.norm(residual, 2), cosines[-1])
                    np.testing.assert_allclose(angle, (1 - t) * theta, atol=2e-14)
                    phi = np.arctan2(t * np.sin(theta), 1 - t + t * np.cos(theta))
                    linear = demo._linear_interpolate(t)
                    along_geodesic = demo._geodesic_interpolate(phi / theta)
                    np.testing.assert_allclose(linear @ linear.T,
                                               along_geodesic @ along_geodesic.T, atol=2e-14)

    def test_projector_display_basis_invariance(self):
        rng = np.random.default_rng(21)
        stationary = np.eye(3)[:, :2]
        np.testing.assert_array_equal(self.projector_coordinates([stationary] * 3), np.zeros((3, 2)))
        for complex_values in (False, True):
            with self.subTest(complex=complex_values):
                bases, rotated = [], []
                for _ in range(7):
                    matrix = rng.normal(size=(5, 2))
                    change = rng.normal(size=(2, 2))
                    if complex_values:
                        matrix = matrix + 1j * rng.normal(size=(5, 2))
                        change = change + 1j * rng.normal(size=(2, 2))
                    basis = np.linalg.qr(matrix)[0]
                    unitary = np.linalg.qr(change)[0]
                    bases.append(basis)
                    rotated.append(basis @ unitary)
                features = self.projector_features(bases)
                np.testing.assert_allclose(features, self.projector_features(rotated), atol=2e-14)
                for i in range(len(bases)):
                    for j in range(len(bases)):
                        difference = bases[i] @ bases[i].conj().T - bases[j] @ bases[j].conj().T
                        np.testing.assert_allclose(np.linalg.norm(features[i] - features[j]),
                                                   np.linalg.norm(difference, "fro"), atol=2e-14)
                if complex_values:
                    self.assertGreater(np.linalg.norm(features[:, 25:]), .1)
                a, b = self.projector_coordinates(bases), self.projector_coordinates(rotated)
                # PCA axes can change sign; distances are independent of that convention.
                np.testing.assert_allclose(np.linalg.norm(a[:, None] - a[None, :], axis=-1),
                                           np.linalg.norm(b[:, None] - b[None, :], axis=-1), atol=2e-13)

    def test_complex_beamforming_trajectory(self):
        rng = np.random.default_rng(13)
        H = rng.normal(size=(6, 5)) + 1j * rng.normal(size=(6, 5))
        U = np.linalg.qr(rng.normal(size=(5, 2)) + 1j * rng.normal(size=(5, 2)))[0]
        Q = np.linalg.qr(rng.normal(size=(2, 2)) + 1j * rng.normal(size=(2, 2)))[0]
        demo = self.beamforming_class(n=5, m=6, k=2, steps=8)
        powers, bases = demo.run_optimization(H, U, 8, .001)
        changed_powers, changed_bases = demo.run_optimization(H, U @ Q, 8, .001)
        self.assertEqual(bases.shape, (8, 5, 2))
        self.assertTrue(np.iscomplexobj(bases))
        np.testing.assert_allclose(powers, changed_powers, atol=1e-12)
        np.testing.assert_allclose(self.projector_features(bases),
                                   self.projector_features(changed_bases), atol=2e-14)

    def test_beamforming_display_steps(self):
        demo = self.beamforming_class(steps=4)
        row = demo.view()
        points = next(element for pane in row.select(pn.pane.HoloViews)
                      for element in pane.object.traverse(lambda x: x, [hv.Points]))
        np.testing.assert_array_equal(points.dimension_values("Step"), [1, 2, 3, 4])
        self.assertIsNotNone(pn.panel(demo).get_root())

    def test_beamforming_controlled_comparison(self):
        demo = self.beamforming_class(seed=17, steps=4)
        experiment = demo.experiment
        H, U0 = (value.copy() for value in experiment)
        original = self.find_curve(demo.view(), "Iterate").dimension_values("Received Power").copy()
        demo.steps = 8
        demo.lr = .002
        self.assertIs(demo.experiment, experiment)
        np.testing.assert_array_equal(demo.experiment[0], H)
        np.testing.assert_array_equal(demo.experiment[1], U0)
        demo.steps = 4
        demo.lr = .001
        np.testing.assert_allclose(self.find_curve(demo.view(), "Iterate").dimension_values("Received Power"), original)
        expected, _ = demo.run_optimization(H, U0, 4, demo.lr)
        np.testing.assert_allclose(original, expected)

    def test_channel_model_and_resampling(self):
        demo = self.beamforming_class(n=5, m=6, k=2, seed=17)
        layout = pn.panel(demo)
        layout.get_root()
        H, U0 = (value.copy() for value in demo.experiment)
        demo.channel_type = "Low-Rank"
        self.assertEqual(np.linalg.matrix_rank(demo.experiment[0]), 2)
        self.assertFalse(np.allclose(demo.experiment[0], H))
        curve = self.find_curve(layout, "Iterate")
        expected, _ = demo.run_optimization(*demo.experiment, demo.steps, demo.lr)
        np.testing.assert_allclose(curve.dimension_values("Received Power"), expected)
        demo.channel_type = "Correlated"
        self.assertFalse(np.allclose(demo.experiment[0], H))
        demo.channel_type = "Rayleigh"
        np.testing.assert_array_equal(demo.experiment[0], H)
        np.testing.assert_array_equal(demo.experiment[1], U0)
        demo.param.trigger("resample")
        self.assertEqual(demo.seed, 18)
        self.assertFalse(np.allclose(demo.experiment[0], H))
        demo.seed = 17
        np.testing.assert_array_equal(demo.experiment[0], H)
        np.testing.assert_array_equal(demo.experiment[1], U0)
        same = self.beamforming_class(n=5, m=6, k=2, seed=17)
        np.testing.assert_array_equal(same.experiment[0], H)
        demo.n = 2
        self.assertEqual(demo.experiment[0].shape, (6, 2))
        self.assertEqual(demo.experiment[1].shape, (2, 2))

    def test_spectral_optimum(self):
        demo = self.beamforming_class()
        for H, expected in ((np.diag([3j, 2, 1]), [9, 13, 14]),
                            (np.array([[3j, 0, 0], [0, 2, 0]]), [9, 13, 13]),
                            (np.diag([3j, 0, 0]), [9, 9, 9]),
                            (np.zeros((2, 3)), [0, 0, 0])):
            _, _, right_t = np.linalg.svd(H, full_matrices=True)
            for k, optimum in enumerate(expected, start=1):
                with self.subTest(shape=H.shape, k=k, optimum=optimum):
                    np.testing.assert_allclose(demo.spectral_optimum(H, k), optimum)
                    optimal_basis = right_t.conj().T[:, :k]
                    np.testing.assert_allclose(np.linalg.norm(H @ optimal_basis, 'fro')**2, optimum)

    def test_optimality_gap_display(self):
        demo = self.beamforming_class(n=3, m=3, k=2, steps=5)
        H = np.diag([3j, 2, 1])
        U = np.array([[np.cos(.3), 0], [0, 1], [np.sin(.3), 0]])
        demo.experiment = (H, U)
        layout = demo.view()
        powers = self.find_curve(layout, "Iterate").dimension_values("Received Power")
        reference = self.find_curve(layout, "Spectral optimum").dimension_values("Received Power")
        gaps = self.find_curve(layout, "Optimality gap").dimension_values("Optimality Gap")
        np.testing.assert_allclose(reference, 13)
        np.testing.assert_allclose(gaps, 13 - powers)
        self.assertTrue(np.all(gaps >= -1e-13))
        self.assertIsNotNone(layout.get_root())

    def test_complex_gradient_convention(self):
        rng = np.random.default_rng(31)
        H = rng.normal(size=(6, 5)) + 1j * rng.normal(size=(6, 5))
        U = np.linalg.qr(rng.normal(size=(5, 2)) + 1j * rng.normal(size=(5, 2)))[0]
        E = rng.normal(size=(5, 2)) + 1j * rng.normal(size=(5, 2))
        Q = np.linalg.qr(rng.normal(size=(2, 2)) + 1j * rng.normal(size=(2, 2)))[0]
        demo = self.beamforming_class(n=5, m=6, k=2)
        objective = lambda basis: np.linalg.norm(H @ basis, "fro")**2
        G = demo.hermitian_gradient(H, U)
        h = 1e-6
        finite_difference = (objective(U + h * E) - objective(U - h * E)) / (2 * h)
        np.testing.assert_allclose(finite_difference, np.vdot(G, E).real, rtol=1e-6)
        tangent = demo.project_to_tangent(U, G)
        np.testing.assert_allclose(U.conj().T @ tangent, 0, atol=2e-14)
        # Check the full quadratic expansion and its restriction to tangent directions.
        A = H.conj().T @ H
        for direction in (E, 1j * E, tangent):
            linear = 2 * np.trace(U.conj().T @ A @ direction).real
            quadratic = np.trace(direction.conj().T @ A @ direction).real
            epsilon = 0.003
            np.testing.assert_allclose(
                objective(U + epsilon*direction),
                objective(U) + epsilon*linear + epsilon**2*quadratic, rtol=1e-13,
            )
        np.testing.assert_allclose(np.vdot(G, tangent).real,
                                   np.linalg.norm(tangent, "fro")**2, atol=1e-11)
        E_tangent = demo.project_to_tangent(U, E)
        np.testing.assert_allclose(np.vdot(G - tangent, E_tangent).real, 0, atol=2e-13)
        transformed = demo.project_to_tangent(U @ Q, demo.hermitian_gradient(H, U @ Q))
        np.testing.assert_allclose(transformed, tangent @ Q, atol=2e-13)
        np.testing.assert_allclose(objective(U @ Q), objective(U), atol=2e-13)

    def test_clustering_experiment_reproducibility(self):
        demo = self.demo_class(seed=42)

        def supplied_batches():
            with patch.object(demo, "estimate_subspaces", wraps=demo.estimate_subspaces) as estimator:
                demo.view()
                return [batch.copy() for batch in estimator.call_args.args[0]]

        original = supplied_batches()
        np.random.seed(999)
        np.random.normal(size=100)
        repeated = supplied_batches()
        for a, b in zip(original, repeated):
            np.testing.assert_array_equal(a, b)
        demo.noise = 0
        clean = supplied_batches()
        demo.noise = .1
        doubled = supplied_batches()
        for low, zero, high in zip(original, clean, doubled):
            np.testing.assert_allclose(high - zero, 2 * (low - zero), atol=2e-14)
        demo.noise = .05
        demo.param.trigger("resample")
        self.assertEqual(demo.seed, 43)
        changed = supplied_batches()
        self.assertTrue(any(not np.array_equal(a, b) for a, b in zip(original, changed)))
        demo.seed = 42
        for a, b in zip(original, supplied_batches()):
            np.testing.assert_array_equal(a, b)

    @staticmethod
    def plotted_points(pane):
        points = np.vstack([np.column_stack((trace.x, trace.y, trace.z))
                            for trace in pane.object.data if trace.type == 'scatter3d'])
        return points[np.lexsort(points.T[::-1])]

    def test_geometry_label_toggle_preserves_points(self):
        demo = self.geometry_class(seed=42)
        samples = demo.samples
        original = self.plotted_points(demo._right_panel_plot())
        demo.show_clusters = True
        np.testing.assert_array_equal(self.plotted_points(demo._right_panel_plot()), original)
        self.assertIs(demo.samples, samples)
        first_labels = [list(trace.x) for trace in demo._right_panel_plot().object.data
                        if trace.type == 'scatter3d']
        np.random.seed(99)
        repeated_labels = [list(trace.x) for trace in demo._right_panel_plot().object.data
                           if trace.type == 'scatter3d']
        self.assertEqual(first_labels, repeated_labels)
        demo.show_clusters = False
        np.testing.assert_array_equal(self.plotted_points(demo._right_panel_plot()), original)

    def test_geometry_resampling_and_sample_count(self):
        demo = self.geometry_class(seed=42)
        original = self.plotted_points(demo._right_panel_plot())
        demo.param.trigger("resample")
        self.assertEqual(demo.seed, 43)
        self.assertFalse(np.array_equal(self.plotted_points(demo._right_panel_plot()), original))
        demo.seed = 42
        np.testing.assert_array_equal(self.plotted_points(demo._right_panel_plot()), original)
        demo.points_per_cluster = 20
        self.assertEqual(len(self.plotted_points(demo._left_panel_plot())), 40)
        self.assertEqual(len(self.plotted_points(demo._right_panel_plot())), 40)
        self.assertIsNotNone(pn.panel(demo).get_root())

    def test_geometry_noise_and_offset_use_fixed_draws(self):
        demo = self.geometry_class(seed=42)
        sample = demo.samples[1]
        clean = demo._sample_points(demo.B2, sample, 0, np.zeros(3))
        low = demo._sample_points(demo.B2, sample, .1, np.zeros(3))
        high = demo._sample_points(demo.B2, sample, .2, np.zeros(3))
        np.testing.assert_allclose(high - clean, 2 * (low - clean), atol=1e-14)
        offset = demo._sample_points(demo.B2, sample, .1, np.array([3., 0., 0.]))
        np.testing.assert_allclose(offset - low, np.tile([3., 0., 0.], (50, 1)), atol=1e-14)

    def test_worked_mimo_step(self):
        demo = self.beamforming_class(n=3, m=2, k=1)
        H = np.array([[3j, 0, 0], [0, 2, 0]])
        U = np.array([[1.], [1.], [0.]]) / np.sqrt(2)
        gradient = demo.project_to_tangent(U, demo.hermitian_gradient(H, U))
        np.testing.assert_allclose(gradient, 5 * np.array([[1.], [-1.], [0.]]) / np.sqrt(2))
        np.testing.assert_allclose(np.linalg.norm(H @ U, 'fro')**2, 13 / 2)
        powers, bases = demo.run_optimization(H, U, 1, .1)
        expected = np.array([[3.], [1.], [0.]]) / np.sqrt(10)
        np.testing.assert_allclose(bases[0] @ bases[0].conj().T,
                                   expected @ expected.T, atol=1e-14)
        np.testing.assert_allclose(powers, [17 / 2])
        optimum = demo.spectral_optimum(H, 1)
        np.testing.assert_allclose(optimum, 9)
        np.testing.assert_allclose(optimum - powers[0], .5)
        cosine = abs(bases[0, 0, 0])
        np.testing.assert_allclose(5 * (1 - cosine**2), .5, atol=1e-14)

    def test_stationary_suboptimal_beamformer(self):
        demo = self.beamforming_class(n=3, m=2, k=2)
        H = np.array([[3j, 0, 0], [0, 2, 0]])
        U = np.eye(3)[:, [0, 2]]
        gradient = demo.project_to_tangent(U, demo.hermitian_gradient(H, U))
        np.testing.assert_allclose(gradient, 0, atol=1e-14)
        powers, bases = demo.run_optimization(H, U, 3, .01)
        np.testing.assert_allclose(powers, [9, 9, 9])
        np.testing.assert_allclose(demo.spectral_optimum(H, 2) - powers[-1], 4)
        for basis in bases:
            np.testing.assert_allclose(basis @ basis.conj().T, U @ U.T, atol=1e-14)

    def test_optimal_subspace_angle_display(self):
        demo = self.beamforming_class(n=3, m=3, k=1, steps=4)
        H = np.diag([3j, 2, 1])
        U = np.array([[1.], [1.], [0.]]) / np.sqrt(2)
        target = demo.optimal_subspace(H, 1)
        scaled = demo.optimal_subspace(H * 1e-9, 1)
        self.assertIsNotNone(scaled)
        np.testing.assert_allclose(target @ target.conj().T, scaled @ scaled.conj().T, atol=1e-14)
        np.testing.assert_allclose(target @ target.conj().T, np.diag([1, 0, 0]))
        demo.experiment = (H, U)
        angle_curve = self.find_curve(demo.view(), "Largest principal angle")
        _, bases = demo.run_optimization(H, U, demo.steps, demo.lr)
        expected = np.rad2deg([np.arccos(abs(basis[0, 0])) for basis in bases])
        np.testing.assert_allclose(angle_curve.dimension_values("Angle (degrees)"), expected, atol=1e-11)
        phase = np.exp(.7j)
        np.testing.assert_allclose(demo.largest_principal_angle(U * phase, target), np.pi/4)

    def test_nonunique_optimal_subspace(self):
        demo = self.beamforming_class(n=3, m=3, k=2)
        H = np.diag([3, 2, 2])
        self.assertIsNone(demo.optimal_subspace(H, 2))
        self.assertIsNotNone(demo.optimal_subspace(H, 1))
        self.assertIsNotNone(demo.optimal_subspace(H, 3))
        self.assertIsNone(demo.optimal_subspace(np.zeros((2, 3)), 2))
        self.assertIsNotNone(demo.optimal_subspace(np.zeros((2, 3)), 3))
        demo.experiment = (H, np.eye(3)[:, :2])
        layout = demo.view()
        self.assertTrue(any("not unique" in pane.object for pane in layout.select(pn.pane.Markdown)))
        self.assertIsNotNone(self.find_curve(layout, "Optimality gap"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notebook", type=Path,
                        default=Path(__file__).resolve().parents[1] / "notebooks" / "GrassmannianApplications.ipynb")
    SuppliedBatchChecks.notebook = parser.parse_args().notebook
    unittest.main(argv=[__file__], verbosity=2)
