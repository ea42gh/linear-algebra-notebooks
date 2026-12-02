#!/usr/bin/env python3
"""Serve notebook text and the actual Python demos for manual/browser validation."""

import argparse
import ast
import html
import json
import re
import runpy
import warnings
from pathlib import Path

import colorcet as cc
import holoviews as hv
import numpy as np
import panel as pn
import param
import plotly.graph_objects as go
from scipy.linalg import qr, svd
from scipy.optimize import linear_sum_assignment
from scipy.spatial.transform import Rotation as R
from sklearn.cluster import KMeans, SpectralClustering
from sklearn.decomposition import PCA
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import adjusted_rand_score, confusion_matrix


ROOT = Path(__file__).resolve().parents[1]
pn.config.js_files["paper"] = "https://cdnjs.cloudflare.com/ajax/libs/paper.js/0.12.18/paper-full.min.js"
pn.extension("plotly", "mathjax", "katex")
hv.extension("bokeh", logo=False)


def notebook_data(name):
    return json.loads((ROOT / "notebooks" / name).read_text(encoding="utf-8"))


def definitions(notebook):
    namespace = globals().copy()
    for cell in notebook["cells"]:
        source = "".join(cell["source"])
        if cell["cell_type"] != "code" or source.lstrip().startswith("%"):
            continue
        nodes = [node for node in ast.parse(source).body if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "notebook definitions", "exec"), namespace)
    return namespace


class NotebookText(pn.pane.Markdown):
    """Preserve Jupyter's single-dollar math while previewing it through Panel."""

    def _transform_object(self, obj):
        formulas = []

        def protect(match):
            formulas.append(match.group(1))
            return f"ELAMATHPLACEHOLDER{len(formulas)-1}END"

        protected = re.sub(r"(?<!\\)\$(.*?)(?<!\\)\$", protect, obj, flags=re.S)
        rendered = super()._transform_object(protected)
        for i, formula in enumerate(formulas):
            # Panel's Markdown pane recognizes double dollars; notebook sources
            # retain the course's single-dollar convention.
            formula = formula.replace("<", r"\lt ").replace(">", r"\gt ")
            rendered["object"] = rendered["object"].replace(
                f"ELAMATHPLACEHOLDER{i}END", html.escape("$$" + formula + "$$"))
        return rendered


def course_text(notebook):
    return NotebookText("\n\n".join("".join(c["source"]) for c in notebook["cells"]
                                  if c["cell_type"] == "markdown"), width=1000)


def state_pane(callback, *parameters):
    def render(*_):
        return pn.pane.HTML('<pre id="validation-state">' + html.escape(json.dumps(callback())) + '</pre>')
    return pn.bind(render, *parameters)


def intro():
    notebook = notebook_data("GrassmannianIntro.ipynb")
    ns = definitions(notebook)
    line = ns["Gr_1_2_Viewer"]()
    plane = ns["Gr_2_3_Viewer"]()
    geodesic = ns["GeodesicViewer"]()
    state = state_pane(lambda: dict(angle=line.angle, step=geodesic.step),
                       line.param.angle, geodesic.param.step)
    return pn.Column(pn.Tabs(("Demos", pn.Column(line, plane, geodesic)),
                             ("Course text", course_text(notebook)), dynamic=True), state)


def optimization():
    notebook = notebook_data("GrassmannianGeodesicsOptimization.ipynb")
    module = runpy.run_path(str(ROOT / "bin/check_grassmannian_optimization.py"), run_name="gallery_checks")
    checks = module["OptimizationChecks"]
    checks.notebook = ROOT / "notebooks/GrassmannianGeodesicsOptimization.ipynb"
    checks.setUpClass()
    checks.jl.seval("using LATeachingSuite, LinearAlgebra, LaTeXStrings, Random")
    source = next("".join(c["source"]) for c in notebook["cells"] if "function ex()" in "".join(c["source"]))
    checks.jl.seval(source.split("\n", 1)[1])
    losses = list(checks.jl.seval("ex()"))
    curve = hv.Curve((np.arange(len(losses)), losses), 'Iteration', 'Loss').opts(
        width=700, height=350, tools=['hover'], title='Actual Julia Optimization Loss')
    demo = definitions(notebook)["GrassmannStepDemo"]()
    state = state_pane(
        lambda: dict(angle=demo.angle_deg, step_size=demo.step_size,
                     loss_after=demo.step_data(demo.angle_deg, demo.step_size)["loss_after"]),
        demo.param.angle_deg, demo.param.step_size)
    return pn.Column(pn.Tabs(("Computation", pn.Column(demo, curve)),
                             ("Course text", course_text(notebook)), dynamic=True), state)


