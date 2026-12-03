# Elementary Linear Algebra

Explore **Elementary Linear Algebra** concepts and algorithms through over 110 interactive Jupyter Notebooks. This repository is ideal for learners, educators, and researchers looking to deepen their understanding of linear algebra with Python, Julia, and visual tools.

### Wiki
- Explore the [Wiki](https://gitlab.com/ea42gh/elementary-linear-algebra/-/wikis/home).
- In particular, see [Highlights](https://gitlab.com/ea42gh/elementary-linear-algebra/-/wikis/Highlights)

---

## Access to Notebooks and Videos

### YouTube Channel
Enhance your learning with detailed video lectures and tutorials that accompany the notebooks:
- [YouTube Playlist](https://www.youtube.com/playlist?list=PLBDUlnmEqyXD_llq6wETUqRkJGRiu8wFU)

### Interactive Access via Binder

Run the notebooks interactively in your browser (slow):

- [![Binder](https://mybinder.org/badge_logo.svg)](https://mybinder.org/v2/gl/ea42gh%2Felementary-linear-algebra/master?urlpath=lab/tree/notebooks/Index.ipynb) opens Index.ipynb with jupyter lab

- [![Binder](https://mybinder.org/badge_logo.svg)](https://mybinder.org/v2/gl/ea42gh%2Felementary-linear-algebra/HEAD?urlpath=tree)   opens a directory view<br>
- [![Binder](https://mybinder.org/badge_logo.svg)](https://mybinder.org/v2/gl/ea42gh%2Felementary-linear-algebra/master?filepath=notebooks/Index.ipynb) opens Index.ipynb with links to individual notebooks<br>

---

## Repository Overview

### Notebook Index
The **Index.ipynb** notebook provides an overview and links to individual notebooks categorized by topic.

### Table of Contents
[**View Complete Contents**](List_of_Contents.md)

### Notes Directory
The **Notes** directory contains Obsidian-compatible markdown files summarizing the headings in each notebook. This is ideal for creating personalized notes.

### Directory Structure
- **notebooks/**: Read-only directory containing the lecture notebooks.
- **work/**: Writable directory for creating new notebooks and running computations.
- **tmp/**: Temporary directory for file storage during computations.

---

## Docker Image

The course image is built from the repository root with the Makefile. The
standard local build uses the existing base images:

```bash
make l_la_course
```

To force a clean rebuild:

```bash
make l_la_course NO_CACHE=1
```

Julia precompilation can be memory-intensive. On a low-memory machine, reduce build concurrency with:

```bash
make l_la_course JULIA_PRECOMPILE_TASKS=1
```

The default is two precompilation tasks; this setting changes build-time concurrency only.

Run the image-backed integration and notebook checks with:

```bash
make check_integration_smoke_docker
make check_notebooks_docker
```

For the subspace-distance notebook, run `python bin/check_kplane_distances.py`
in the course environment. This executes the notebook's Python definitions and
checks small-angle accuracy and formatting, principal-vector pairing, camera
units, distance identities, unequal-dimension containment, and heatmap/slice
coordinates at several resolutions.
It also constructs the Panel models; full notebook execution is a separate check.

Run `python bin/check_principal_angles_course.py` for the computational bridge.
It executes the displayed Python and Julia snippets and checks retained ranks,
full-space projector agreement, small and right angles, PCA metric units and
basis invariance, reproducible slider comparisons, and diagnostic plot models.
These checks also run in the integration smoke target.

Run `python bin/check_julia_magic.py` in the course environment to check the
Julia/IPython display bridge. These tests use actual Julia calls and capture
the resulting IPython MIME output; they also run in the integration smoke check.

Validate the three Grassmannian notebooks in the course environment with:

```bash
make check_grassmannian
make check_grassmannian GRASSMANNIAN_CHECK_ARGS=--execute
```

The first command runs API checks and the Intro, optimization, and Applications
regression scripts. They check exact/numerical worked examples, geodesic
invariants, derivatives and stopping criteria, clustering inputs, reproducible
controls, complex projector displays, and spectral/angle diagnostics. The
single-step geometry demo is also checked against the Julia optimizer, including
normalization, stationary points, and an oversized step that increases loss. The second
also executes all three notebooks in separate fresh kernels. It saves executed
copies and `execution.json` under `artifacts/grassmannian/`; source notebooks
are not overwritten. Pass `--report-dir PATH` or `--timeout SECONDS` through
`GRASSMANNIAN_CHECK_ARGS` to change execution settings.

Use `make check_grassmannian_docker GRASSMANNIAN_CHECK_ARGS=--execute` to run
against `NOTEBOOK_CHECK_IMAGE`. CI runs this target against its newly built
course image and retains the execution reports. Browser rendering and live
widget interaction require a separate browser check; numerical/model tests and
kernel execution alone do not establish that JavaScript or math rendered.

For a browser review, run `python bin/grassmannian_gallery.py` in the course
environment and open `http://127.0.0.1:5006/intro` (also available:
`optimization`, `geometry`, `beamforming`, `clustering`, `interpolation`, and
`spectral_gap`). The spectral-gap comparison isolates how channel eigenvalue
separation changes power loss at the same angular error.
The gallery loads the notebook definitions and text directly. Its optimization
curve uses the actual Julia implementation. Review the Course text tabs,
expand the worked answers, and exercise the controls before publishing.

The default local image is `la-course:1.1`. Override it with
`NOTEBOOK_CHECK_IMAGE=...` when testing another image tag.

Publish the multi-architecture course image to Docker Hub with `make la_course`.
Course builds use `COURSE_VERSION=1.1` and also tag the image as `latest` and
with its Julia/Python runtime versions. Override `COURSE_VERSION` for a future
release, for example `make la_course COURSE_VERSION=1.2`. The base-image
`VERSION` remains independent and defaults to `1.0`.

## Julia Cells in the Python Kernel

The course environment provides `%%julia` cells within the Python kernel.
The final value is displayed automatically using Julia's MIME representations,
including LaTeX, HTML, images, and ordinary text:

```julia
%%julia
U = [1//2 0; 0 1//3]
l_show(L"U = ", U)
```

A trailing `;` suppresses automatic output. Use `display(...)` to show an
intermediate value or several results within one cell. An explicit display
still appears when the cell ends with `;`. A final `display(...)` returns
`nothing`, so it produces no duplicate output. Julia source is evaluated
without rewriting function calls, and top-level loops use Julia REPL soft scope.
The Python-cell `l_show(...)` helper continues to display immediately.

After updating `binder/10-julia-magic.py` in a running container, also update
`/home/jovyan/.ipython/profile_default/startup/10-julia-magic.py` and restart
the notebook kernel. Updating those files does not update the saved image.

## Update the Repository

To update the repository without overwriting local changes, use:

```bash
git pull --ff-only origin master
```

If local commits or edits prevent a fast-forward update, resolve or save them
before pulling.

---

## Software and Packages Used

This repository leverages both Julia and Python programming languages to provide robust and interactive learning tools. Below are the key software packages and tools utilized:

- **matrixlayout** (Python): Layout engine for matrix/table TeX and SVG rendering.
- **LAFigureSpecs** (Python): Algorithms that build matrixlayout specs for GE/QR/eigen/SVD figures.
- **jupyter-tikz** (Python): LaTeX toolchain for rendering SVG in notebooks.
- **LAlatex** (Julia): LaTeX display helpers for Julia objects and symbolic expressions.
- **GenLAProblems** (Julia): Problem generators and display helpers used in notebooks.
- **Holoviews** and **Panel**: High-level libraries for interactive plotting and data visualization.  
  - Website: [Holoviz](http://holoviz.org/)

The complete list of dependencies and their installation commands is provided in the `binder/Dockerfile`.

---

## Key Features

This repository offers a comprehensive suite of interactive resources for learning linear algebra, including:

- **Extensive Coverage**: Over 100 Jupyter Notebooks, categorized by topic, covering a wide range of linear algebra concepts:
  - **Matrix Decompositions**: LU, QR, Cholesky, and Singular Value Decomposition (SVD)
  - **Gaussian Elimination**: Step-by-step guides for solving linear systems
  - **Eigenvalues and Eigenvectors**: Detailed explanations, computations, and applications
  - **Applications**: Explore uses in Data Science, Graph Theory, Cryptography, and more
- **Multilingual Implementations**: Examples and algorithms implemented in both Python and Julia for versatility and flexibility.
- **Interactive Learning**: Integration of visualizations, interactive tools, and LaTeX-styled equations for intuitive understanding.
- **Practical Examples**: Real-world applications and computational examples to bridge theory and practice.

---

## Contributions and Feedback

We encourage contributions and feedback from the community to improve and expand this repository.

### How to Contribute
1. **Fork this repository**: Create a copy of the project under your GitLab account.
2. **Create a feature branch**: Work on your changes in a new branch for better organization.
3. **Submit a pull request**: Clearly explain the purpose of your changes and how they enhance the repository.

### Feedback and Issues
Have questions, suggestions, or bug reports?  
Open an issue on this repository to share your feedback or start a discussion.

---

## Acknowledgments

This project would not have been possible without the support of the open-source community and the collaborative efforts of contributors worldwide. We are grateful to everyone who has contributed directly or indirectly to this repository.

### Special Thanks
- **Holoviz**: For providing high-quality libraries like Holoviews and Panel, enabling seamless interactive visualizations in Jupyter Notebooks.  
  - Website: [Holoviz](http://holoviz.org/)


We also extend our gratitude to educators, researchers, and learners who have shared their insights and feedback, helping us refine and expand this resource.

---

Enjoy exploring the fascinating world of linear algebra, and thank you for being part of our community!
