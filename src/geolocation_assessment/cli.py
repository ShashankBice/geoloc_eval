"""
A CLI following https://packaging.python.org/en/latest/guides/creating-command-line-tools/
"""

import cyclopts

from .core import geolocation_assessment


app = cyclopts.App(
    name="geolocation-assessment",
    help="Assess horizontal geolocation accuracy between a source and reference image.",
)
app.default()(geolocation_assessment)


if __name__ == "__main__":
    app()

