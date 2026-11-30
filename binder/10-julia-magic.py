# 10-julia-magic.py
#
# Runs once at Python kernel startup.
# Provides:
#   - %%julia cell magic
#   - automatic LAlatex activation
#   - l_show(...) that renders LaTeX in both Julia and Python contexts

import os
import re
from numbers import Number

from IPython import get_ipython
from IPython.display import Latex, display

os.environ.setdefault("JULIA_PROJECT", "/home/jovyan/.julia_env")
os.environ.setdefault("JULIACALL_PROJECT", "/home/jovyan/.julia_env")
os.environ.setdefault("PYTHON_JULIACALL_EXE", "/usr/local/julia/bin/julia")
os.environ.setdefault("PYTHON_JULIACALL_PROJECT", "/home/jovyan/.julia_env")
os.environ.setdefault("PYJULIAPKG_PROJECT", "/home/jovyan/.julia_env")
os.environ.setdefault("JULIAPKG_PROJECT", "/home/jovyan/.julia_env")
os.environ["PYTHON_JULIACALL_AUTOLOAD_IPYTHON_EXTENSION"] = "no"


_jl = None


def _ensure_julia():
    global _jl
    if _jl is None:
        from juliacall import Main as jl

        _jl = jl
        _initialize_julia(jl)
    return _jl


# ------------------------------------------------------------------
# Julia display bridge and teaching helpers
# ------------------------------------------------------------------

def _initialize_julia(jl):
    jl.seval("""
using PythonCall
""")

    jl.seval(r'''
import Base64, REPL
const _py_display = PythonCall.pyimport("IPython.display")
const _ela_display_mimes = (
    "text/html", "text/latex", "image/svg+xml", "image/png", "image/jpeg",
    "text/markdown", "text/plain",
)

struct ELANotebookDisplay <: AbstractDisplay end

Base.displayable(::ELANotebookDisplay, ::MIME{mime}) where {mime} =
    string(mime) in _ela_display_mimes

function _ela_mime_data(mime, x)
    io = IOBuffer()
    show(IOContext(io, :limit => true), MIME(mime), x)
    bytes = take!(io)
    return mime in ("image/png", "image/jpeg") ? Base64.base64encode(bytes) : String(bytes)
end

function Base.display(::ELANotebookDisplay, x)
    bundle = PythonCall.pybuiltins.dict()
    bundle["text/plain"] = _ela_mime_data("text/plain", x)
    for mime in _ela_display_mimes[1:end-1]
        if showable(MIME(mime), x)
            bundle[mime] = _ela_mime_data(mime, x)
            break
        end
    end
    _py_display.display(bundle; raw=true)
    return nothing
end

function Base.display(::ELANotebookDisplay, mime::MIME, x)
    displayable(ELANotebookDisplay(), mime) || throw(MethodError(display, (mime, x)))
    bundle = PythonCall.pybuiltins.dict()
    bundle[string(mime)] = _ela_mime_data(string(mime), x)
    _py_display.display(bundle; raw=true)
    return nothing
end

const _ela_notebook_display = ELANotebookDisplay()
pushdisplay(_ela_notebook_display)

function _ela_execute_cell(code::String)
    value = Base.include_string(REPL.softscope, Main, code, "%%julia")
    if value !== nothing && !REPL.ends_with_semicolon(code)
        display(_ela_notebook_display, value)
    end
    return nothing
end
''')

    jl.seval("""
using LAlatex, LinearAlgebra, LaTeXStrings, Random

function _using_optional_package(name::String)
    try
        Base.eval(Main, Meta.parse("using " * name))
    catch err
        msg = sprint(showerror, err)
        if !(err isa ArgumentError && occursin("Package " * name * " not found", msg))
            rethrow()
        end
    end
    return nothing
end

for name in ("GenLAProblems", "BlockArrays", "RowEchelon", "Latexify")
    _using_optional_package(name)
end

function _lalatex_python_l_show(args, raw_latex_flags; kwargs...)
    converted = map(args, raw_latex_flags) do arg, is_raw_latex
        is_raw_latex ? LaTeXString(String(arg)) : arg
    end
    return LAlatex.L_show(converted...; kwargs...)
end
""")

# ------------------------------------------------------------------
# Python-side l_show for normal Python cells
# ------------------------------------------------------------------

class RawLatex(str):
    """Marker for strings that should be passed to Julia as LaTeXString."""

    _lalatex_raw_latex = True


def L(value):
    """Wrap a Python string as raw LaTeX for the l_show helper."""
    return RawLatex(value)


def L_show(*args, **kwargs):
    """
    Python-side L_show:
    calls Julia's L_show and returns the raw LaTeX string.
    """
    jl = _ensure_julia()
    converted_args, raw_latex_flags = _convert_args(args)
    return str(jl._lalatex_python_l_show(converted_args, raw_latex_flags, **kwargs))


def l_show(*args, **kwargs):
    """
    Python-side l_show:
    calls Julia's L_show and displays the result.
    """
    raw = L_show(*args, **kwargs)
    raw = raw.replace("\\text{", "\\mathrm{")
    raw = _mathjax_text_fallback(raw)
    display(Latex(raw))
    return None


def _convert_args(args):
    converted = []
    raw_latex_flags = []
    for arg in args:
        converted_arg, is_raw_latex = _convert_arg(arg)
        converted.append(converted_arg)
        raw_latex_flags.append(is_raw_latex)
    return tuple(converted), tuple(raw_latex_flags)


def _convert_arg(value):
    if _is_raw_latex(value):
        return str(value), True
    if _is_2d_list(value):
        return _list_to_julia_matrix(value), False
    return value, False


def _is_raw_latex(value):
    return isinstance(value, RawLatex) or bool(getattr(value, "_lalatex_raw_latex", False))


def _is_2d_list(value):
    if not isinstance(value, (list, tuple)) or not value:
        return False
    if not all(isinstance(row, (list, tuple)) for row in value):
        return False
    row_len = len(value[0])
    if row_len == 0:
        return False
    for row in value:
        if len(row) != row_len:
            return False
        if not all(isinstance(item, Number) for item in row):
            return False
    return True


def _list_to_julia_matrix(value):
    jl = _ensure_julia()
    rows = []
    for row in value:
        rows.append(" ".join(_format_julia_number(item) for item in row))
    expr = "[" + "; ".join(rows) + "]"
    return jl.seval(expr)


def _format_julia_number(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, complex):
        re_part = _format_julia_number(value.real)
        im_part = _format_julia_number(abs(value.imag))
        sign = "+" if value.imag >= 0 else "-"
        return f"{re_part} {sign} {im_part}*im"
    return str(value)


def _mathjax_text_fallback(latex_string):
    def replace_text(match):
        content = match.group(1)
        content = content.replace("\\", "\\\\")
        content = content.replace(" ", "\\,")
        return "\\mathrm{" + content + "}"
    return re.sub(r"\\\\?text\\{([^{}]*)\\}", replace_text, latex_string)


# ------------------------------------------------------------------
# %%julia cell magic
# ------------------------------------------------------------------

def julia(line, cell):
    """
    Execute Julia code, displaying its final value unless terminated by `;`.
    """
    jl = _ensure_julia()
    jl._ela_execute_cell(cell)
    return None


ip = get_ipython()
if ip is not None:
    ip.register_magic_function(julia, "cell", "julia")
