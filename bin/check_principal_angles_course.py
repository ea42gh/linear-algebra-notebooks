#!/usr/bin/env python3
"""Check actual principal-angle course examples, snippets, and PCA displays."""

import argparse
import ast
import json
import re
import time
import unittest
from html.parser import HTMLParser
from pathlib import Path

import holoviews as hv
import numpy as np
import panel as pn
import param
from scipy.linalg import qr, subspace_angles, svd
from sklearn.decomposition import PCA


class CodeSnippets(HTMLParser):
    """Read executable code from the notebook's styled language panels."""

    def __init__(self, language):
        super().__init__()
        self.language = language
        self.active = False
        self.parts = []
        self.snippets = []

    def handle_starttag(self, tag, attrs):
        if tag == "code" and "language-" + self.language in dict(attrs).get("class", "").split():
            self.active = True
            self.parts = []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "code" and self.active:
            self.snippets.append("".join(self.parts))
            self.active = False


class PrincipalAngleCourseChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        hv.extension("bokeh", logo=False)
        cls.notebook = json.loads(
            (cls.notebook_dir / "KplaneDistanceComputations.ipynb").read_text(encoding="utf-8")
        )
        cls.namespace = dict(
            np=np, pn=pn, param=param, hv=hv, time=time,
            qr=qr, svd=svd, subspace_angles=subspace_angles, PCA=PCA,
        )
        for cell in cls.notebook["cells"]:
            source = "".join(cell["source"])
            if cell["cell_type"] != "code" or source.startswith("%%"):
                continue
            tree = ast.parse(source)
            definitions = [
                node for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.ClassDef))
            ]
            exec(compile(ast.Module(body=definitions, type_ignores=[]),
                         "notebook definitions", "exec"), cls.namespace)

    @classmethod
    def snippets(cls, language):
        fence = chr(96) * 3
        pattern = re.escape(fence) + language + r"\n(.*?)" + re.escape(fence)
        fenced = [
            snippet
            for cell in cls.notebook["cells"] if cell["cell_type"] == "markdown"
            for snippet in re.findall(pattern, "".join(cell["source"]), flags=re.S)
        ]
        parser = CodeSnippets(language)
        for cell in cls.notebook["cells"]:
            if cell["cell_type"] == "markdown":
                parser.feed("".join(cell["source"]))
        return fenced + parser.snippets

    def test_metrics_units_basis_invariance_and_projector_norms(self):
        metrics = self.namespace["principal_angle_metrics"]
        U = np.eye(4)[:, :2]
        for angles in ([0, 0], [0, 1e-10], [np.pi/6, np.pi/3],
                       [0, np.pi/2], [np.pi/2, np.pi/2]):
            angles = np.asarray(angles)
            V = U * np.cos(angles) + np.eye(4)[:, 2:] * np.sin(angles)
            expected = {
                "angle_rad": max(angles),
                "spectral": max(np.sin(angles)),
                "chordal": np.linalg.norm(np.sin(angles)),
                "geodesic": np.linalg.norm(angles),
            }
            Q = np.array([[0.6, -0.8], [0.8, 0.6]])
            for actual in (metrics(U, V), metrics(U @ Q, -V)):
                for key, value in expected.items():
                    np.testing.assert_allclose(actual[key], value, atol=2e-14)
            delta = U @ U.T - V @ V.T
            self.assertAlmostEqual(metrics(U, V)["spectral"], np.linalg.norm(delta, 2))
            self.assertAlmostEqual(np.sqrt(2)*metrics(U, V)["chordal"],
                                   np.linalg.norm(delta, "fro"))
        with self.assertRaises(ValueError):
            metrics(U[:, :1], U)

    def test_pca_slider_labels_reset_and_metric_selection(self):
        viewer = self.namespace["PCADriftViewer"]()
        for degrees in (-90, -30, 0, 30, 90):
            viewer.angle_slider.value = degrees
            radians = abs(np.deg2rad(degrees))
            self.assertAlmostEqual(viewer.angle_history[-1], abs(degrees), places=9)
            self.assertAlmostEqual(viewer.spectral_history[-1], np.sin(radians), places=12)
            self.assertAlmostEqual(viewer.chordal_history[-1], np.sin(radians), places=12)
            self.assertAlmostEqual(viewer.geodesic_history[-1], radians, places=12)
        count = len(viewer.elapsed_times)
        for selected, label in (
            ("Spectral", "Spectral distance"),
            ("Geodesic", "Geodesic distance [rad]"),
            ("Angle", "Principal angle [deg]"),
        ):
            viewer.metric_selector.value = selected
            self.assertEqual(viewer.metric_curve_pane.object.vdims[0].label, label)
            self.assertEqual(len(viewer.elapsed_times), count)
        np.testing.assert_array_equal(
            self.namespace["generate_rotated_data"](30),
            self.namespace["generate_rotated_data"](30),
        )
        viewer._on_reset()
        self.assertEqual(len(viewer.elapsed_times), 1)
        self.assertAlmostEqual(viewer.angle_history[-1], 90)
        pn.panel(viewer).get_root()

    def test_qr_svd_rank_diagnostics_and_plot(self):
        for degrees in (1e-10, 1e-5, 1, 30, 60, 89):
            actual = self.namespace["qr_svd_diagnostics"](degrees)
            self.assertAlmostEqual(actual["angle"], degrees/2, places=10)
            np.testing.assert_allclose(actual["r22"], np.sin(np.deg2rad(degrees)),
                                       rtol=1e-12)
            np.testing.assert_allclose(actual["ratio"], np.tan(np.deg2rad(degrees)/2),
                                       rtol=1e-12)
        panel = self.namespace["qr_vs_svd_stacked_annotated"](step_exp=0.5)
        panel.get_root()

    def test_displayed_python_snippets_execute(self):
        A = np.array([[1., -.01, 0], [0, .01, 1], [0, .03, 0]])
        scope = dict(np=np, subspace_angles=subspace_angles, A=A, B=A[:, :2])
        for snippet in self.snippets("python"):
            exec(compile(snippet, "displayed Python snippet", "exec"), scope)
        basis, rank, threshold = scope["basis_from_svd"](A, .05)
        self.assertEqual(rank, 2)
        self.assertGreater(threshold, .03)
        np.testing.assert_allclose(basis.T @ basis, np.eye(2), atol=1e-14)
        for rtol, expected_rank in ((0, 3), (.05, 2)):
            self.assertEqual(scope["basis_from_svd"](A, rtol)[1], expected_rank)
        E = np.eye(3)
        tiny = 1e-10
        V = np.column_stack((E[:, 0], np.cos(tiny)*E[:, 1]+np.sin(tiny)*E[:, 2]))
        np.testing.assert_allclose(scope["principal_angles"](E[:, :2], V),
                                   [0, tiny], atol=1e-20)

    def test_julia_rank_selection_and_small_right_angles(self):
        from juliacall import Main as jl

        jl.seval("using LinearAlgebra, Printf")
        jl.seval("V = [1.0 -.01 0; 0 .01 1; 0 .03 0]")
        for snippet in self.snippets("julia"):
            # The thin-QR snippet expects both A and B.
            jl.seval("A=copy(V); B=V[:,1:2]")
            jl.seval(snippet)
        jl.seval("V = [1.0 -.01 0; 0 .01 1; 0 .03 0]")
        source = next("".join(c["source"]) for c in self.notebook["cells"]
                      if "function example_principal_angles(" in "".join(c["source"]))
        jl.seval(source.split("\n", 1)[1].removesuffix("example_principal_angles();\n"))
        jl.seval(r"""
        let
            result = example_principal_angles(; show_output=false)
            @assert result.retained_rank == 2
            @assert result.singular_values[3] < result.threshold < result.singular_values[2]
            @assert result.full_projector_gap < 1e-14
            E = Matrix{Float64}(I, 4, 4)
            xy = E[1:3,1:2]
            @assert norm(result.bases["QR pivoted"]*result.bases["QR pivoted"]' - xy*xy') < 1e-14
            @assert norm(result.bases["SVD truncated"]*result.bases["SVD truncated"]' - xy*xy') < .01
            @assert norm(result.bases["QR first r"]*result.bases["QR first r"]' - xy*xy') > 1
            @assert size(result.bases["Full QR"],2) == 3
            @assert norm(result.angles["Full QR"]) < 1e-14
            @assert example_principal_angles(; rtol=0., show_output=false).retained_rank == 3
            @assert basis_from_svd(V; rtol=.05)[2] == 2
            U = E[:,1:2]
            for expected in ([0.,0.], [0.,1e-10], [pi/6,pi/3],
                             [0.,pi/2], [pi/2,pi/2])
                target = U*Diagonal(cos.(expected)) + E[:,3:4]*Diagonal(sin.(expected))
                actual = principal_angles_from_orthonormal_bases(U,target)
                @assert length(actual) == 2
                @assert isapprox(actual,expected; atol=1e-14,rtol=1e-12)
                metrics = distance_metrics(actual)
                @assert isapprox(metrics["spectral"],opnorm(U*U'-target*target');atol=1e-14)
                @assert isapprox(metrics["geodesic"],norm(expected);atol=1e-14)
            end
            # Non-square inner-product matrices retain zero singular directions.
            for target in (E[:,[1,3]], E[:,[1,3,4]])
                F=svd(U'*target;full=false)
                @assert F.S == [1.,0.]
                u=U*F.U[:,2]; v=target*F.V[:,2]
                @assert norm(u)==norm(v)==1
                @assert U'*v==zeros(2) && target'*u==zeros(size(target,2))
                @assert principal_angles_from_orthonormal_bases(U,target)==[0.,pi/2]
            end
        end
        """)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--notebook-dir", type=Path,
        default=Path(__file__).resolve().parents[1] / "notebooks",
    )
    PrincipalAngleCourseChecks.notebook_dir = parser.parse_args().notebook_dir
    unittest.main(argv=[__file__], verbosity=2)
