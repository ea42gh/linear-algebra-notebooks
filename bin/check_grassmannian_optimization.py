#!/usr/bin/env python3
"""Check the actual Julia loss, gradient, and optimizer from the course notebook."""

import argparse
import ast
import base64
import json
import unittest
from pathlib import Path

import holoviews as hv
import numpy as np
import panel as pn
import param


class OptimizationChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from juliacall import Main as jl

        cls.jl = jl
        notebook = json.loads(cls.notebook.read_text(encoding="utf-8"))
        sources = ["".join(c["source"]) for c in notebook["cells"]]
        example = next(s for s in sources if "function ex()" in s)
        definitions = example.split("function ex()", 1)[1].split("# Starting subspace", 1)[0]
        optimizer = next(s for s in sources if "function grassmann_optimize(" in s)
        optimizer = optimizer.split("\n", 1)[1].split("\nlosses = ex()", 1)[0]
        jl.seval("using LinearAlgebra, Random")
        jl.seval("function _ela_gradient_problem(T)\n" + definitions + "\nreturn f, grad_f\nend")
        jl.seval(optimizer)
        pn.extension("katex", "plotly")
        hv.extension("bokeh", "plotly", logo=False)
        source = next(s for s in sources if "class GrassmannStepDemo(" in s)
        tree = ast.parse(source)
        classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
        namespace = dict(np=np, pn=pn, param=param, hv=hv)
        exec(compile(ast.Module(body=classes, type_ignores=[]), str(cls.notebook), "exec"), namespace)
        cls.step_class = namespace["GrassmannStepDemo"]
        source = next(s for s in sources if "def gradient_projection_figure(" in s)
        definitions = [node for node in ast.parse(source).body
                       if isinstance(node, ast.FunctionDef)]
        exec(compile(ast.Module(body=definitions, type_ignores=[]),
                     str(cls.notebook), "exec"), namespace)
        cls.projection_data = staticmethod(namespace["gradient_projection_data"])
        cls.projection_figure = staticmethod(namespace["gradient_projection_figure"])
        source = next(s for s in sources if "class PlaneRotationDemo(" in s)
        definitions = [node for node in ast.parse(source).body
                       if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
        exec(compile(ast.Module(body=definitions, type_ignores=[]),
                     str(cls.notebook), "exec"), namespace)
        cls.plane_data = staticmethod(namespace["plane_rotation_data"])
        cls.plane_class = namespace["PlaneRotationDemo"]


    def test_gradient_direction_vectors_level_curves_and_plot(self):
        data = self.projection_data()
        u, G, R, radial = (data[key] for key in
                           ("u", "euclidean", "riemannian", "radial"))
        np.testing.assert_allclose(G, np.array([2, 1])/np.sqrt(2), atol=1e-14)
        np.testing.assert_allclose(R, np.array([1, -1])/(2*np.sqrt(2)), atol=1e-14)
        np.testing.assert_allclose(radial, 1.5*u, atol=1e-14)
        np.testing.assert_allclose(G, R+radial, atol=1e-14)
        self.assertAlmostEqual(u @ R, 0)
        self.assertAlmostEqual(data["level"], .75)
        figure = self.projection_figure()
        curves = {curve.label: curve for curve in figure.traverse(lambda e: e, [hv.Curve])}
        for label, expected in (("Euclidean gradient", G), ("Riemannian gradient", R),
                                ("Radial component (translated)", radial)):
            curve = curves[label]
            points = np.column_stack([curve.dimension_values(0), curve.dimension_values(1)])
            np.testing.assert_allclose(points[1]-points[0], expected, atol=1e-14)
            np.testing.assert_allclose(points[0], u+R if "translated" in label else u,
                                       atol=1e-14)
        for label, weighted in (("Unit circle", False), ("Level curve f=3/4", True)):
            curve = curves[label]
            x, y = curve.dimension_values(0), curve.dimension_values(1)
            np.testing.assert_allclose(x*x+(0.5 if weighted else 1)*y*y,
                                       .75 if weighted else 1, atol=1e-14)
        model = hv.renderer("bokeh").get_plot(figure).state
        self.assertEqual(model.frame_width, model.frame_height)

    def test_plane_rotation_geometry_score_and_gradient(self):
        for angle in (-90, -45, 0, 23, 60, 90):
            d = self.plane_data(angle)
            U, A, n = d["U"], d["A"], d["normal"]
            np.testing.assert_allclose(U.T @ U, np.eye(2), atol=1e-14)
            np.testing.assert_allclose(U @ U.T, np.eye(3)-np.outer(n, n), atol=1e-14)
            np.testing.assert_allclose(U[:, 0], [-6/np.sqrt(61), 5/np.sqrt(61), 0])
            np.testing.assert_allclose(U.T @ d["gradient"], 0, atol=1e-14)
            self.assertAlmostEqual(d["score"], (np.trace(A)-n@A@n)/2)
            h = 1e-5
            finite_difference = (self.plane_data(angle+np.rad2deg(h))["score"]
                                 -self.plane_data(angle-np.rad2deg(h))["score"])/(2*h)
            self.assertAlmostEqual(d["slope"], finite_difference, places=7)
        initial = self.plane_data(0)
        self.assertAlmostEqual(initial["score"], 2.5)
        self.assertAlmostEqual(initial["slope"], np.sqrt(61))
        self.assertAlmostEqual(np.linalg.norm(initial["gradient"]), np.sqrt(61))
        self.assertGreater(self.plane_data(1)["score"], initial["score"])
        self.assertLess(self.plane_data(-1)["score"], initial["score"])
        self.assertAlmostEqual(self.plane_data(90)["score"], 8/61)
        plus, minus = (self.plane_data(a)["U"] for a in (90, -90))
        np.testing.assert_allclose(plus@plus.T, minus@minus.T, atol=1e-14)

    def test_plane_plotly_surface_and_reactive_slider(self):
        demo = self.plane_class()
        root = pn.panel(demo).get_root()
        self.assertIsNotNone(root)
        camera = dict(eye=dict(x=2., y=-1., z=1.))
        demo.plot.relayout_data = {"scene.camera": camera}
        for angle in (35, 0, 90, -90):
            demo.slider.value = angle
            self.assertEqual(demo.angle_deg, angle)
            plot = demo.plot.object
            surface = plot["data"][0]
            self.assertEqual(surface["type"], "surface")
            def values(value):
                if isinstance(value, dict) and "bdata" in value:
                    return np.frombuffer(base64.b64decode(value["bdata"]), dtype=value["dtype"])
                return np.asarray(value).ravel()
            xyz = np.column_stack([values(surface[c]) for c in ("x", "y", "z")])
            np.testing.assert_allclose(xyz @ self.plane_data(angle)["normal"], 0, atol=1e-14)
            self.assertGreater(np.linalg.matrix_rank(xyz), 1)
            self.assertEqual(plot["layout"]["scene"]["uirevision"], "plane-rotation")
            self.assertEqual(plot["layout"]["scene"]["aspectmode"], "cube")
            self.assertEqual(plot["layout"]["scene"]["camera"]["eye"], camera["eye"])
            self.assertIn(f"{angle:.0f}", demo.info.object)
            self.assertIn(f'{self.plane_data(angle)["score"]:.3f}', demo.info.object)

    def test_visualized_exact_step(self):
        data = self.step_class.step_data(45, 0.25)
        np.testing.assert_allclose(data["gradient"], np.sqrt(2)*np.array([-1, 1]), atol=1e-14)
        np.testing.assert_allclose(data["trial"], np.array([3, 1])/(2*np.sqrt(2)), atol=1e-14)
        np.testing.assert_allclose(data["q"], np.array([3, 1])/np.sqrt(10), atol=1e-14)
        np.testing.assert_allclose([data["loss_before"], data["loss_after"]], [1, 1/5], atol=1e-14)

    def test_visualized_step_invariants_and_limits(self):
        for angle in (-90, -45, 0, 15, 45, 90):
            for alpha in (0, 0.25, 0.75):
                d = self.step_class.step_data(angle, alpha)
                np.testing.assert_allclose(d["u"] @ d["gradient"], 0, atol=1e-14)
                np.testing.assert_allclose(d["q"] @ d["q"], 1, atol=1e-14)
                np.testing.assert_allclose(d["q"], d["trial"]/np.linalg.norm(d["trial"]), atol=1e-14)
                np.testing.assert_allclose(d["trial"] @ d["trial"],
                                           1+alpha**2*np.linalg.norm(d["gradient"])**2, atol=1e-14)
                np.testing.assert_allclose(d["loss_after"], 2*np.sin(d["theta_new"])**2, atol=1e-14)
        d = self.step_class.step_data(90, .25)
        np.testing.assert_allclose(d["gradient"], 0, atol=1e-14)
        np.testing.assert_allclose(d["loss_after"], 2, atol=1e-14)
        d = self.step_class.step_data(15, .75)
        self.assertGreater(d["loss_after"], d["loss_before"])

    def test_visualization_matches_julia_optimizer_and_plots(self):
        step = self.jl.seval(r'''
        (theta, alpha) -> begin
            U = reshape([cos(theta), sin(theta)], 2, 1)
            T = reshape([1.0, 0.0], 2, 1)
            f, grad_f = _ela_gradient_problem(T)
            grassmann_optimize(f, grad_f, U; t=alpha, max_iter=1, tol=0.0)
        end
        ''')
        for angle, alpha in ((45, .25), (15, .75), (-30, .1)):
            data = self.step_class.step_data(angle, alpha)
            result, losses = step(np.deg2rad(angle), alpha)
            q = np.asarray(result)
            np.testing.assert_allclose(q @ q.T, np.outer(data["q"], data["q"]), atol=1e-14)
            np.testing.assert_allclose(list(losses), [data["loss_before"], data["loss_after"]], atol=1e-14)
        demo = self.step_class()
        root = pn.panel(demo).get_root()
        self.assertIsNotNone(root)
        for angle, alpha in ((0, 0), (90, .75), (15, .75)):
            demo.param.update(angle_deg=angle, step_size=alpha)
            geometry = hv.renderer("bokeh").get_plot(demo.geometry())
            self.assertEqual(geometry.state.frame_width, geometry.state.frame_height)
            hv.renderer("bokeh").get_plot(demo.objective())
            self.assertIn("f(q)", demo.summary.object)

    def test_directional_derivatives(self):
        self.jl.seval(r'''
        let
            rng = MersenneTwister(42)
            U = Matrix(qr(randn(rng, 5, 2)).Q)
            T = Matrix(qr(randn(rng, 5, 2)).Q)
            f, grad_f = _ela_gradient_problem(T)
            G = grad_f(U)
            E = randn(rng, 5, 2)
            Z = (I - U*U') * E
            h = 1e-6
            # Both an ambient perturbation and a curve on the Grassmannian.
            fd = (f(U + h*E) - f(U - h*E)) / (2h)
            @assert isapprox(fd, dot(G, E); rtol=1e-6, atol=1e-8)
            plus = Matrix(qr(U + h*Z).Q)
            minus = Matrix(qr(U - h*Z).Q)
            fd_tangent = (f(plus) - f(minus)) / (2h)
            R = (I - U*U') * G
            @assert isapprox(fd_tangent, dot(R, Z); rtol=1e-6, atol=1e-8)
            @assert norm(U' * R) < 1e-13
        end
        ''')

    def test_convergence_to_target(self):
        self.jl.seval(r'''
        let
            U = [1.0 0.0; 0.0 1.0; 0.0 0.0]
            T = [1.0 0.0; 0.0 cos(pi/6); 0.0 sin(pi/6)]
            f, grad_f = _ela_gradient_problem(T)
            final, losses = grassmann_optimize(f, grad_f, U; t=0.1, max_iter=100)
            @assert isapprox(first(losses), 0.5; atol=1e-14)
            @assert all(diff(losses) .<= 1e-13)
            @assert last(losses) < 1e-6
            @assert norm(final' * final - I) < 1e-13
            @assert norm(final * final' - T * T') < 1e-3
            @assert isapprox(f(final), last(losses); atol=1e-14)
            @assert norm((I - final*final') * grad_f(final)) <= 1e-6
        end
        ''')

    def test_basis_invariance_and_stationary_target(self):
        self.jl.seval(r'''
        let
            rng = MersenneTwister(17)
            U = Matrix(qr(randn(rng, 4, 2)).Q)
            T = Matrix(qr(randn(rng, 4, 2)).Q)
            Q = [cos(0.3) -sin(0.3); sin(0.3) cos(0.3)]
            f, grad_f = _ela_gradient_problem(T)
            @assert isapprox(f(U), f(U*Q); atol=1e-14)
            R = (I - U*U') * grad_f(U)
            RQ = (I - U*U') * grad_f(U*Q)
            @assert isapprox(RQ, R*Q; atol=1e-13)
            final, losses = grassmann_optimize(f, grad_f, T; t=0.1)
            @assert all(abs.(losses) .< 1e-25)
            @assert norm(final * final' - T * T') < 1e-13
        end
        ''')

    def test_iteration_limit_history(self):
        self.jl.seval(r'''
        let
            U = [1.0 0.0; 0.0 1.0; 0.0 0.0]
            T = [1.0 0.0; 0.0 cos(pi/6); 0.0 sin(pi/6)]
            f, grad_f = _ela_gradient_problem(T)
            for updates in (0, 1, 3)
                final, losses = grassmann_optimize(f, grad_f, U; t=0.1, max_iter=updates, tol=0)
                @assert length(losses) == updates + 1
                @assert isapprox(first(losses), f(U); atol=1e-14)
                @assert isapprox(last(losses), f(final); atol=1e-14)
                if updates == 1
                    expected = [1.0 0.0; 0.0 10/sqrt(103); 0.0 sqrt(3)/sqrt(103)]
                    @assert isapprox(final*final', expected*expected'; atol=1e-14)
                    @assert isapprox(last(losses), 49/206; atol=1e-14)
                end
            end
        end
        ''')

    def test_loss_plateaus_do_not_imply_stationarity(self):
        self.jl.seval(r'''
        let
            U = [1.0 0.0; 0.0 1.0; 0.0 0.0]
            T = [1.0 0.0; 0.0 cos(pi/6); 0.0 sin(pi/6)]
            f, grad_f = _ela_gradient_problem(T)
            # A tiny step barely changes the loss, but the gradient remains large.
            final, losses = grassmann_optimize(f, grad_f, U; t=1e-14, max_iter=4)
            @assert length(losses) == 5
            @assert maximum(abs.(diff(losses))) < 1e-6
            @assert norm((I - final*final') * grad_f(final)) > 1
            # An oversized step oscillates with nearly constant loss.
            final, losses = grassmann_optimize(f, grad_f, U; t=1.0, max_iter=4)
            @assert length(losses) == 5
            @assert all(isapprox(loss, 0.5; atol=1e-12) for loss in losses)
            @assert norm((I - final*final') * grad_f(final)) > 1
            @assert isapprox(final*final', U*U'; atol=1e-12)
            first_step = grassmann_optimize(f, grad_f, U; t=1.0, max_iter=1)[1]
            tilted = [1.0 0.0; 0.0 cos(pi/3); 0.0 sin(pi/3)]
            @assert isapprox(first_step*first_step', tilted*tilted'; atol=1e-12)
        end
        ''')

    def test_invalid_stopping_parameters(self):
        self.jl.seval(r'''
        let
            U = [1.0 0.0; 0.0 1.0; 0.0 0.0]
            f, grad_f = _ela_gradient_problem(U)
            for options in ((t=0.0,), (t=-0.1,), (t=Inf,),
                            (max_iter=-1,), (tol=-1.0,), (tol=NaN,))
                rejected = try
                    grassmann_optimize(f, grad_f, U; options...)
                    false
                catch err
                    err isa ArgumentError
                end
                @assert rejected
            end
        end
        ''')

    def test_stationary_maximum_is_not_a_minimum(self):
        self.jl.seval(r'''
        let
            U = reshape([0.0, 1.0], 2, 1)
            T = reshape([1.0, 0.0], 2, 1)
            f, grad_f = _ela_gradient_problem(T)
            @assert isapprox(f(U), 2; atol=1e-14) && f(T) == 0
            @assert norm((I - U*U') * grad_f(U)) == 0
            final, losses = grassmann_optimize(f, grad_f, U; max_iter=10)
            @assert length(losses) == 1
            @assert final == U && isapprox(last(losses), 2; atol=1e-14)
        end
        ''')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notebook", type=Path,
                        default=Path(__file__).resolve().parents[1] / "notebooks" / "GrassmannianGeodesicsOptimization.ipynb")
    OptimizationChecks.notebook = parser.parse_args().notebook
    unittest.main(argv=[__file__], verbosity=2)
