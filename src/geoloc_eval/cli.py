"""
A CLI following https://packaging.python.org/en/latest/guides/creating-command-line-tools/
"""

import cyclopts

from .core import geoloc_eval


app = cyclopts.App(
    name="geoloc-eval",
    help="Assess horizontal geolocation accuracy between a source and reference image.",
)
app.default()(geoloc_eval)


if __name__ == "__main__":
    app()