def geometry():
    notebook = notebook_data("GrassmannianApplications.ipynb")
    ns = definitions(notebook)
    demo = ns["SubspaceGeometryDemo"]()
    def state():
        X = demo._sample_points(demo.B1, demo.samples[0], demo.spread_factor, np.zeros(3))
        return dict(seed=demo.seed, count=demo.points_per_cluster, labels=demo.show_clusters,
                    checksum=float(np.sum(X)))
    return pn.Column(demo, state_pane(state, demo.param.seed, demo.param.samples,
                                      demo.param.points_per_cluster, demo.param.show_clusters))


def beamforming():
    notebook = notebook_data("GrassmannianApplications.ipynb")
    ns = definitions(notebook)
    diagram_source = next("".join(c["source"]) for c in notebook["cells"]
                          if "from panel_mermaid import MermaidDiagram" in "".join(c["source"]))
    exec(compile(diagram_source, "MIMO diagram", "exec"), ns)
    demo = ns["BeamformingDemo"]()
    def state():
        H, U = demo.experiment
        return dict(seed=demo.seed, steps=demo.steps, channel=demo.channel_type,
                    checksum=float(np.linalg.norm(H)**2),
                    unique=demo.optimal_subspace(H, U.shape[1]) is not None)
    text = pn.Column(course_text(notebook), pn.Row(ns["txt"], ns["dg"]))
    return pn.Column(pn.Tabs(("Demo", pn.Column(demo)), ("Course text", text), dynamic=True),
                     state_pane(state, demo.param.experiment, demo.param.steps))


def clustering():
    notebook = notebook_data("GrassmannianApplications.ipynb")
    demo = definitions(notebook)["SubspaceClusteringDemo"]()
    return pn.Column(demo, state_pane(lambda: dict(seed=demo.seed), demo.param.seed))


def spectral_gap():
    notebook = notebook_data("GrassmannianApplications.ipynb")
    demo = definitions(notebook)["SpectralGapDemo"]()
    return pn.Column(pn.Tabs(("Comparison", pn.Column(demo)),
                             ("Course text", course_text(notebook)), dynamic=True),
                     state_pane(lambda: dict(
                         angle=demo.angle_deg, gap=demo.comparison_gap,
                         loss=demo.measure(demo.angle_deg, demo.comparison_gap)["loss"]),
                         demo.param.angle_deg, demo.param.comparison_gap))


def interpolation():
    notebook = notebook_data("GrassmannianApplications.ipynb")
    demo = definitions(notebook)["GrassmannInterpolationDemo"]()
    return pn.Column(demo, state_pane(lambda: dict(angle=demo.max_angle_deg, n=demo.n, k=demo.k),
                                      demo.param.max_angle_deg, demo.param.n, demo.param.k))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5006)
    parser.add_argument("--address", default="127.0.0.1")
    parser.add_argument("--websocket-origin", action="append",
                        help="allowed browser host:port (repeat for additional origins)")
    args = parser.parse_args()
    pn.serve(dict(intro=intro, optimization=optimization, geometry=geometry,
                  beamforming=beamforming, clustering=clustering, interpolation=interpolation,
                  spectral_gap=spectral_gap),
             port=args.port, address=args.address,
             websocket_origin=args.websocket_origin or [f"127.0.0.1:{args.port}", f"localhost:{args.port}"],
             show=False)
