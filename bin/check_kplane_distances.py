#!/usr/bin/env python3
"""Run numerical and plot-model checks on KplaneDistances notebook definitions."""

from __future__ import annotations

import argparse
import ast
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

import holoviews as hv
import numpy as np
import panel as pn
import param
import plotly.graph_objects as go
from scipy.linalg import subspace_angles


def load_definitions(path: Path) -> dict:
    """Load Python functions/classes while skipping Julia and display cells."""
    namespace = dict(
        np=np, pn=pn, param=param, hv=hv, go=go,
        subspace_angles=subspace_angles, __name__="kplane_distance_checks",
    )
    notebook = json.loads(path.read_text(encoding="utf-8"))
    for index, cell in enumerate(notebook["cells"]):
        source = "".join(cell["source"])
        if cell["cell_type"] != "code" or source.lstrip().startswith("%%"):
            continue
        tree = ast.parse(source, filename=f"{path}:cell{index}")
        definitions = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        ]
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


class KplaneDistanceChecks(unittest.TestCase):
    namespace: dict

    @classmethod
    def setUpClass(cls):
        pn.extension("plotly")
        hv.extension("bokeh", logo=False)
        cls.player = cls.namespace["PrincipalAnglePlayer"]()

    def test_small_angles_and_principal_vector_pairing(self):
        U = np.array([[1., 0.], [0., 1.], [0., 0.]])
        for angle in [0., 1e-10, 1e-7, 1e-3, 30., 80., 90.]:
            with self.subTest(angle=angle):
                radians = np.deg2rad(angle)
                V = np.array([[1., 0.], [0., np.cos(radians)], [0., np.sin(radians)]])
                left, right, angles = self.player.compute_principal_vectors_and_angles(
                    U[:, 0], U[:, 1], V[:, 0], V[:, 1],
                )
                np.testing.assert_allclose(angles, [0., angle], rtol=1e-8, atol=1e-13)
                np.testing.assert_allclose(left.T @ left, np.eye(2), atol=1e-12)
                np.testing.assert_allclose(right.T @ right, np.eye(2), atol=1e-12)
                np.testing.assert_allclose(
                    left.T @ right, np.diag(np.cos(np.deg2rad(angles))), atol=1e-12,
                )

    def test_small_nonzero_values_remain_visible(self):
        U = np.array([[1., 0.], [0., 1.], [0., 0.]])
        for angle in [1e-10, 1e-7]:
            with self.subTest(angle=angle):
                radians = np.deg2rad(angle)
                V = np.array([[1., 0.], [0., np.cos(radians)], [0., np.sin(radians)]])
                factors = np.linalg.svd(U.T @ V), U, V
                # Inject nearly coincident bases below the integer slider's resolution.
                with patch.object(self.player, "_svd_from_planes", return_value=factors):
                    self.player._update_data_only()
                title = self.player.fig_pane.object.layout.title.text
                shown_angle = float(re.search(r"θ₂ = ([0-9.eE+-]+)°", title).group(1))
                np.testing.assert_allclose(shown_angle, angle, rtol=5e-4)
                text = self.player.distances_pane.object
                for metric in ["Spectral", "Chordal", "Projection", "Geodesic"]:
                    shown = float(re.search(
                        rf"\*\*{metric} Distance:\*\*\s+([0-9.eE+-]+)", text,
                    ).group(1))
                    self.assertGreater(shown, 0)
                    np.testing.assert_allclose(shown, radians, rtol=5e-4)

    def test_camera_parameters_are_degrees(self):
        for azimuth, elevation, expected in [
            (0, 0, [2, 0, 0]), (90, 0, [0, 2, 0]),
            (0, 90, [0, 0, 2]), (0, -90, [0, 0, -2]),
        ]:
            with self.subTest(azimuth=azimuth, elevation=elevation):
                with self.player.param.update(theta=azimuth, phi=elevation, r=2):
                    eye = self.player._camera_eye()
                    np.testing.assert_allclose([eye[k] for k in ("x", "y", "z")], expected, atol=1e-12)
                    actual = self.player.fig_pane.object.layout.scene.camera.eye
                    np.testing.assert_allclose([actual.x, actual.y, actual.z], expected, atol=1e-12)

    def test_plane_controls_still_use_tenths_of_degrees(self):
        with self.player.param.update(theta_1=350, theta_2=800):
            title = self.player.fig_pane.object.layout.title.text
            angle = float(re.search(r"θ₂ = ([0-9.eE+-]+)°", title).group(1))
            np.testing.assert_allclose(angle, 80, atol=1e-10)

    def test_distance_identities_and_rotation_order(self):
        generate = self.namespace["generate_subspaces"]
        metrics = self.namespace["compute_distance_metrics"]
        for alpha in [0, 15, 45, 90]:
            for beta in [0, 15, 45, 90]:
                with self.subTest(alpha=alpha, beta=beta):
                    U, V = generate(alpha, beta)
                    self.assertEqual(U.shape, (5, 2))
                    self.assertEqual(V.shape, (5, 2))
                    np.testing.assert_allclose(U.T @ U, np.eye(2), atol=1e-12)
                    angles = np.sort(subspace_angles(U, V))
                    np.testing.assert_allclose(np.rad2deg(angles), sorted([alpha, beta]), atol=1e-12)
                    d = metrics(U, V)
                    projector_difference = U @ U.T - V @ V.T
                    np.testing.assert_allclose(d["spectral"], np.sin(angles).max(), atol=1e-12)
                    np.testing.assert_allclose(d["projection"], d["spectral"], atol=1e-12)
                    np.testing.assert_allclose(d["projection"], np.linalg.norm(projector_difference, 2), atol=1e-12)
                    np.testing.assert_allclose(d["frobenius"], np.linalg.norm(projector_difference, "fro"), atol=1e-12)
                    np.testing.assert_allclose(d["frobenius"], np.sqrt(2) * d["chordal"], atol=1e-12)
                    np.testing.assert_allclose(d["geodesic"], np.linalg.norm(angles), atol=1e-12)
                    if alpha == beta == 0:
                        np.testing.assert_allclose(list(d.values()), 0, atol=1e-12)

    def test_heatmap_coordinates_and_slices(self):
        for resolution in [7, 19, 91]:
            viewer = self.namespace["CombinedDistanceViewer"](resolution=resolution)
            self.assertEqual(viewer.fix_toggle.options, ["α fixed", "β fixed"])
            self.assertEqual(viewer.fix_toggle.value, "α fixed")
            np.testing.assert_allclose(viewer.data["projection"], viewer.data["spectral"], atol=1e-12)
            # Symmetric metric surfaces hide transposes; use asymmetric data.
            rows, cols = np.indices((resolution, resolution))
            for j, metric in enumerate(viewer.metrics):
                viewer.data[metric] = 100 * rows + cols + j
            for fixed in [0, 1, 37, 89, 90]:
                idx = int(np.argmin(abs(viewer.angle_vals - fixed)))
                sampled = float(viewer.angle_vals[idx])
                for label in ["α fixed", "β fixed"]:
                    with self.subTest(resolution=resolution, fixed=fixed, label=label):
                        layout = viewer._make_plot("chordal", label, fixed)
                        image, line = list(layout[0].object.values())
                        curves = layout[1].object
                        self.assertEqual([d.name for d in image.kdims], ["α (°)", "β (°)"])
                        self.assertIsInstance(line, hv.VLine if label == "α fixed" else hv.HLine)
                        np.testing.assert_allclose(line.data, sampled)
                        self.assertIn(f"= {sampled:g}°", curves.opts.get("plot").kwargs["title"])
                        for metric, curve in zip(viewer.metrics, curves.values()):
                            matrix = viewer.data[metric]
                            expected = matrix[:, idx] if label == "α fixed" else matrix[idx, :]
                            np.testing.assert_array_equal(curve.dimension_values(1), expected)
                        chordal_curve = next(c for c in curves.values() if c.label == "chordal")
                        for k in [0, 1, resolution - 1]:
                            swept = viewer.angle_vals[k]
                            x, y = (sampled, swept) if label == "α fixed" else (swept, sampled)
                            np.testing.assert_allclose(image[x, y], chordal_curve.dimension_values(1)[k])
            pn.panel(layout).get_root()

    def test_unequal_dimension_containment(self):
        example = self.namespace["unequal_dimension_example"]()
        self.assertEqual(example["U"].shape, (3, 1))
        self.assertEqual(example["V"].shape, (3, 2))
        np.testing.assert_allclose(example["angles"], [0.], atol=1e-12)
        np.testing.assert_array_equal(example["P_U"], np.diag([1, 0, 0]))
        np.testing.assert_array_equal(example["P_V"], np.diag([1, 1, 0]))
        self.assertEqual(example["angle_only"], 0.)
        self.assertEqual(example["projector_2"], 1.)
        self.assertEqual(example["projector_F"], 1.)
        k, ell = example["U"].shape[1], example["V"].shape[1]
        np.testing.assert_allclose(
            example["projector_F"] ** 2,
            abs(k - ell) + 2 * np.sum(np.sin(example["angles"]) ** 2),
            atol=1e-12,
        )

    def test_projector_distances_for_unequal_dimensions(self):
        generate = self.namespace["generate_subspaces"]
        metrics = self.namespace["compute_distance_metrics"]
        for alpha, beta in [(0, 0), (10, 80), (90, 90)]:
            U, V = generate(alpha, beta)
            larger = np.column_stack([V, np.eye(5)[:, 4]])
            for left, right in [(U, larger), (larger, U)]:
                with self.subTest(alpha=alpha, beta=beta, dimensions=(left.shape[1], right.shape[1])):
                    result = metrics(left, right)
                    angles = subspace_angles(left, right)
                    difference = left @ left.T - right @ right.T
                    np.testing.assert_allclose(result["projection"], 1., atol=1e-12)
                    np.testing.assert_allclose(result["frobenius"], np.linalg.norm(difference, "fro"), atol=1e-12)
                    np.testing.assert_allclose(
                        result["frobenius"] ** 2,
                        abs(left.shape[1] - right.shape[1]) + 2 * np.sum(np.sin(angles) ** 2),
                        atol=1e-12,
                    )
                    if alpha == beta == 0:
                        np.testing.assert_allclose(
                            [result[k] for k in ("spectral", "chordal", "geodesic")],
                            0., atol=1e-12,
                        )
                        np.testing.assert_allclose(result["frobenius"], 1., atol=1e-12)

    def test_visualizer_model_construction(self):
        pn.panel(self.player).get_root()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--notebook", type=Path,
        default=Path(__file__).resolve().parents[1] / "notebooks" / "KplaneDistances.ipynb",
    )
    args = parser.parse_args()
    KplaneDistanceChecks.namespace = load_definitions(args.notebook)
    unittest.main(argv=[str(__file__)], verbosity=2)


if __name__ == "__main__":
    main()
