#!/usr/bin/env python3
"""Check the principal-vector geodesic used by the Intro notebook animation."""

import argparse
import ast
import json
import unittest
from pathlib import Path

import numpy as np
import panel as pn
import param
import plotly.graph_objects as go
from scipy.linalg import subspace_angles
from scipy.spatial.transform import Rotation as R


class GeodesicChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pn.extension("plotly")
        namespace = dict(np=np, pn=pn, param=param, go=go, R=R)
        notebook = json.loads(cls.notebook.read_text(encoding="utf-8"))
        cls.cells = notebook["cells"]
        source = next("".join(c["source"]) for c in notebook["cells"]
                      if "class GeodesicViewer(" in "".join(c["source"]))
        tree = ast.parse(source)
        exec(compile(tree, str(cls.notebook), "exec"), namespace)
        cls.viewer_class = namespace["GeodesicViewer"]
        source = next("".join(c["source"]) for c in cls.cells
                      if "class Gr_1_2_Viewer(" in "".join(c["source"]))
        exec(compile(ast.parse(source), str(cls.notebook), "exec"), namespace)
        cls.line_class = namespace["Gr_1_2_Viewer"]
        source = next("".join(c["source"]) for c in cls.cells
                      if "class Gr_2_3_Viewer(" in "".join(c["source"]))
        exec(compile(ast.parse(source), str(cls.notebook), "exec"), namespace)
        cls.plane_class = namespace["Gr_2_3_Viewer"]

    def test_plane_rotation_and_principal_angle_are_distinguished(self):
        for degrees in (-180, -90, -30, 0, 30, 90, 150, 180):
            viewer = self.plane_class(theta_2=10*degrees)
            alpha = np.deg2rad(degrees)
            principal = np.rad2deg(np.arccos(np.clip(abs(np.cos(alpha)), 0, 1)))
            self.assertEqual(viewer.fig_pane.object.layout.title.text,
                             f"Largest principal angle: θ = {principal:.2f}°")
            self.assertIn(rf"\alpha &= {degrees:.1f}^\circ", viewer.latex_pane.object)
            expected_norm = np.sqrt(2)*abs(np.sin(alpha))
            self.assertIn(rf"\Vert_F &= {expected_norm:.2f}", viewer.latex_pane.object)

    def test_line_viewer_controls_and_formula(self):
        viewer = self.line_class()
        layout = pn.panel(viewer)
        self.assertIsInstance(layout, pn.Row)
        self.assertIn(viewer.slider, layout.select(pn.widgets.FloatSlider))
        for angle in (0, 45, 180):
            viewer.slider.value = angle
            self.assertEqual(viewer.canvas.angle, angle)
            self.assertIn(f"{angle:.2f}", viewer.latex_pane.object)
            self.assertNotIn("<div", viewer.latex_pane.object)
        layout.get_root()

    def check_path(self, U, V):
        ts = np.linspace(0, 1, 17)
        frames, left, right, angles = self.viewer_class._geodesic_frames(U, V, ts)
        expected_angles = np.sort(subspace_angles(U, V))
        # SciPy's large-angle branch can lose accuracy at a shared direction.
        np.testing.assert_allclose(np.cos(angles), np.cos(expected_angles), atol=2e-14)
        np.testing.assert_allclose(np.linalg.norm(angles), np.linalg.norm(expected_angles), atol=2e-14)
        np.testing.assert_allclose(frames[0], left, atol=2e-14)
        np.testing.assert_allclose(frames[-1], right, atol=2e-14)
        np.testing.assert_allclose(left @ left.T, U @ U.T, atol=2e-14)
        np.testing.assert_allclose(right @ right.T, V @ V.T, atol=2e-14)
        for t, frame in zip(ts, frames):
            np.testing.assert_allclose(frame.T @ frame, np.eye(U.shape[1]), atol=2e-14)
            for reference, scale in ((U, t), (V, 1 - t)):
                measured = np.sort(subspace_angles(reference, frame))
                np.testing.assert_allclose(np.cos(measured),
                                           np.cos(scale * angles), atol=2e-14)
                np.testing.assert_allclose(np.linalg.norm(measured),
                                           scale * np.linalg.norm(angles), atol=2e-14)
                difference = frame @ frame.T - reference @ reference.T
                np.testing.assert_allclose(np.linalg.norm(difference, "fro"),
                                           np.sqrt(2) * np.linalg.norm(np.sin(scale * angles)),
                                           atol=2e-14)
        return frames

    def test_animation_and_shared_direction(self):
        viewer = self.viewer_class()
        frames = np.stack((viewer.arc1, viewer.arc2), axis=2)
        self.check_path(frames[0], frames[-1])
        np.testing.assert_allclose(viewer.principal_angles,
                                   [0, np.arccos(1 / np.sqrt(3))], atol=2e-14)
        np.testing.assert_allclose(viewer.arc1, np.tile(viewer.u1, (30, 1)), atol=2e-14)
        for step in (0, 14, 29):
            viewer.step = step
            surface = viewer.fig_pane.object.data[0]
            corners = np.column_stack((surface.x, surface.y, surface.z))
            P = frames[step] @ frames[step].T
            np.testing.assert_allclose(corners @ P, corners, atol=2e-14)
            self.assertIn(f"t = {viewer.t_vals[step]:.2f}",
                          viewer.fig_pane.object.layout.title.text)
        pn.panel(viewer).get_root()

    def test_zero_small_and_right_angles(self):
        U = np.eye(4)[:, :2]
        for alpha, beta in ((0, 0), (0, 0.4), (1e-10, 0.4),
                            (0, np.pi / 2), (np.pi / 2, np.pi / 2)):
            with self.subTest(angles=(alpha, beta)):
                V = U * np.cos([alpha, beta]) + np.eye(4)[:, 2:] * np.sin([alpha, beta])
                self.check_path(U, V)
                _, _, _, angles = self.viewer_class._geodesic_frames(U, V, [0, 1])
                np.testing.assert_allclose(angles, [alpha, beta], atol=2e-14)

    def test_basis_invariance(self):
        rng = np.random.default_rng(42)
        U = np.linalg.qr(rng.normal(size=(6, 2)))[0]
        V = np.linalg.qr(rng.normal(size=(6, 2)))[0]
        Q = np.linalg.qr(rng.normal(size=(2, 2)))[0]
        R = np.linalg.qr(rng.normal(size=(2, 2)))[0]
        a, b = self.check_path(U, V), self.check_path(U @ Q, V @ R)
        for x, y in zip(a, b):
            np.testing.assert_allclose(x @ x.T, y @ y.T, atol=2e-14)

    def test_julia_example_stationary_and_rotating_columns(self):
        from juliacall import Main as jl

        source = next("".join(c["source"]) for c in self.cells
                      if "function ex_2_3(" in "".join(c["source"]))
        definitions = source.split("\n", 1)[1].split("Random.seed!")[0]
        jl.seval("using LATeachingSuite, LinearAlgebra, Random, LaTeXStrings")
        jl.seval(definitions)
        jl.seval(r'''
        let
            E = Matrix{Float64}(I, 4, 4)
            U = E[:, 1:2]
            for angles in ([0.0, 0.0], [0.0, 0.4], [1e-10, 0.4],
                           [0.0, pi/2], [pi/2, pi/2])
                V = U * Diagonal(cos.(angles)) + E[:, 3:4] * Diagonal(sin.(angles))
                _, _, ts, frames, evolution = ex_2_3(U, V; show_output=false)
                @assert isapprox(frames[1] * frames[1]', U * U'; atol=2e-14)
                @assert isapprox(frames[end] * frames[end]', V * V'; atol=2e-14)
                for (t, frame, measured) in zip(ts, frames, evolution)
                    @assert size(frame) == (4, 2)
                    @assert isapprox(frame' * frame, I; atol=2e-14)
                    expected = sqrt(2) * norm(sin.(t .* angles))
                    @assert isapprox(norm(frame * frame' - U * U'), expected; atol=2e-14)
                    @assert isapprox(measured, rad2deg.(t .* angles); atol=1e-10)
                end
            end
            # A change of endpoint bases must preserve the path of subspaces.
            V = U * Diagonal(cos.([0.2, 0.4])) + E[:, 3:4] * Diagonal(sin.([0.2, 0.4]))
            Q = [cos(0.3) -sin(0.3); sin(0.3) cos(0.3)]
            R = [cos(0.7) -sin(0.7); sin(0.7) cos(0.7)]
            a = ex_2_3(U, V; show_output=false)[4]
            b = ex_2_3(U * Q, V * R; show_output=false)[4]
            @assert all(isapprox(x*x', y*y'; atol=2e-14) for (x, y) in zip(a, b))
        end
        ''')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notebook", type=Path,
                        default=Path(__file__).resolve().parents[1] / "notebooks" / "GrassmannianIntro.ipynb")
    GeodesicChecks.notebook = parser.parse_args().notebook
    unittest.main(argv=[__file__], verbosity=2)
